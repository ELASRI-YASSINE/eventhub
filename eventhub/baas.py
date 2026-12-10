"""Local HTTP backing services: identity, object storage and delivery inbox."""
import base64
import hashlib
import hmac
import json
import re
import time

from .infra import Problem, db, jsonstr, uid


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def seed(conn, email, password, role):
    salt = uid()
    conn.execute("INSERT OR IGNORE INTO users VALUES (?,?,?,?,0)",
                 (email, salt, password_hash(password, salt), role))


def route(path, data):
    if path == "/register":
        email, password = data["email"].strip().lower(), data["password"]
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or not 8 <= len(password) <= 128:
            raise Problem(400, "Adresse invalide ou mot de passe hors limites")
        with db("identity", True) as c:
            if c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                raise Problem(409, "Compte déjà enregistré")
            seed(c, email, password, "attendee")
        return {"email":email}
    if path == "/login":
        with db("identity", True) as c:
            row = c.execute("SELECT * FROM users WHERE email=?", (data["email"].lower(),)).fetchone()
            if not row or row["blocked"] or not hmac.compare_digest(row["digest"], password_hash(data["password"], row["salt"])):
                raise Problem(401, "Identifiants invalides")
            token = uid() + uid()
            c.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(token), row["email"], time.time()+3600))
        return {"token":token, "email":row["email"], "role":row["role"]}
    if path == "/verify":
        with db("identity") as c:
            row = c.execute("""SELECT u.email,u.role FROM users u JOIN sessions s ON s.email=u.email
                              WHERE s.token=? AND s.expiry>? AND u.blocked=0""",
                            (digest(data["token"]), time.time())).fetchone()
        if not row:
            raise Problem(401, "Session invalide")
        return dict(row)
    if path == "/block":
        with db("identity", True) as c:
            if not c.execute("UPDATE users SET blocked=1 WHERE email=?", (data["email"],)).rowcount:
                raise Problem(404, "Compte introuvable")
            c.execute("DELETE FROM sessions WHERE email=?", (data["email"],))
        return {"blocked":True}
    if path == "/objects":
        with db("objects", True) as c:
            c.execute("INSERT OR IGNORE INTO objects VALUES (?,?)",
                      (data["key"], base64.b64decode(data["body"], validate=True)))
        return {"stored":True}
    if path.startswith("/objects/"):
        with db("objects") as c:
            row = c.execute("SELECT body FROM objects WHERE key=?", (path.split("/")[-1],)).fetchone()
        if not row:
            raise Problem(404, "Billet en cours de préparation")
        return {"body":base64.b64encode(row[0]).decode()}
    if path == "/deliver":
        with db("delivery", True) as c:
            c.execute("INSERT OR IGNORE INTO messages VALUES (?,?,?)",
                      (data["id"], data["email"], jsonstr(data)))
        return {"delivered":True}
    if path == "/inbox":
        with db("delivery") as c:
            return [json.loads(row[0]) for row in c.execute(
                "SELECT body FROM messages WHERE email=? ORDER BY rowid DESC", (data["email"],))]
    raise Problem(404, "Route inconnue")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()
