"""Reference values follow the D-A-CH age bands, and older adults get the iron, water and weight-loss advice for their age."""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import targets

NO_SPORT = {"sex": "female", "height_cm": 170, "weight_kg": 70, "goal": "maintain", "sport_focus": "general"}
LIFTER = {"sex": "male", "height_cm": 180, "weight_kg": 80, "goal": "maintain", "sport_focus": "strength",
          "sessions": [{"type": "resistance_vigorous", "minutes": 75, "per_week": 5}]}
# male / female, copied from the tables on dge.de; first and last age of each band
DGE = {
    "19–<25": {"ages": (19, 24), "thiamin_mg": (1.3, 1.0), "riboflavin_mg": (1.4, 1.1), "niacin_mg": (16, 13), "vitA_rae_ug": (850, 700), "vitK_ug": (70, 60)},
    "25–<51": {"ages": (25, 50), "thiamin_mg": (1.2, 1.0), "riboflavin_mg": (1.4, 1.1), "niacin_mg": (15, 12), "vitA_rae_ug": (850, 700), "vitK_ug": (70, 60)},
    "51–<65": {"ages": (51, 64), "thiamin_mg": (1.2, 1.0), "riboflavin_mg": (1.3, 1.0), "niacin_mg": (15, 11), "vitA_rae_ug": (850, 700), "vitK_ug": (80, 65)},
    "65+": {"ages": (65, 88), "thiamin_mg": (1.1, 1.0), "riboflavin_mg": (1.3, 1.0), "niacin_mg": (14, 11), "vitA_rae_ug": (800, 700), "vitK_ug": (80, 65)},
}


def micros(profile, **changes):
    return targets.compute({**profile, **changes})["targets"]["micros"]


class Bands(unittest.TestCase):
    def test_floors_at_the_first_and_last_age_of_every_band(self):
        for band, want in DGE.items():
            keys = [k for k in want if k != "ages"]
            for age in want["ages"]:
                for column, sex in enumerate(("male", "female")):
                    r = targets.compute({**NO_SPORT, "sex": sex, "age": age})
                    self.assertEqual(r["population"], "exact", age)
                    self.assertIn(band, r["reference_population"])
                    self.assertIn(band, r["targets"]["reference"]["population"])
                    self.assertEqual({k: r["targets"]["micros"][k]["floor"] for k in keys}, {k: want[k][column] for k in keys}, (age, sex))

    def test_every_other_floor_is_the_same_at_any_age(self):
        by_band = set(DGE["65+"]) | {"iron_mg"}
        for sex in ("male", "female"):
            at = {age: {k: v["floor"] for k, v in micros(LIFTER, sex=sex, age=age).items() if k not in by_band} for age in (20, 30, 58, 70)}
            self.assertEqual(at[20], at[30])
            self.assertEqual(at[58], at[30])
            self.assertEqual(at[70], at[30])

    def test_b_vitamins_scale_from_the_reference_energy_of_the_band(self):
        for age, references in ((22, (2400, 1900)), (30, (2300, 1800)), (58, (2200, 1700)), (70, (2100, 1700))):
            for sex, reference in zip(("male", "female"), references):
                r = targets.compute({**LIFTER, "sex": sex, "age": age})
                t, n = r["targets"], r["training_days"]
                kcal = (t["training"]["kcal"] * n + t["rest"]["kcal"] * (7 - n)) / 7
                self.assertGreater(kcal, reference)
                b2 = t["micros"]["riboflavin_mg"]
                self.assertAlmostEqual(b2["aim"], b2["floor"] * kcal / reference, places=2, msg=(age, sex))

    def test_water_per_kg_is_lower_from_51(self):
        self.assertEqual([targets.compute({**LIFTER, "sessions": [], "age": a})["water_l"] for a in (50, 51, 70)], [2.8, 2.4, 2.4])


class IronAndMenopause(unittest.TestCase):
    def iron(self, age, **changes):
        r = targets.compute({**NO_SPORT, "age": age, **changes})
        return r["targets"]["micros"]["iron_mg"], " ".join(r["notes"])

    def test_not_asked_at_51_to_64_keeps_the_higher_value_and_says_so(self):
        iron, notes = self.iron(58)
        self.assertEqual(iron["floor"], 16)
        self.assertIn("postmenopausal: true", notes)
        self.assertEqual(self.iron(58, menstruating=None), (iron, notes))        # null is no answer either
        self.assertEqual(self.iron(30, menstruating=None)[0]["floor"], 16)
        self.assertNotIn("menopause", self.iron(45)[1])
        self.assertNotIn("menopause", self.iron(58, menstruating=True)[1])       # asked and answered

    def test_after_menopause(self):
        for age, answer in ((58, {"postmenopausal": True}), (58, {"menstruating": False}), (48, {"postmenopausal": True}), (65, {}), (80, {})):
            iron, notes = self.iron(age, **answer)
            self.assertEqual((iron["floor"], iron["aim"]), (14, 14), (age, answer))
            self.assertNotIn("menstruating", iron["note"])
            self.assertNotIn("menopause", notes)

    def test_plant_based_factor_applies_to_the_value_after_menopause(self):
        self.assertEqual(self.iron(70, diet="vegetarian")[0]["aim"], round(14 * 1.8))

    def test_men_are_unaffected(self):
        for age in (30, 58, 70):
            iron, notes = self.iron(age, sex="male")
            self.assertEqual(iron["floor"], 11)
            self.assertNotIn("menopause", notes)


class WeightLossFrom65(unittest.TestCase):
    def notes(self, **changes):
        return " ".join(targets.compute({**NO_SPORT, "goal": "cut", **changes})["notes"])

    def test_advised_against_below_bmi_30(self):
        self.assertIn("advises against it", self.notes(age=65, weight_kg=80))    # BMI 28

    def test_from_bmi_30_only_with_the_doctor(self):
        note = self.notes(age=70, weight_kg=100)                                 # BMI 35
        self.assertIn("doctor", note)
        self.assertNotIn("advises against", note)

    def test_no_note_for_younger_people_or_a_stable_weight(self):
        self.assertNotIn("ESPEN", self.notes(age=64, weight_kg=80))
        self.assertNotIn("ESPEN", self.notes(age=70, weight_kg=80, goal="maintain"))


if __name__ == "__main__":
    unittest.main()
