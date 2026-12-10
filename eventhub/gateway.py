"""Entrée HTTP publique et contrôle d'accès."""
import base64
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .infra import Problem, TRACE, call, db

ROUTES = {
    "register":("baas","/register",None), "login":("baas","/login",None),
    "staff":("catalog","/staff",{"admin","organizer"}),
    "save":("catalog","/save",{"organizer"}), "transition":("catalog","/transition",{"organizer","admin"}),
    "block":("baas","/block",{"admin"}),
    "reserve":("orders","/reserve",{"attendee"}), "pay":("orders","/pay",{"attendee"}),
    "cancel":("orders","/cancel",{"attendee"}), "order":("orders","/order",{"attendee"}),
    "mine":("orders","/mine",{"attendee"}), "download":("orders","/download",{"attendee"}),
    "checkin":("orders","/checkin",{"organizer"}),
    "dashboard":("orders","/dashboard",{"organizer","admin"}), "rebuild":("orders","/rebuild",{"admin"}),
    "inbox":("baas","/inbox",{"admin","organizer","attendee"}),
    "profile":(None,None,{"admin","organizer","attendee"}),
}


def route(raw, data, headers, method):
    url = urlsplit(raw)
    path = url.path
    query = {k:v[-1] for k,v in parse_qs(url.query).items()}
    if path=="/" and method=="GET":
        return Path(__file__).with_name("web.html").read_bytes(),"text/html; charset=utf-8"
    if path=="/openapi.json" and method=="GET":
        return json.loads((Path(__file__).parent.parent/"docs"/"openapi.json").read_text())
    if path=="/api/events" and method=="GET":
        return call("catalog","/all",query)
    if path in {"/metrics","/trace"} and method=="GET":
        with db("telemetry") as c:
            spans=[json.loads(r[0]) for r in c.execute("SELECT body FROM spans")]
        if path=="/trace":
            return sorted((s for s in spans if s["trace"]==query.get("id")),key=lambda s:-s["ms"])
        metrics = {}
        for operation, service, key in (("/api/reserve","gateway","booking"),("PaymentRequested","saga","payment")):
            rows=[s for s in spans if s["service"]==service and s["operation"]==operation]
            valid=[s for s in rows if s["status"] not in (400,401,403,409)]
            times=sorted(s["ms"] for s in valid)
            metrics[key]=dict(samples=len(times),technical_success_pct=round(
                100*sum(s["status"]<500 for s in valid)/len(times),2) if times else None,
                p95_ms=times[(95*len(times)+99)//100-1] if times else None)
        return metrics
    which=path.removeprefix("/api/")
    if method!="POST" or not path.startswith("/api/") or which not in ROUTES:
        raise Problem(404,"Route inconnue")
    service, endpoint, roles = ROUTES[which]
    if roles is not None:
        token = headers.get("Authorization","").removeprefix("Bearer ")
        actor=call("baas","/verify",{"token":token})
        if actor["role"] not in roles:
            raise Problem(403,"Rôle insuffisant")
        data["actor"]=actor
        if which=="profile":
            return actor
        if which=="inbox":
            data["email"]=actor["email"]
        if which=="transition":
            allowed={"submit","cancel"} if actor["role"]=="organizer" else {"approve","suspend","resume","remove"}
            if data["action"] not in allowed:
                raise Problem(403,"Transition interdite")
    if which=="reserve" and not re.fullmatch(r"[\w-]{8,128}",data.get("key","")):
        raise Problem(400,"Clé d’idempotence requise")
    for field in ("id","event"):
        if field in data and not re.fullmatch(r"[a-z0-9-]{1,64}",data[field]):
            raise Problem(400,"Identifiant invalide")
    result=call(service,endpoint,data)
    if which=="download":
        return base64.b64decode(result["body"]),"application/octet-stream"
    return result
