import concurrent.futures
import os
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

from tests import client
from tests.client import login,post,request,wait


class EventHubTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.log=open(cls.tmp.name+"/server.log","w+")
        cls.addClassCleanup(cls.log.close)
        port=int(os.getenv("EVENTHUB_TEST_PORT","18080"))
        client.BASE=f"http://127.0.0.1:{port}"
        env=dict(os.environ,EVENTHUB_PORT=str(port),EVENTHUB_DATA=cls.tmp.name,EVENTHUB_SEED="1")
        cls.process=subprocess.Popen([sys.executable,"-m","eventhub.server"],env=env,stdout=cls.log,stderr=cls.log)
        cls.addClassCleanup(cls.stop)
        def ready():
            try:
                return request("/api/events")[0]==200
            except OSError:
                return False
        wait(ready)
        cls.attendee=login("attendee")
        cls.organizer=login("organizer")
        cls.admin=login("admin")

    @classmethod
    def stop(cls):
        cls.process.terminate()
        cls.process.wait(timeout=6)

    def reserve(self,event,key=None):
        return request("/api/reserve",dict(event=event,type="Standard",qty=1,key=key or uuid.uuid4().hex),self.attendee)

    def order_status(self,identity,state):
        return wait(lambda:(row if (row:=post("order",{"id":identity},self.attendee)[0])["status"]==state else None))

    def test_concurrent_last_seat(self):
        keys=[uuid.uuid4().hex for _ in range(12)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            results=list(pool.map(lambda k:self.reserve("last-seat",k),keys))
        self.assertEqual(sorted(x[0] for x in results),[200]+[409]*11)
        i=next(i for i,x in enumerate(results) if x[0]==200)
        self.assertEqual(self.reserve("last-seat",keys[i])[1],results[i][1])

    def test_decline_recovers_capacity(self):
        identity=self.reserve("cloudforum")[1]["id"]
        post("pay",dict(id=identity,mode="decline"),self.attendee)
        self.assertEqual(self.order_status(identity,"DECLINED")["codes"],[])
        self.assertEqual(post("dashboard",{"event":"cloudforum"},self.organizer)[0]["remaining"],24)

    def test_timeout_checkin_trace_replay_and_forced_refund(self):
        identity=self.reserve("atlas-live")[1]["id"]
        _,trace=post("pay",dict(id=identity,mode="timeout"),self.attendee)
        order=self.order_status(identity,"CONFIRMED")
        code=order["codes"][0]
        def artifact():
            r=request("/api/download",dict(id=identity,code=code),self.attendee)
            return r[1] if r[0]==200 else None
        self.assertIn(code.encode(),wait(artifact))
        self.assertTrue(post("checkin",dict(code=code),self.organizer)[0]["accepted"])
        self.assertEqual(request("/api/checkin",dict(code=code),self.organizer)[0],409)
        self.assertEqual(request("/api/cancel",dict(id=identity),self.attendee)[0],409)
        def completed_trace():
            entries=request("/trace?id="+trace)[1]
            return entries if ("function" in {r["service"] for r in entries} and
                               sum(r["operation"]=="/charge" for r in entries)>=2) else None
        spans=wait(completed_trace)
        self.assertTrue({"gateway","orders","broker","function","payment","saga"}<={r["service"] for r in spans})
        self.assertEqual(sum(s["operation"]=="/charge" for s in spans),2)
        before,_=post("dashboard",{"event":"atlas-live"},self.organizer)
        report,_=post("rebuild",token=self.admin)
        self.assertTrue(report["equivalent"])
        self.assertEqual(before["sold"],1)
        post("transition",dict(id="atlas-live",action="cancel"),self.organizer)
        self.order_status(identity,"REFUNDED")
        after,_=post("dashboard",{"event":"atlas-live"},self.organizer)
        self.assertEqual((after["sold"],after["revenue"]),(0,0))

    def test_moderation_and_auth_contract(self):
        r,_=post("save",dict(title="Test complet",venue="Salle",city="Fès",category="Atelier",
                            starts=int(time.time()+90000),types={"A":{"price":5000,"capacity":3}}),self.organizer)
        identity=r["id"]
        post("transition",dict(id=identity,action="submit"),self.organizer)
        self.assertEqual(request("/api/transition",dict(id=identity,action="approve"),self.organizer)[0],403)
        post("transition",dict(id=identity,action="approve"),self.admin)
        self.assertEqual(request("/api/events?q=Test&city=F%C3%A8s")[1][0]["id"],identity)
        post("transition",dict(id=identity,action="suspend"),self.admin)
        self.assertEqual(request("/api/events?q=Test")[1],[])
        email=uuid.uuid4().hex+"@demo.test"
        data=dict(email=email,password=client.PASSWORD)
        post("register",data)
        token=post("login",data)[0]["token"]
        self.assertEqual(post("profile",token=token)[0]["role"],"attendee")
        post("block",dict(email=email),self.admin)
        self.assertEqual(request("/api/profile",{},token)[0],401)
