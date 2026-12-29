"""People who do not train get targets of their own, and body fat does not raise the protein target."""
import os, subprocess, sys, json, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import targets

LIFTER = {"sex": "male", "age": 32, "height_cm": 187, "weight_kg": 87, "bodyfat_pct": 13, "goal": "lean_gain",
          "sport_focus": "hypertrophy", "sessions": [{"type": "resistance_vigorous", "minutes": 75, "per_week": 5}]}
NO_SPORT = {"sex": "female", "age": 45, "height_cm": 165, "weight_kg": 70, "goal": "maintain", "sport_focus": "general"}


def protein(profile, **changes):
    return targets.compute({**profile, **changes})["targets"]["rest"]["protein_g"]


class LeanAthletesKeepTheirProtein(unittest.TestCase):
    def test_multiples_of_body_weight_are_unchanged(self):
        """The cap is for people with much body fat; at a lifter's 8–20 % it must not take anything away."""
        for goal, per_kg, fat_levels in (("lean_gain", 2.0, (8, 13, 18, 22)), ("maintain", 2.0, (8, 13, 18, 22)), ("cut", 2.4, (8, 13, 18, 22))):
            for bf in fat_levels:
                for diet, plant in (("omnivore", 1.0), ("vegetarian", 1.05), ("vegan", 1.10)):
                    for w in (60, 87, 110):
                        r = targets.compute({**LIFTER, "goal": goal, "bodyfat_pct": bf, "diet": diet, "weight_kg": w})
                        self.assertEqual(r["targets"]["rest"]["protein_g"], round(per_kg * w * plant / 5) * 5, (goal, bf, diet, w))
                        self.assertFalse([n for n in r["notes"] if "lean mass" in n], (goal, bf))

    def test_without_a_body_fat_estimate_nothing_changes(self):
        self.assertEqual(protein({k: v for k, v in LIFTER.items() if k != "bodyfat_pct"}), 175)


class BodyFat(unittest.TestCase):
    def test_target_follows_lean_mass_at_high_body_fat(self):
        r = targets.compute({**LIFTER, "weight_kg": 120, "bodyfat_pct": 38, "goal": "cut"})
        self.assertEqual(r["targets"]["rest"]["protein_g"], 230)             # 3.1 g × 74.4 kg lean mass, not 2.4 × 120 = 290
        self.assertTrue(any("lean mass" in n for n in r["notes"]))

    def test_beyond_the_limit_more_body_fat_adds_nothing(self):
        """The same 60 kg of lean mass gets the same target at 40 %, 45 % and 50 % body fat."""
        for profile, limits in ((LIFTER, {"cut": 3.1, "maintain": 2.6, "lean_gain": 2.6}), (NO_SPORT, dict.fromkeys(("cut", "maintain", "lean_gain"), 2.0))):
            for goal, per_kg in limits.items():
                got = {protein(profile, goal=goal, weight_kg=60 / (1 - bf / 100), bodyfat_pct=bf) for bf in (40, 45, 50)}
                self.assertEqual(got, {round(per_kg * 60 / 5) * 5}, goal)

    def test_a_target_the_athlete_sets_is_not_capped(self):
        self.assertEqual(protein(LIFTER, weight_kg=120, bodyfat_pct=38, protein_g_per_kg=2.4), 290)

    def test_missing_estimate_is_asked_for_at_high_bmi(self):
        heavy = {**LIFTER, "weight_kg": 120}
        heavy.pop("bodyfat_pct")
        r = targets.compute(heavy)
        self.assertTrue(any("ask for a body-fat estimate" in n for n in r["notes"]), r["notes"])
        # without sport the weight above BMI 30 is not counted
        self.assertEqual(protein(NO_SPORT, weight_kg=110, goal="cut"), round(1.6 * 30 * 1.65 ** 2 / 5) * 5)


class GeneralProfile(unittest.TestCase):
    def test_protein_fat_and_no_carbohydrate_guideline(self):
        r = targets.compute(NO_SPORT)
        t = r["targets"]["rest"]
        self.assertEqual(t["protein_g"], 85)                                 # 1.2 g/kg
        self.assertEqual(protein(NO_SPORT, goal="cut"), 110)                 # 1.6 g/kg
        self.assertAlmostEqual(t["fat_g"] * 9 / t["kcal"], 0.30, delta=0.01)
        self.assertIsNone(r["carb_guide_g_per_kg"])
        self.assertFalse([n for n in r["notes"] if "g/kg guideline" in n])
        self.assertEqual(t["kcal"], r["targets"]["training"]["kcal"])        # every day is the same day

    def test_a_normal_deficit_raises_no_athlete_alarm(self):
        """0.5 % a week at 44 % body fat is a normal weight-loss pace, not low energy availability in an athlete."""
        p = {**NO_SPORT, "sex": "female", "age": 58, "weight_kg": 96, "height_cm": 165, "bodyfat_pct": 44, "goal": "cut", "rate_pct_bw_per_week": 0.5}
        r = targets.compute(p)
        text = targets.summary(p, r)
        self.assertNotIn("REDs", text)
        self.assertNotIn("nergy availability", text)
        self.assertIn("Water ≈ 1.5 L/day", text)
        self.assertEqual(r["targets"]["sport_focus"], "general")
        lifter = targets.compute({**p, "sport_focus": "hypertrophy"})
        self.assertIn("energy availability", " ".join(lifter["notes"]))
        self.assertNotIn("sport_focus", lifter["targets"])

    def test_no_training_adjustments_on_micronutrients(self):
        m, athlete = targets.compute(NO_SPORT)["targets"]["micros"], targets.compute({**NO_SPORT, "sport_focus": "hypertrophy"})["targets"]["micros"]
        for k in ("magnesium_mg", "zinc_mg", "vitC_mg", "sodium_mg"):
            self.assertEqual(m[k]["aim"], m[k]["floor"], k)
        self.assertNotIn("nitrate_mg", m)                                    # a performance dose before training, nothing else
        self.assertIn("nitrate_mg", athlete)
        for k in ("magnesium_mg", "zinc_mg", "vitC_mg"):
            self.assertGreater(athlete[k]["aim"], athlete[k]["floor"], k)

    def test_it_is_never_assumed_but_asked_for(self):
        """Without a focus the targets stay an athlete's; with no sessions either, a note asks which one it is."""
        def asks(profile):
            return any('sport_focus "general"' in n for n in targets.compute(profile)["notes"])
        plain = {k: v for k, v in NO_SPORT.items() if k != "sport_focus"}
        self.assertEqual(protein(plain), 140)
        self.assertTrue(asks(plain))
        self.assertFalse(asks(NO_SPORT))
        self.assertFalse(asks({k: v for k, v in LIFTER.items() if k != "sport_focus"}))

    def test_an_unknown_focus_is_a_readable_error(self):
        with self.assertRaises(ValueError) as e:
            targets.compute({**NO_SPORT, "sport_focus": "crossfit"})
        self.assertIn("general", str(e.exception))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "profile.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({**NO_SPORT, "sport_focus": "crossfit"}, f)
            p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "targets.py"), path], capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("sport_focus must be one of", p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)


if __name__ == "__main__":
    unittest.main()
