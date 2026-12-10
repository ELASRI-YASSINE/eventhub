"""Simulateur du fournisseur et adaptateur résilient de la saga."""
import time

from .infra import Problem, SPAN, TRACE, call, db, span, uid


def route(path, data):
    identity = data["order"]
    if path == "/charge":
        with db("payment",True) as c:
            row = c.execute("SELECT status FROM charges WHERE id=?", (identity,)).fetchone()
            if row:
                return {"status":row[0]}
            status = "declined" if data["mode"]=="decline" else "paid"
            c.execute("INSERT INTO charges VALUES (?,?,?)", (identity,status,data["amount"]))
        if data["mode"]=="timeout":
            time.sleep(.65)
        return {"status":status}
    if path == "/refund":
        with db("payment",True) as c:
            if not c.execute("UPDATE charges SET status='refunded' WHERE id=? AND status IN ('paid','refunded')",
                             (identity,)).rowcount:
                raise Problem(409,"Paiement introuvable")
        return {"status":"refunded"}
    raise Problem(404,"Route inconnue")


class PaymentAdapter:
    def __init__(self):
        self.open_until = 0

    def __call__(self, kind, identity, data):
        if time.monotonic() < self.open_until:
            raise Problem(503,"Circuit de paiement ouvert")
        path = "/charge" if kind=="PaymentRequested" else "/refund"
        for delay in (.08,.16,.32):
            started = time.perf_counter()
            try:
                return call("payment",path,dict(data,order=identity),timeout=.25)
            except Problem as exc:
                span("payment-client", path+" timeout ou indisponibilité", started, exc.status,
                     trace=TRACE.get(), parent=SPAN.get(), identity=uid())
                if exc.status<500:
                    raise
                time.sleep(delay)
        self.open_until = time.monotonic()+2
        raise Problem(503,"Paiement différé")
