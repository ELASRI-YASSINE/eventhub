"""Journal de messages durable, abonnements et acquittement explicite."""
import json

from .infra import Problem,SPAN,db,jsonstr


def route(path,data):
    if path=="/publish":
        with db("broker",True) as c:
            c.execute("INSERT OR IGNORE INTO queue(id,body) VALUES (?,?)",(data["id"],jsonstr(dict(data,parent=SPAN.get()))))
        return {"accepted":True}
    if path=="/next":
        with db("broker") as c:
            row=c.execute("""SELECT seq,body FROM queue WHERE seq >
                COALESCE((SELECT seq FROM cursors WHERE name=?),0) ORDER BY seq LIMIT 1""",(data["name"],)).fetchone()
        return {"item":dict(seq=row[0],event=json.loads(row[1])) if row else None}
    if path=="/ack": 
        with db("broker",True) as c:
            c.execute("""INSERT INTO cursors VALUES (?,?) ON CONFLICT(name)
                       DO UPDATE SET seq=max(cursors.seq,excluded.seq)""",(data["name"],data["seq"]))
        return {"ok":True}
    raise Problem(404,"Route inconnue")
