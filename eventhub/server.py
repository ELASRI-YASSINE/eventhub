"""Processus locaux, adaptateurs HTTP et abonnés au broker."""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Direct execution needs the project root to load the package and its workers.
if __name__ == "__main__" and not __package__:
    os.chdir(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    os.execv(sys.executable, [sys.executable, "-m", "eventhub.server", *sys.argv[1:]])

from . import baas, broker, catalog, functions, gateway, orders, payment
from .infra import BASE, PORTS, Problem, SPAN, TRACE, call, db, jsonstr, span, uid

SCHEMA = {
    "identity": "CREATE TABLE IF NOT EXISTS users(email PRIMARY KEY,salt,digest,role,blocked);"
                "CREATE TABLE IF NOT EXISTS sessions(token PRIMARY KEY,email,expiry);",
    "catalog": "CREATE TABLE IF NOT EXISTS events(id PRIMARY KEY,owner,title,venue,city,category,starts,types,status);",
    "orders": "CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,aggregate,body);"
              "CREATE INDEX IF NOT EXISTS events_aggregate ON events(aggregate);"
              "CREATE TABLE IF NOT EXISTS outbox(id PRIMARY KEY,body);"
              "CREATE TABLE IF NOT EXISTS inbox(id PRIMARY KEY);"
              "CREATE TABLE IF NOT EXISTS dashboard(event PRIMARY KEY,body);",
    "objects": "CREATE TABLE IF NOT EXISTS objects(key PRIMARY KEY,body BLOB);",
    "delivery": "CREATE TABLE IF NOT EXISTS messages(id PRIMARY KEY,email,body);",
    "payment": "CREATE TABLE IF NOT EXISTS charges(id PRIMARY KEY,status,amount);",
    "broker": "CREATE TABLE IF NOT EXISTS queue(seq INTEGER PRIMARY KEY,id UNIQUE,body);"
              "CREATE TABLE IF NOT EXISTS cursors(name PRIMARY KEY,seq);",
    "telemetry": "CREATE TABLE IF NOT EXISTS spans(body);"
}


def init():
    for name, schema in SCHEMA.items():
        with db(name) as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(schema)
    if os.getenv("EVENTHUB_SEED","1") != "1":
        return
    with db("identity",True) as c:
        for role in ("attendee","organizer","admin"):
            if not c.execute("SELECT 1 FROM users WHERE email=?",(role+"@demo.test",)).fetchone():
                baas.seed(c,role+"@demo.test","EventhubDemo2026",role)
    with db("catalog",True) as c:
        samples=[
            ("atlas-live","Atlas Live","Studio des Arts","Casablanca","Concert",16000,16),
            ("cloudforum","Cloud Forum","La Fabrique","Rabat","Conférence",9000,24),
            ("designlab","Design Lab","Maison Créative","Marrakech","Atelier",12000,8),
            ("last-seat","Dernière place","Studio B","Rabat","Atelier",5000,1)
        ]
        for i,(key,title,venue,city,category,price,capacity) in enumerate(samples):
            c.execute("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?,?,'published')",
                      (key,"organizer@demo.test",title,venue,city,category,
                       int(time.time())+(14+i*7)*86400,jsonstr({"Standard":{"price":price,"capacity":capacity}})))


def traced(name, op, trace, parent, action):
    TRACE.set(trace or uid())
    SPAN.set(uid())
    started=time.perf_counter()
    status=200
    try:
        return action()
    except Problem as exc:
        status=exc.status
        raise
    except Exception:
        status=500
        raise
    finally:
        span(name,op,started,status,parent=parent)


def serve(name):
    adapter = {"gateway":gateway,"catalog":catalog,"orders":orders,"payment":payment,"baas":baas,"broker":broker}[name]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.dispatch("GET")

        def do_POST(self):
            self.dispatch("POST")

        def log_message(self,*args):
            pass

        def dispatch(self, method):
            def request():
                if self.path=="/health":
                    return {"service":name,"ok":True}
                count=int(self.headers.get("Content-Length","0"))
                if not 0<=count<=1000000:
                    raise Problem(413,"Requête trop volumineuse")
                try:
                    body=json.loads(self.rfile.read(count)) if count else {}
                    if not isinstance(body,dict):
                        raise TypeError()
                    if name=="gateway":
                        return adapter.route(self.path,body,self.headers,method)
                    return adapter.route(self.path,body)
                except (TypeError,KeyError,ValueError,AttributeError) as exc:
                    raise Problem(400,"Requête invalide") from exc
            status=200
            try:
                trace=self.headers.get("X-Trace") if name!="gateway" else None
                parent=self.headers.get("X-Parent") if name!="gateway" else None
                result=traced(name,self.path.split("?")[0],trace,parent,request)
            except Problem as exc:
                result,status={"error":exc.message},exc.status
            except Exception as exc:
                print(f"{name} {type(exc).__name__}",file=sys.stderr)
                result,status={"error":"Erreur interne"},500
            payload,mime=result if isinstance(result,tuple) else (jsonstr(result).encode(),"application/json; charset=utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type",mime)
                self.send_header("X-Trace",TRACE.get())
                self.send_header("Content-Length",str(len(payload)))
                self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass

    ThreadingHTTPServer(("127.0.0.1",PORTS[name]),Handler).serve_forever()


def loop(action,delay):
    while True:
        try:
            action()
        except Exception as exc:
            print(jsonstr({"worker_error":type(exc).__name__,"message":str(exc)}),flush=True)
        time.sleep(delay)


def relay():
    with db("orders") as c:
        items=[json.loads(r[0]) for r in c.execute("SELECT body FROM outbox ORDER BY rowid LIMIT 20")]
    for event in items:
        def publish():
            call("broker","/publish",dict(event,parent=SPAN.get()))
        traced("outbox",event["kind"],event["trace"],event["parent"],publish)
        with db("orders",True) as c:
            c.execute("DELETE FROM outbox WHERE id=?",(event["id"],))


def subscriber(name, handler):
    cursor=call("broker","/next",{"name":name})["item"]
    if cursor:
        event=cursor["event"]
        traced(name,event["kind"],event["trace"],event["parent"],lambda:handler(event))
        call("broker","/ack",{"name":name,"seq":cursor["seq"]})
    # Polling is operational traffic, with its own context.
    TRACE.set("")
    SPAN.set("")


def maintenance():
    TRACE.set(uid())
    SPAN.set("")
    cancelled=call("catalog","/cancelled",{})
    now=time.time()
    with db("orders",True) as c:
        orders.expire(c,now,cancelled)
        events=orders.messages(c)
        latest={e["order"] for e in events if e["kind"]=="Reminder"}
        for row in c.execute("SELECT DISTINCT aggregate FROM events").fetchall():
            identity=row[0]
            order=orders.summary(c,identity)
            if order.status=="CONFIRMED" and identity not in latest and 0<order.info["starts"]-now<=86400:
                orders.add(c,identity,"Reminder",order.info,True)
        orders.refresh(c)


def main():
    if len(sys.argv)>1:
        mode=sys.argv[1]
        if mode=="workers":
            provider=payment.PaymentAdapter()
            jobs=[(relay,.1),(maintenance,1),
                  (lambda:subscriber("saga",lambda e:orders.consume(e,provider)),.08),
                  (lambda:subscriber("function",functions.handle),.08)]
            for action,delay in jobs:
                threading.Thread(target=loop,args=(action,delay),daemon=True).start()
            threading.Event().wait()
        else:
            serve(mode)
        return
    init()
    children=[subprocess.Popen([sys.executable,"-m","eventhub.server",mode])
              for mode in [*PORTS,"workers"]]

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    print(f"EventHub http://127.0.0.1:{BASE}",flush=True)
    try:
        while all(p.poll() is None for p in children):
            time.sleep(.25)
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            child.wait()


if __name__=="__main__":
    main()
