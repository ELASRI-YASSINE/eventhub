"""Handlers événementiels sans état persistant local."""
import base64
import html
from .infra import call


def handle(event):
    data, kind = event["data"], event["kind"]
    if kind == "Confirmed":
        for code in data["codes"]:
            ticket = f"""<!doctype html><meta charset=utf-8><title>Billet EventHub</title>
            <style>body{{font:20px system-ui;margin:5vw}}code{{overflow-wrap:anywhere}}</style>
            <h1>EventHub · Billet</h1><h2>{html.escape(data['title'])}</h2>
            <p>Catégorie {html.escape(data['type'])}</p><p>Code à présenter à l'entrée</p><code>{code}</code>"""
            call("baas","/objects",dict(key=code,body=base64.b64encode(ticket.encode()).decode()))
    labels = {"Confirmed":"Réservation confirmée","Released":"Réservation clôturée",
              "Refunded":"Remboursement confirmé","Reminder":"Votre événement approche"}
    if kind in labels:
        call("baas","/deliver",dict(id=event["id"],email=data["email"],message=labels[kind],
                                  order=event["order"],kind=kind))
