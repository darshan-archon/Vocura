"""An in-memory stand-in for the hospital system's API (services/hospital), for Vocura's connected-mode tests.

It answers the same paths with the same shapes and refusals, so the connector is tested without the hospital
database. `desk_book` plays a receptionist booking at the front desk, which reaches Vocura only via /changes."""
import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx

DEPARTMENTS = [
    {"id": 1, "code": "general", "name": "General Medicine", "name_hi": "जनरल मेडिसिन", "location": "Ground floor, Block A",
     "location_hi": "ग्राउंड फ्लोर, ब्लॉक ए", "preparation": "Bring a list of the medicines you take.",
     "preparation_hi": "आप जो दवाइयाँ लेते हैं उनकी सूची साथ लाएँ।"},
    {"id": 2, "code": "eye", "name": "Ophthalmology", "name_hi": "नेत्र रोग विभाग", "location": "First floor, Block B",
     "location_hi": "पहली मंजिल, ब्लॉक बी", "preparation": "Bring your current glasses.",
     "preparation_hi": "अपना मौजूदा चश्मा साथ लाएँ।"},
]
DOCTORS = [
    {"id": 1, "code": "rao", "gender": "male", "name": "Dr Anil Rao", "name_hi": "डॉ अनिल राव", "department_id": 1, "department_code": "general",
     "qualification": "MBBS, MD (Medicine)", "room": "A-04", "languages": ["English", "Hindi"]},
    {"id": 2, "code": "iyer", "gender": "female", "name": "Dr Kavita Iyer", "name_hi": "डॉ कविता अय्यर", "department_id": 1, "department_code": "general",
     "qualification": "MBBS, MD (Medicine)", "room": "A-05", "languages": ["English", "Hindi"]},
    {"id": 3, "code": "shah", "gender": "female", "name": "Dr Neha Shah", "name_hi": "डॉ नेहा शाह", "department_id": 2, "department_code": "eye",
     "qualification": "MBBS, MS (Ophthalmology)", "room": "B-11", "languages": ["English", "Hindi"]},
    {"id": 4, "code": "mehta", "gender": "male", "name": "Dr Arjun Mehta", "name_hi": "डॉ अर्जुन मेहता", "department_id": 2, "department_code": "eye",
     "qualification": "MBBS, DNB (Ophthalmology)", "room": "B-12", "languages": ["English", "Hindi"]},
]
TIMES = [time(9, 30), time(10), time(10, 30), time(16)]


