"""A hospital's own departments, taught to every part that reads or names one. No database, no model."""
import re
import unittest
from unittest.mock import patch

import call_summary
import hindi
import hospital_desk
import hospital_name
import natural
import orchestrator
import specialties
import turn_plan

NIVARA = [("general", "General Medicine", "जनरल मेडिसिन"), ("eye", "Ophthalmology", "नेत्र रोग"), ("child", "Paediatrics", "बाल रोग"),
          ("bone", "Orthopaedics", "हड्डी रोग"), ("ent", "ENT", "ईएनटी"), ("skin", "Dermatology", "त्वचा रोग")]
SUNRISE = ["Cardiology", "Obstetrics & Gynaecology", "Neurology", "Dental", "General Medicine", "Orthopedics", "Pediatrics",
           "Physiotherapy", "Pain Clinic"]


def rows_of(names):
    departments = [{"id": i, "code": n[:4].upper(), "name": n} for i, n in enumerate(names)]
    codes = specialties.codes(departments)
    return [(codes[d["id"]], d["name"], d["name"]) for d in departments]


class Departments(unittest.TestCase):
    def tearDown(self):
        specialties.learn([])

    def kinds(self, text, rows):
        catalogue = [(f"h-{i}", name, f"Dr Test Person{i}", code, None) for i, (code, name, _) in enumerate(rows)]
        return [(g.kind, g.subject) for g in turn_plan.read_words(text, catalogue, {}).goals], [
            r[3] for r in natural.mentioned_clinics(catalogue, text.casefold())]

    def test_the_demo_hospital_is_unchanged(self):
        before = {key: getattr(*key) for key in specialties.START}
        specialties.learn(NIVARA)
        for key, value in before.items():
            self.assertIs(getattr(*key), value, key[1])

    def test_a_department_vocura_knows_keeps_its_code_whatever_the_hospital_calls_it(self):
        for name, code in (("Dept. of Orthopedics", "bone"), ("Eye Care Centre", "eye"), ("E.N.T.", "ent"), ("Internal Medicine", "general"),
                           ("Paediatrics and Child Health", "child"), ("Skin & Hair Clinic", "skin"), ("Orthopaedic Surgery", "bone"),
                           ("Cardiology", "cardiology"), ("Dental", "dentistry"), ("Obstetrics & Gynaecology", "gynaecology")):
            self.assertEqual(specialties.codes([{"id": 1, "code": "X9", "name": name}]), {1: code}, name)

    def test_departments_are_never_merged(self):
        found = specialties.codes([{"id": i, "code": f"D{i}", "name": n} for i, n in enumerate(
            ["Cardiology", "Cardiothoracic Surgery", "Paediatric Cardiology", "Paediatrics", "General Surgery", "General Medicine",
             "Eye Clinic", "Eye Bank"])])
        self.assertEqual(len(set(found.values())), 8)
        self.assertEqual((found[0], found[3], found[5], found[6]), ("cardiology", "child", "general", "eye"))
        self.assertNotIn(found[4], specialties.BASE)

    def test_a_new_department_is_understood_everywhere(self):
        rows = rows_of(SUNRISE)
        specialties.learn(rows)
        for text, code in (("Which doctors are there in cardiology?", "cardiology"), ("I want to see a heart doctor", "cardiology"),
                           ("I need the dentist", "dentistry"), ("is there a physiotherapist", "physiotherapy"),
                           ("I want a gynaecologist", "gynaecology"), ("book me at the pain clinic", "pain clinic")):
            goals, named = self.kinds(text, rows)
            self.assertIn(code, named, text)
            self.assertFalse([g for g in goals if g[1].startswith("unknown:")], text)
        self.assertFalse(hospital_desk.NOT_OFFERED.search("i want a cardiologist"))
        self.assertIn("cardiology", turn_plan.DEPARTMENTS)
        self.assertIn("DEPT: cardiology, gynaecology", turn_plan.PLAN_POLICY)
        self.assertEqual(call_summary.DEPARTMENT["cardiology"], "Cardiology")
        self.assertEqual(orchestrator.ROLE["cardiology"][0], "cardiologist")

    def test_a_department_this_hospital_does_not_have_is_said_plainly(self):
        rows = rows_of(SUNRISE)
        specialties.learn(rows)
        self.assertEqual(self.kinds("Do you have a dermatologist?", rows)[0], [("directory", "unknown:skin")])
        self.assertEqual(self.kinds("Is there a cancer specialist?", rows)[0], [("directory", "unknown:oncology")])
        self.assertTrue(hospital_desk.NOT_OFFERED.search("i want a dermatologist"))

    def test_chest_and_heart_complaints_never_become_a_department(self):
        specialties.learn(rows_of(SUNRISE))
        for text in ("my heart is racing", "I have pain in my chest", "सीने में दर्द है"):
            goals, named = self.kinds(text, rows_of(SUNRISE))
            self.assertNotIn("cardiology", named, text)
            self.assertFalse([g for g in goals if "cardiology" in g[1]], text)

    def test_going_back_to_the_demo_hospital_forgets_the_other_one(self):
        specialties.learn(rows_of(SUNRISE))
        specialties.learn(NIVARA)
        self.assertTrue(turn_plan.NOT_OFFERED_RX["cardiology"].search("cardiology"))
        self.assertNotIn("cardiology", natural.ALIAS_RE)


class HindiNames(unittest.TestCase):
    def tearDown(self):
        specialties.learn([])

    def test_departments_get_their_usual_hindi_name_and_doctors_keep_their_own(self):
        with patch.dict(hindi.VALUES), patch.object(hindi, "NAMES", {"Dr Leela Krishnan"}):
            specialties.learn(rows_of(SUNRISE))
            self.assertEqual(orchestrator.dept_name(("h", "Cardiology", "", "cardiology", "", "Cardiology"), "hi-IN"), "हृदय रोग")
            said = "हृदय रोग में Dr Leela Krishnan हैं।"
            self.assertEqual(hindi.localize(said), said)
            self.assertNotEqual(hindi.localize("हृदय रोग में Dr Someone Else हैं।"), "हृदय रोग में Dr Someone Else हैं।")


class HospitalName(unittest.TestCase):
    def test_the_caller_may_say_the_name(self):
        with patch.object(hospital_name, "SHORT", "Sunrise"), patch.object(hospital_name, "SHORT_HI", "सनराइज"):
            self.assertTrue(hospital_name.asked("Hello, is this Sunrise?"))
            self.assertTrue(hospital_name.asked("क्या यह सनराइज है"))
            self.assertFalse(hospital_name.asked("Hello, good morning"))


if __name__ == "__main__":
    unittest.main()
