"""Catalogue et modération. Les quotas sont immuables après soumission."""
import json
import time

from .infra import Problem, db, jsonstr, uid


def out(row):
    item = dict(row)
    item["types"] = json.loads(item["types"])
    return item


def route(path, data):
    with db("catalog", path in {"/save", "/transition"}) as c:
        if path == "/all":
            rows = [out(r) for r in c.execute("SELECT * FROM events ORDER BY starts")]
            return [r for r in rows if r["status"] == "published"
                    and (not data.get("q") or data["q"].casefold() in (r["title"]+" "+r["venue"]).casefold())
                    and all(not data.get(k) or str(r[k]).casefold()==data[k].casefold() for k in ("category","city"))
                    and (not data.get("date") or time.strftime("%Y-%m-%d", time.gmtime(r["starts"])) == data["date"])]
        if path == "/staff":
            return [out(r) for r in c.execute("SELECT * FROM events ORDER BY starts")
                    if data["actor"]["role"]=="admin" or r["owner"]==data["actor"]["email"]]
        if path.startswith("/event/"):
            row = c.execute("SELECT * FROM events WHERE id=?", (path.split("/")[-1],)).fetchone()
            if not row:
                raise Problem(404, "Événement introuvable")
            return out(row)
        if path == "/cancelled":
            return [r[0] for r in c.execute("SELECT id FROM events WHERE status IN ('cancelled','removed')")]
        actor = data["actor"]
        identity = data.get("id") or uid()
        row = c.execute("SELECT * FROM events WHERE id=?", (identity,)).fetchone()
        if row and actor["role"] != "admin" and row["owner"] != actor["email"]:
            raise Problem(403, "Événement d’un autre organisateur")
        if path == "/save":
            if row and row["status"] != "draft":
                raise Problem(409, "Seul un brouillon peut être modifié")
            fields = [data[k].strip() for k in ("title","venue","city","category")]
            starts = int(data["starts"])
            types = data["types"]
            if (not all(0 < len(k) <= 120 for k in fields) or starts <= time.time() or not 1 <= len(types) <= 10
                or any(not isinstance(k,str) or not 1 <= len(k)<=30 or not 1<=v["capacity"]<=10000
                       or not 0<=v["price"]<=1000000 or type(v["capacity"]) is not int
                       or type(v["price"]) is not int for k,v in types.items())):
                raise Problem(400, "Événement invalide")
            c.execute("INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?,?,?,'draft')",
                      (identity, actor["email"], *fields, starts, jsonstr(types)))
            return {"id":identity,"status":"draft"}
        if path == "/transition" and row:
            edges = {"submit":("draft","pending"), "approve":("pending","published"),
                     "suspend":("published","suspended"), "resume":("suspended","published")}
            action, old = data["action"], row["status"]
            if action in {"cancel","remove"} and old not in {"cancelled","removed"}:
                new = "cancelled" if action=="cancel" else "removed"
            elif action in edges and old == edges[action][0]:
                new = edges[action][1]
            else:
                raise Problem(409, "Transition impossible")
            c.execute("UPDATE events SET status=? WHERE id=?", (new,identity))
            return {"id":identity,"status":new}
        raise Problem(404, "Route inconnue")
