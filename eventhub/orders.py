"""Cas d'utilisation, journal, projection et saga de commande."""
import hashlib
import json
import time

from .domain import RefundPolicy, project, replay
from .infra import Problem, SPAN, TRACE, call, db, jsonstr, uid

HOLD = 600


def messages(c, identity=None):
    query = "SELECT body FROM events"
    args = ()
    if identity:
        query += " WHERE aggregate=?"
        args = (identity,)
    return [json.loads(row[0]) for row in c.execute(query+" ORDER BY seq", args)]


def add(c, identity, kind, data, publish=False):
    event = dict(id=uid(), order=identity, v=1, kind=kind, data=data,
                 trace=TRACE.get(), parent=SPAN.get(), at=time.time())
    c.execute("INSERT INTO events(aggregate,body) VALUES (?,?)", (identity,jsonstr(event)))
    if publish:
        c.execute("INSERT INTO outbox VALUES (?,?)", (event["id"],jsonstr(event)))


def refresh(c):
    rows = project(messages(c))
    c.execute("DELETE FROM dashboard")
    c.executemany("INSERT INTO dashboard VALUES (?,?)", [(key,jsonstr(val)) for key,val in rows.items()])
    return rows


def summary(c, identity):
    order = replay(messages(c,identity))
    if not order.info:
        raise Problem(404, "Commande introuvable")
    return order


def belongs(order, actor):
    if order.info["email"] != actor["email"]:
        raise Problem(403, "Commande privée")


def release(c, identity, order, status):
    add(c, identity, "Released", {"status":status,"email":order.info["email"]}, True)


def expire(c, now, cancelled=()):
    for row in c.execute("SELECT DISTINCT aggregate FROM events").fetchall():
        identity = row[0]
        order = summary(c, identity)
        forced = order.info["event"] in cancelled
        if order.status == "HELD" and (forced or order.info["expires"]<=now):
            release(c, identity, order, "CANCELLED" if forced else "EXPIRED")
        elif order.status == "CONFIRMED" and forced:
            add(c, identity, "RefundRequested", order.info, True)


def route(path, data):
    actor = data["actor"]
    now = time.time()
    if path == "/reserve":
        identity = hashlib.sha256((actor["email"]+"\0"+data["key"]).encode()).hexdigest()[:32]
        event = call("catalog","/event/"+data["event"])
        ticket = event["types"].get(data["type"])
        qty = data["qty"]
        with db("orders",True) as c:
            previous = replay(messages(c,identity))
            if previous.info:
                if (data["event"],data["type"],qty) != tuple(previous.info[k] for k in ("event","type","qty")):
                    raise Problem(409,"Clé d’idempotence déjà utilisée")
                return {"id":identity,"status":previous.status}
            if event["status"]!="published" or event["starts"]<=now or not ticket or type(qty) is not int or not 1<=qty<=10:
                raise Problem(400,"Réservation invalide")
            expire(c,now)
            stock = refresh(c).get(event["id"],{}).get("by_type",{}).get(data["type"],{})
            if stock.get("held",0)+stock.get("sold",0)+qty > ticket["capacity"]:
                raise Problem(409,"Quantité indisponible")
            add(c,identity,"Held",dict(event=event["id"],title=event["title"], type=data["type"],qty=qty,
                amount=ticket["price"]*qty,expires=min(now+HOLD,event["starts"]),starts=event["starts"],email=actor["email"]))
            refresh(c)
        return {"id":identity,"status":"HELD"}
    if path == "/rebuild":
        with db("orders",True) as c:
            before = {r[0]:json.loads(r[1]) for r in c.execute("SELECT * FROM dashboard")}
            after = refresh(c)
            return {"equivalent":before==after,"events":len(messages(c)),"projection":after}
    if path == "/dashboard":
        event = call("catalog","/event/"+data["event"])
        if event["owner"]!=actor["email"] and actor["role"]!="admin":
            raise Problem(403,"Événement privé")
        with db("orders") as c:
            row = c.execute("SELECT body FROM dashboard WHERE event=?", (event["id"],)).fetchone()
        view = json.loads(row[0]) if row else dict(held=0,sold=0,revenue=0,by_type={})
        view["remaining"] = sum(t["capacity"] for t in event["types"].values())-view["held"]-view["sold"]
        return view
    if path == "/mine":
        with db("orders") as c:
            return [dict(id=r[0], status=o.status, **o.info, codes=o.codes)
                    for r in c.execute("SELECT DISTINCT aggregate FROM events ORDER BY seq DESC")
                    if (o:=summary(c,r[0])).info["email"]==actor["email"]]
    with db("orders", True) as c:
        if path == "/checkin":
            code = data["code"]
            identity = code.partition(".")[0]
            order = summary(c,identity)
            event = call("catalog","/event/"+order.info["event"])
            if event["owner"]!=actor["email"]:
                raise Problem(403,"Événement privé")
            if event["status"]!="published" or order.status!="CONFIRMED" or code not in order.codes or code in order.used:
                raise Problem(409,"Billet invalide ou déjà utilisé")
            add(c,identity,"CheckedIn",{"code":code})
            return {"accepted":True}
        identity = data["id"]
        order = summary(c,identity)
        belongs(order,actor)
        if path == "/order":
            return dict(id=identity,status=order.status,**order.info,codes=order.codes)
        if path == "/download":
            if order.status!="CONFIRMED" or data["code"] not in order.codes:
                raise Problem(409,"Billet indisponible")
            return call("baas","/objects/"+data["code"],{})
        if path == "/pay" and order.status == "HELD" and now < order.info["expires"]:
            mode = data.get("mode","ok")
            if mode not in {"ok","decline","timeout"}:
                raise Problem(400,"Mode inconnu")
            event = call("catalog","/event/"+order.info["event"])
            if event["status"]!="published":
                raise Problem(409,"Événement indisponible")
            add(c,identity,"PaymentRequested",dict(order.info,mode=mode),True)
            return {"id":identity,"status":"PAYING"}
        if path == "/pay" and order.status in {"PAYING","CONFIRMED"}:
            return {"id":identity,"status":order.status}
        if path == "/cancel" and order.status == "HELD":
            release(c,identity,order,"CANCELLED")
            refresh(c)
            return {"status":"CANCELLED"}
        if path == "/cancel" and order.status == "CONFIRMED" and RefundPolicy().allows(order,now,False):
            add(c,identity,"RefundRequested",order.info,True)
            return {"status":"REFUNDING"}
        raise Problem(409,"Action incompatible avec l’état de la commande")


def consume(event, provider):
    identity, kind = event["order"], event["kind"]
    with db("orders") as c:
        if c.execute("SELECT 1 FROM inbox WHERE id=?", (event["id"],)).fetchone():
            return
    outcome = None
    if kind in {"PaymentRequested","RefundRequested"}:
        outcome = provider(kind,identity,event["data"])
    with db("orders", True) as c:
        if not c.execute("INSERT OR IGNORE INTO inbox VALUES (?)", (event["id"],)).rowcount:
            return
        order = summary(c,identity)
        if kind == "PaymentRequested" and order.status == "PAYING":
            if outcome["status"] == "paid":
                for _ in range(order.info["qty"]):
                    add(c,identity,"TicketIssued",{"code":identity+"."+uid()})
                confirmed = summary(c,identity)
                add(c,identity,"Confirmed",dict(order.info,codes=confirmed.codes),True)
            else:
                release(c,identity,order,"DECLINED")
            refresh(c)
        if kind == "RefundRequested" and order.status == "REFUNDING":
            add(c,identity,"Refunded",order.info,True)
            refresh(c)