class Hospital:
    def __init__(self):
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        self.slots = {}
        for day in range(1, 6):
            for doctor in DOCTORS:
                for at in TIMES:
                    slot = len(self.slots) + 1
                    self.slots[slot] = {"id": slot, "doctor_id": doctor["id"],
                                        "starts": datetime.combine(today + timedelta(days=day), at), "status": "open"}
        self.patients, self.appointments, self.messages, self.changes = {}, {}, [], []
        self.writes = {}  # idempotency key -> (status, body)
        self.sources = []  # (method, path, X-Vocura-Source) of every request, newest last
        self.failures = {}
        self.enabled = True
        self.timeout_after_write = False
        self.transport = httpx.MockTransport(self.handle)

    # -------------------------------------------------------------- what the hospital's staff do

    def set_slot(self, slot, status):
        self.slots[slot]["status"] = status
        self.changes.append({"seq": len(self.changes) + 1, "slot_id": slot, "doctor_id": self.slots[slot]["doctor_id"],
                             "starts": self.slots[slot]["starts"].isoformat(), "slot_status": status})

    def register(self, full_name, date_of_birth, phone, language="en", via="front desk"):
        patient = len(self.patients) + 1
        self.patients[patient] = {"id": patient, "mrn": str(2410000 + patient), "full_name": full_name,
                                  "date_of_birth": date.fromisoformat(str(date_of_birth)), "phone": phone,
                                  "language": language, "registered_via": via}
        return patient

    def desk_book(self, slot, patient=None, starts_ago=False):
        patient = patient or self.register("Desk Patient", "1970-01-01", "9000000000")
        return self.make(slot, patient, "new", "front desk", None)

    def make(self, slot, patient, visit_type, source, key):
        appointment = len(self.appointments) + 1
        self.appointments[appointment] = {"id": appointment, "slot_id": slot, "patient_id": patient, "status": "booked",
                                          "visit_type": visit_type, "source": source, "key": key}
        self.set_slot(slot, "booked")
        self.messages.append({"patient_id": patient, "kind": "confirmation"})
        return appointment

    def view(self, appointment):
        a = self.appointments[appointment]
        slot = self.slots[a["slot_id"]]
        doctor = DOCTORS[slot["doctor_id"] - 1]
        department = DEPARTMENTS[doctor["department_id"] - 1]
        return {"id": appointment, "reference": f"APT-{appointment}", "status": a["status"], "visit_type": a["visit_type"],
                "source": a["source"], "token": None, "slot_id": slot["id"], "starts": slot["starts"].isoformat(),
                "doctor_id": doctor["id"], "doctor": doctor["name"], "doctor_hi": doctor["name_hi"],
                "department_code": department["code"], "department": department["name"],
                "department_hi": department["name_hi"], "location": department["location"],
                "location_hi": department["location_hi"], "preparation": department["preparation"],
                "preparation_hi": department["preparation_hi"], "patient_id": a["patient_id"],
                "mrn": self.patients[a["patient_id"]]["mrn"]}

    # -------------------------------------------------------------- the API

    def handle(self, request):
        if request.headers.get("Authorization") != "Bearer test-hospital-key":
            return self.reply(401, {"error": "unknown_key"})
        if not self.enabled:
            return self.reply(403, {"error": "integration_disabled"})
        path, query = request.url.path.removeprefix("/api/v1"), request.url.params
        self.sources.append((request.method, path, request.headers.get("X-Vocura-Source")))
        body = json.loads(request.content) if request.content else {}
        key = request.headers.get("Idempotency-Key")
        now = datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
        parts = path.strip("/").split("/")
        if path == "/demo-verification":
            return self.reply(200, {"synthetic": True})
        if path == "/departments":
            return self.reply(200, DEPARTMENTS)
        if path == "/doctors":
            return self.reply(200, DOCTORS)
        if path == "/slots":
            status = query.get("status", "open")
            rows = [s for s in self.slots.values() if s["starts"] >= now and status in ("any", s["status"])]
            return self.reply(200, {"cursor": len(self.changes), "slots": [
                {**s, "starts": s["starts"].isoformat()} for s in rows]})
        if path == "/changes":
            after = int(query.get("after", 0))
            rows = self.changes[after:after + int(query.get("limit", 500))]
            return self.reply(200, {"cursor": rows[-1]["seq"] if rows else len(self.changes),
                                    "reset": after > len(self.changes), "changes": rows})
        if path == "/patients/lookup":
            digits = "".join(c for c in query["phone"] if c.isdigit())[-10:]
            return self.reply(200, {"patients": [{"id": p["id"], "first_name": p["full_name"].split()[0]}
                                                 for p in self.patients.values() if p["phone"] == digits]})
        if path == "/patients/recognize":
            patient = next((p for p in self.patients.values() if p["mrn"] == body["mrn"]), None)
            if not patient:
                return self.reply(200, {"patient": None})
            born = patient["date_of_birth"]
            age = now.year - born.year - ((now.month, now.day) < (born.month, born.day))
            return self.reply(200, {"patient": {"id": patient["id"], "age": age,
                "first_name": patient["full_name"].split()[0], "same_line": body.get("line") == patient["phone"]}})
        if path == "/patients/identify":
            tried = "phone:" + body["phone"]
            if self.failures.get(tried, 0) >= 3:
                return self.reply(429, {"error": "locked", "retry_after_minutes": 15})
            found = [{"id": p["id"], "first_name": p["full_name"].split()[0]} for p in self.patients.values()
                     if p["phone"] == body["phone"] and p["date_of_birth"] == date.fromisoformat(body["date_of_birth"])]
            if not found:
                self.failures[tried] = self.failures.get(tried, 0) + 1
            return self.reply(200, {"patients": found})
        if parts[0] == "patients" and len(parts) == 3 and parts[2] == "verify":
            patient = int(parts[1])
            if patient not in self.patients:
                return self.reply(404, {"error": "unknown_patient"})
            if self.failures.get(patient, 0) >= 3:
                return self.reply(429, {"error": "locked", "retry_after_minutes": 15})
            if self.patients[patient]["date_of_birth"] == date.fromisoformat(body["date_of_birth"]):
                return self.reply(200, {"verified": True})
            self.failures[patient] = self.failures.get(patient, 0) + 1
            return self.reply(200, {"verified": False})
        if path == "/patients" and request.method == "POST":
            for p in self.patients.values():
                if (p["phone"], p["date_of_birth"].isoformat(), p["full_name"].lower()) == (
                        body["phone"], body["date_of_birth"], body["full_name"].lower()):
                    return self.reply(200, {"id": p["id"], "mrn": p["mrn"], "created": False})
            patient = self.register(body["full_name"], body["date_of_birth"], body["phone"], body.get("language", "en"),
                                    "voice reception")
            self.messages.append({"patient_id": patient, "kind": "registration"})
            return self.reply(201, {"id": patient, "mrn": self.patients[patient]["mrn"], "created": True})
        if path == "/appointments" and request.method == "POST":
            return self.once(key, lambda: self.book(body, key, now))
        if path == "/appointments":
            found = [self.view(a) for a, row in self.appointments.items() if row["key"] == query["idempotency_key"]]
            return self.reply(200, found)
        if parts[0] == "patients" and parts[-1] == "appointments":
            patient = int(parts[1])
            history = query.get("upcoming") == "false"
            rows = sorted((a for a in self.appointments.values() if a["patient_id"] == patient and
                           (history or a["status"] in ("booked", "arrived") and self.slots[a["slot_id"]]["starts"] >= now)),
                          key=lambda a: self.slots[a["slot_id"]]["starts"])
            return self.reply(200, [self.view(a["id"]) for a in rows])
        if parts[0] == "appointments" and len(parts)==4 and parts[2]=="receipt":
            status, saved = self.writes.get(key,(404,{}))
            expected = "cancelled" if parts[3]=="cancel" else "booked"
            if (status==200 and saved.get("id")==int(parts[1]) and saved.get("status")==expected
                    and self.view(saved["id"])==saved):
                return self.reply(200,saved)
            return self.reply(404,{"error":"change_unconfirmed"})
        if parts[0] == "appointments" and parts[-1] == "reschedule":
            return self.once(key, lambda: self.move(int(parts[1]), body["slot_id"], now, body.get("reason", "patient"), body.get("expected_slot")))
        if parts[0] == "appointments" and parts[-1] == "cancel":
            return self.once(key, lambda: self.cancel(int(parts[1]), now))
        if parts[0] == "appointments" and parts[-1] == "complete":
            visit = self.appointments[int(parts[1])]
            if visit["status"] not in ("booked", "arrived", "completed"):
                return self.reply(409, {"error": "not_changeable"})
            visit["status"] = "completed"
            return self.reply(200, self.view(visit["id"]))
        if parts[0] == "appointments" and parts[-1] == "recalls":
            return self.reply(201, self.due_again(int(parts[1]), body["kind"], date.fromisoformat(body["due"]), body["topic"]))
        if parts[0] == "appointments" and parts[-1] == "lab":
            if body["status"] == "ready for collection":
                self.due_again(int(parts[1]), "report", now.date(), body["test"])
            return self.reply(200, body)
        if parts[0] == "recalls":
            self.cared = [item for item in self.cared if item["id"] != "recall-" + parts[1]]
            return self.reply(200, {"cancelled": True})
        if parts[0] == "appointments" and parts[-1] == "status":
            return self.reply(200, {"appointment": self.view(int(parts[1])), "bill": None, "lab": []})
        if parts[0] == "patients" and parts[-1] == "queue":
            return self.reply(200, getattr(self, "queue", {}).get(int(parts[1]), []))
        if parts[0] == "patients" and parts[-1] == "visits":
            return self.reply(200, [])
        if path == "/messages" and request.method == "POST":
            if body["kind"] not in ("verification", "reminder", "follow-up", "no-show"):
                return self.reply(422, {"detail": "kind"})
            def write():
                self.messages.append({"patient_id": body["patient_id"], "kind": body["kind"], "body": body["body"],
                                      "status": "queued"})
                return 201, {"sent": True, "message_id": len(self.messages), "status": "queued"}
            if key:
                return self.once(key, write)
            return self.reply(*write())
        if parts[0] == "messages" and len(parts) == 2 and request.method == "GET":
            number = int(parts[1])
            if not 1 <= number <= len(self.messages):
                return self.reply(404, {"error": "unknown_message"})
            return self.reply(200, {"id": number, "kind": self.messages[number - 1]["kind"],
                                    "status": self.messages[number - 1].get("status", "queued")})
        if path == "/messages":
            rows = [m for m in self.messages if query.get("patient") in (None, str(m["patient_id"]))]
            return self.reply(200, [{"id": i, "at": now.isoformat(), "kind": m["kind"], "body": m.get("body", ""),
                                     "source": "voice reception", "patient": self.card(m["patient_id"])}
                                    for i, m in reversed(list(enumerate(rows, 1)))])
        if path == "/departments/overview":
            return self.reply(200, self.overview(date.fromisoformat(query.get("day") or now.date().isoformat()), now))
        if parts[0] == "doctors" and parts[-1] == "day":
            return self.reply(200, self.doctor_day(int(parts[1]), date.fromisoformat(query.get("day") or now.date().isoformat())))
        if path == "/schedule":
            return self.reply(200, self.schedule(date.fromisoformat(query.get("day") or now.date().isoformat()), now))
        if path == "/today":
            return self.reply(200, {"booked_by_voice": sum(a["source"] == "voice reception" for a in self.appointments.values()),
                                    "booked_at_desk": 0, "registered_by_voice": 0, "messages_by_voice": len(self.messages)})
        if path == "/activity":
            return self.reply(200, [])
        if path == "/patients":
            q = query["q"].lower()
            return self.reply(200, [self.card(p["id"]) for p in self.patients.values()
                                    if q in p["full_name"].lower() or q == p["mrn"] or p["phone"].endswith(q)])
        if path == "/patients/care":
            wanted = {int(i) for i in query["ids"].split(",")}
            return self.reply(200, [item for item in self.cared if item["patient_id"] in wanted])
        if path == "/patients/names":
            self.name_lists = getattr(self, "name_lists", 0) + 1
            wanted = {int(i) for i in query["ids"].split(",")}
            return self.reply(200, [{"id": p["id"], "name": p["full_name"], "mrn": p["mrn"]}
                                    for p in self.patients.values() if p["id"] in wanted])
        if parts[0] == "patients" and len(parts) == 2:
            patient = int(parts[1])
            if patient not in self.patients:
                return self.reply(404, {"error": "unknown_patient"})
            return self.reply(200, {**self.card(patient), "messages": [], "appointments": [
                {"appointment": self.view(a["id"]), "bill": None, "lab": []} for a in reversed(list(self.appointments.values()))
                if a["patient_id"] == patient]})
        return self.reply(404, {"error": "not_found"})

    cared, cares = (), 0

    def due_again(self, visit, kind, due, label):
        """A report that is ready, or a date to be seen again, as the hospital lists them (/patients/care)."""
        seen = self.view(visit)
        self.cares += 1
        item = {"id": f"{'lab' if kind == 'report' else 'recall'}-{self.cares}", "kind": kind, "label": label, "label_hi": label + " (हिंदी)",
                "due": due.isoformat(), "every_months": None, "appointment_id": visit, "patient": self.patients[seen["patient_id"]]["full_name"],
                "mrn": self.patients[seen["patient_id"]]["mrn"], **{k: seen[k] for k in ("starts", "patient_id", "doctor_id", "doctor", "doctor_hi")}}
        self.cared = [*self.cared, item]
        return item

    def card(self, patient):
        p = self.patients[patient]
        return {"id": patient, "name": p["full_name"], "mrn": p["mrn"], "language": p["language"]}

    def schedule(self, day, now):
        doctors = []
        for doctor in DOCTORS:
            department = DEPARTMENTS[doctor["department_id"] - 1]
            slots = []
            for slot in sorted(self.slots.values(), key=lambda s: s["starts"]):
                if slot["doctor_id"] != doctor["id"] or slot["starts"].date() != day:
                    continue
                visit = next((a for a in self.appointments.values()
                              if a["slot_id"] == slot["id"] and a["status"] != "cancelled"), None)
                slots.append({"id": slot["id"], "starts": slot["starts"].isoformat(), "status": slot["status"],
                              "appointment": {"id": visit["id"], "reference": f"APT-{visit['id']}", "status": visit["status"],
                                              "visit_type": visit["visit_type"], "source": visit["source"], "token": None,
                                              "patient": self.card(visit["patient_id"])} if visit else None})
            if slots:
                doctors.append({"id": doctor["id"], "code": doctor["code"], "name": doctor["name"], "name_hi": doctor["name_hi"],
                                "room": "R-" + str(doctor["id"]), "department_code": department["code"],
                                "department": department["name"], "department_hi": department["name_hi"],
                                "location": department["location"], "location_hi": department["location_hi"],
                                "preparation": department["preparation"], "preparation_hi": department["preparation_hi"],
                                "slots": slots})
        return {"day": day.isoformat(), "now": now.isoformat(), "doctors": doctors}

    def visit_of(self, slot):
        return next((a for a in self.appointments.values() if a["slot_id"] == slot["id"] and a["status"] != "cancelled"), None)

    def overview(self, day, now):
        rows = []
        for doctor in DOCTORS:
            department = DEPARTMENTS[doctor["department_id"] - 1]
            mine = [s for s in self.slots.values() if s["doctor_id"] == doctor["id"]]
            today = [s for s in mine if s["starts"].date() == day and s["status"] != "blocked"]
            week = [s for s in mine if day <= s["starts"].date() < day + timedelta(days=7) and s["status"] != "blocked"]
            visits = [v for v in (self.visit_of(s) for s in today) if v]
            free = sorted(s["starts"] for s in mine if s["status"] == "open" and s["starts"] > now)
            rows.append({"id": doctor["id"], "code": doctor["code"], "name": doctor["name"], "room": "R-" + str(doctor["id"]),
                         "qualification": "MBBS", "languages": ["English", "Hindi"], "department_code": department["code"],
                         "department": department["name"], "location": department["location"], "slots": len(today),
                         "booked": len(visits), "waiting": sum(v["status"] == "arrived" for v in visits),
                         "seen": sum(v["status"] == "completed" for v in visits), "missed": sum(v["status"] == "no-show" for v in visits),
                         "by_voice": sum(v["source"] == "voice reception" for v in visits),
                         "new_visits": sum(v["visit_type"] == "new" for v in visits), "blocked": 0,
                         "free_left": sum(s["status"] == "open" and s["starts"] > now for s in today),
                         "week_slots": len(week), "week_booked": sum(s["status"] == "booked" for s in week),
                         "next_free": free[0].isoformat() if free else None,
                         "first_slot": min(s["starts"] for s in today).isoformat() if today else None,
                         "last_slot": max(s["starts"] for s in today).isoformat() if today else None})
        return {"day": day.isoformat(), "now": now.isoformat(), "doctors": rows}

    def doctor_day(self, doctor, day):
        found = DOCTORS[doctor - 1]
        department = DEPARTMENTS[found["department_id"] - 1]
        patients = []
        for slot in sorted((s for s in self.slots.values() if s["doctor_id"] == doctor and s["starts"].date() == day),
                           key=lambda s: s["starts"]):
            visit = self.visit_of(slot)
            if visit:
                patients.append({"starts": slot["starts"].isoformat(), "appointment": visit["id"], "reference": f"APT-{visit['id']}",
                                 "status": visit["status"], "visit_type": visit["visit_type"], "source": visit["source"],
                                 "token": None, "patient": self.card(visit["patient_id"]), "age": 40, "sex": None,
                                 "registered_via": "front desk", "new_to_hospital": True, "seen_before": 0,
                                 "missed_before": 0, "owed": 0, "last_visit": None})
        return {"day": day.isoformat(), "doctor": {"id": doctor, "name": found["name"], "room": "R-" + str(doctor),
                "qualification": "MBBS", "department": department["name"], "location": department["location"]},
                "patients": patients}

    def code_message(self):
        """The latest identity code. Background work can add other messages after it."""
        return next(m for m in reversed(self.messages) if m["kind"] == "verification")

    def reply(self, status, body):
        return httpx.Response(status, json=body)

    def once(self, key, write):
        if not key:
            return self.reply(400, {"error": "idempotency_key_required"})
        if key not in self.writes:
            self.writes[key] = write()
        status, body = self.writes[key]
        if self.timeout_after_write:
            raise httpx.ReadTimeout("no answer")
        return self.reply(status, body)

    def book(self, body, key, now):
        slot = self.slots.get(body["slot_id"])
        if not slot:
            return 404, {"error": "unknown_slot"}
        if slot["status"] != "open" or slot["starts"] <= now:
            return 409, {"error": "slot_taken"}
        return 201, self.view(self.make(slot["id"], body["patient_id"], body.get("visit_type", "new"), "voice reception", key))

    def move(self, appointment, slot, now, reason="patient", expected=None):
        a = self.appointments[appointment]
        if expected is not None and a["slot_id"] != expected:
            return 409, {"error": "appointment_changed"}
        if a["status"] != "booked":
            return 409, {"error": "not_changeable"}
        if self.slots[slot]["status"] != "open":
            return 409, {"error": "slot_taken"}
        self.set_slot(a["slot_id"], "open")
        a["slot_id"] = slot
        self.set_slot(slot, "booked")
        self.messages.append({"patient_id": a["patient_id"], "kind": "waitlist" if reason == "waitlist" else "rescheduled"})
        return 200, self.view(appointment)

    def cancel(self, appointment, now):
        a = self.appointments[appointment]
        if a["status"] != "booked":
            return 409, {"error": "not_changeable"}
        a["status"] = "cancelled"
        self.set_slot(a["slot_id"], "open")
        self.messages.append({"patient_id": a["patient_id"], "kind": "cancelled"})
        return 200, self.view(appointment)
