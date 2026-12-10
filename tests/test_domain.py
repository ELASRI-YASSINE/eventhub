import unittest

from eventhub.domain import RefundPolicy, project, replay


class JournalTest(unittest.TestCase):
    def event(self,kind,**data):
        return dict(v=1,kind=kind,order="A",data=data)

    def test_legacy_and_refund_replay(self):
        held=dict(self.event("Held",event="E",type="Standard",quantity=2,amount=8000,starts=90000),v=0)
        events=[held,self.event("PaymentRequested"),self.event("TicketIssued",code="A.b"),
                self.event("Confirmed"),self.event("RefundRequested"),self.event("Refunded")]
        self.assertEqual(replay(events).status,"REFUNDED")
        self.assertEqual(replay(events).codes,["A.b"])
        self.assertEqual(project(events)["E"]["revenue"],0)
        self.assertEqual(project(events[:4])["E"]["revenue"],8000)
        self.assertEqual(project(events),project(list(events)))
        self.assertIn("quantity",held["data"])

    def test_refund_rule(self):
        order=replay([self.event("Held",starts=100000)])
        rule=RefundPolicy()
        self.assertTrue(rule.allows(order,1000,False))
        self.assertFalse(rule.allows(order,20000,False))
        self.assertTrue(rule.allows(order,20000,True))

    def test_unknown_version_rejected(self):
        with self.assertRaises(ValueError):
            replay([dict(self.event("Held"),v=99)])
