"""Règles métier pures et évolution des contrats."""
from dataclasses import dataclass, field


@dataclass
class Order:
    status: str = ""
    info: dict = field(default_factory=dict)
    codes: list = field(default_factory=list)
    used: set = field(default_factory=set)


def upcast(message):
    # v0, contrat historique de laboratoire: quantity est devenu qty.
    if message["v"] == 0 and message["kind"] == "Held":
        data = dict(message["data"])
        data["qty"] = data.pop("quantity")
        return dict(message, v=1, data=data)
    if message["v"] != 1:
        raise ValueError(f"Unsupported event version: {message['v']}")
    return message


def replay(events):
    order = Order()
    for event in events:
        event = upcast(event)
        kind, data = event["kind"], event["data"]
        if kind == "Held":
            order.status, order.info = "HELD", data
        elif kind == "PaymentRequested":
            order.status = "PAYING"
        elif kind == "TicketIssued":
            order.codes.append(data["code"])
        elif kind == "Confirmed":
            order.status = "CONFIRMED"
        elif kind == "RefundRequested":
            order.status = "REFUNDING"
        elif kind in {"Released", "Refunded"}:
            order.status = data.get("status", "REFUNDED")
        elif kind == "CheckedIn":
            order.used.add(data["code"])
    return order


class RefundPolicy:
    def allows(self, order, now, event_cancelled):
        return event_cancelled or (not order.used and order.info["starts"] - now >= 86400)


def project(events):
    rows = {}
    orders = {}
    for event in events:
        event = upcast(event)
        kind, data, identity = event["kind"], event["data"], event["order"]
        if kind == "Held":
            orders[identity] = data
            row = rows.setdefault(data["event"], dict(held=0, sold=0, revenue=0, by_type={}))
            ticket = row["by_type"].setdefault(data["type"], dict(held=0, sold=0))
            row["held"] += data["qty"]
            ticket["held"] += data["qty"]
            continue
        if kind not in {"Confirmed", "Released", "Refunded"}:
            continue
        info = orders[identity]
        row = rows[info["event"]]
        ticket = row["by_type"][info["type"]]
        qty, amount = info["qty"], info["amount"]
        if kind in {"Confirmed", "Released"}:
            row["held"] -= qty
            ticket["held"] -= qty
        if kind == "Confirmed":
            row["sold"] += qty
            row["revenue"] += amount
            ticket["sold"] += qty
        if kind == "Refunded":
            row["sold"] -= qty
            row["revenue"] -= amount
            ticket["sold"] -= qty
    return rows
