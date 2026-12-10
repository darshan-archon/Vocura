from test_visits import VisitCase


class RecordStatusTests(VisitCase):
    def record(self,kind,status):
        return self.client.post(f"/api/staff/visits/{self.ref}/records", auth=self.auth,
                                json={"kind":kind,"status":status})

    def test_latest_approved_labels_and_missing_record(self):
        self.record("billing","Payment due").raise_for_status()
        self.record("billing","Settled").raise_for_status()
        self.record("billing","Settled").raise_for_status()
        self.assertIn("Settled", self.verify("What is my bill status?", "status"))
        self.assertIn("no verified report status", self.turn("Where is my report?"))
        self.record("report","Ready for collection").raise_for_status()
        self.assertIn("Ready for collection", self.turn("Where is my report?"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM hospital_status WHERE ref=%s AND kind='billing'",
                                         (self.ref,)).fetchone(),(2,))

    def test_staff_auth_and_record_types(self):
        self.assertEqual(self.record("report","Settled").status_code,422)
        self.assertEqual(self.record("report","Free text").status_code,422)
        self.assertEqual(self.client.post(f"/api/staff/visits/{self.ref}/records",
            json={"kind":"billing","status":"Settled"}).status_code,401)

    def test_appointment_permission_is_insufficient(self):
        self.record("billing","Payment due").raise_for_status()
        self.assertIn("could not verify",self.verify("Read my bill status","view"))

    def test_distress_precedes_report_lookup(self):
        self.verify("Where is my report?", "status")
        reply=self.turn("Where is my report? I am terrified")
        self.assertIn("requested a staff member",reply)
        self.assertEqual(self.packet()["urgency"],"Urgent")
