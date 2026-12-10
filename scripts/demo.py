"""Scénario de soutenance reproductible, depuis la racine du projet."""
import json
import uuid

from tests.client import login,post,request,wait


def main():
    attendee,organizer,admin=[login(role) for role in ("attendee","organizer","admin")]
    reservation,booking_trace=post("reserve",dict(event="atlas-live",type="Standard",qty=1,key=uuid.uuid4().hex),attendee)
    identity=reservation["id"]
    _,pay_trace=post("pay",dict(id=identity,mode="timeout"),attendee)

    def status(state):
        def lookup():
            order,_=post("order",dict(id=identity),attendee)
            return order if order["status"]==state else None
        return wait(lookup)

    order=status("CONFIRMED")
    code=order["codes"][0]
    wait(lambda: request("/api/download",dict(id=identity,code=code),attendee)[0]==200)
    dashboard,_=post("dashboard",dict(event="atlas-live"),organizer)
    rebuild,_=post("rebuild",token=admin)
    assert rebuild["equivalent"]
    trace=wait(lambda: trace_ready(pay_trace))
    post("cancel",dict(id=identity),attendee)
    status("REFUNDED")
    print(json.dumps(dict(order=identity,booking_trace=booking_trace,payment_trace=pay_trace,
        services=sorted({s["service"] for s in trace}),dashboard_before_refund=dashboard,
        replay_events=rebuild["events"],replay_equivalent=True,final_status="REFUNDED",
        metrics=request("/metrics")[1]),ensure_ascii=False,indent=2))


def trace_ready(trace_id):
    trace=request("/trace?id="+trace_id)[1]
    return trace if "function" in {s["service"] for s in trace} else None


if __name__=="__main__":
    main()
