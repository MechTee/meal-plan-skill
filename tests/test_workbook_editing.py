"""The workbook can be edited and printed: swapping an ID changes the name and the numbers, meals run in the order of the day."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
from openpyxl import load_workbook
import build_workbook as B
import mealplan as M

PLAN = M.load(os.path.join(ROOT, "assets", "example_plan.json"))
OFFICE = shutil.which("soffice") or shutil.which("libreoffice")


def item_rows(ws):
    return [r for r in range(5, ws.max_row + 1) if str(ws.cell(r, 4).value or "").startswith("ING_")]


class Sheets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "w.xlsx")
        B.build(PLAN, cls.path)
        cls.wb = load_workbook(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_meals_run_in_the_order_of_the_day(self):
        for g in M.day_groups(PLAN):
            ws = next(ws for ws in self.wb if ws["A1"].value == B.day_heading(PLAN, g)[0])
            times = [v for v in (ws.cell(r, 2).value for r in range(5, ws.max_row + 1)) if re.fullmatch(r"\d\d:\d\d", str(v or ""))]
            self.assertEqual(times, sorted(m["time"] for m in g["def"]["meals"]), ws.title)

    def test_every_ingredient_row_has_a_dropdown_and_follows_its_id(self):
        ws = self.wb["Mon"]
        rows = item_rows(ws)
        self.assertGreater(len(rows), 40)
        (check,) = ws.data_validations.dataValidation
        self.assertEqual(check.type, "list")
        self.assertIn("Ingredients!", check.formula1)
        for r in rows:
            self.assertIn(f"D{r}", check.sqref, r)
            self.assertIn(f"$D{r}", ws.cell(r, 1).value)                    # the name is looked up from the ID …
            self.assertIn(f"$D{r}", ws.cell(r, 5).value)                    # … like the nutrients
            self.assertEqual(ws.cell(r, 4).font.color.rgb[-6:], B.BLUE)     # and the ID is marked as an input

    def test_every_sheet_prints_on_a4_one_page_wide(self):
        for ws in self.wb:
            self.assertEqual((ws.page_setup.orientation, int(ws.page_setup.paperSize)), ("landscape", 9), ws.title)
            self.assertTrue(ws.sheet_properties.pageSetUpPr.fitToPage, ws.title)
            self.assertEqual((ws.page_setup.fitToWidth, ws.page_setup.fitToHeight), (1, 0), ws.title)
        self.assertEqual(self.wb["Mon"].print_title_rows, "$4:$4")
        self.assertRegex(self.wb["Ingredients"].print_area, r"\$A\$1:\$J\$\d+$")


@unittest.skipUnless(OFFICE, "LibreOffice not installed")
class SwapAnIngredient(unittest.TestCase):
    def test_another_id_changes_name_nutrients_and_day_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "w.xlsx")
            B.build(PLAN, path)
            wb = load_workbook(path)
            ws, ids = wb["Mon"], B.ingredient_ids(PLAN)
            r = next(r for r in item_rows(ws) if ws.cell(r, 4).value == ids["almonds"])
            total = next(i for i in range(r, ws.max_row + 1) if ws.cell(i, 1).value == "Day total")
            grams = ws.cell(r, 3).value
            ws.cell(r, 4).value = ids["hemp"]
            wb.save(path)
            p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "recalc.py"), path], capture_output=True, text=True, timeout=300)
            self.assertEqual(json.loads(p.stdout)["status"], "success", p.stdout)
            v = load_workbook(path, data_only=True)["Mon"]
            hemp, almonds = PLAN["ingredients"]["hemp"], PLAN["ingredients"]["almonds"]
            self.assertEqual(v.cell(r, 1).value.strip(), hemp["name"])
            self.assertAlmostEqual(v.cell(r, 5).value, hemp["per100"]["kcal"] * grams / 100, places=3)
            before = M.day_acc(PLAN, PLAN["days"]["Mon"])[0].n["kcal"]
            self.assertAlmostEqual(v.cell(total, 5).value, before + (hemp["per100"]["kcal"] - almonds["per100"]["kcal"]) * grams / 100, delta=0.1)


if __name__ == "__main__":
    unittest.main()
