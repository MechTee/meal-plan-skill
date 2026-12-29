"""The plan page (meal-plan.html) and its handouts: what to eat, buy and cook next, on a phone, offline."""
import copy, datetime as dt, inspect, json, os, re, subprocess, sys, tempfile, unittest
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import mealplan as M
import render_pages as R

try:
    from playwright.sync_api import sync_playwright
    HAVE = True
except Exception:
    HAVE = False

with open(os.path.join(ROOT, "assets", "example_plan.json"), encoding="utf-8") as f:
    EXAMPLE = json.load(f)
with open(os.path.join(ROOT, "assets", "ui.json"), encoding="utf-8") as f:
    UI = json.load(f)
START = dt.date.fromisoformat(EXAMPLE["cycle"]["start_date"])
PHONE = {"width": 390, "height": 844}


def example(**meta):
    p = copy.deepcopy(EXAMPLE)
    p["meta"].update(meta)
    return p


def computed(plan):
    return json.loads(json.dumps(M.compute(plan), default=M._json_default))


def render(plan, out):
    """Write every page of the plan; returns {page name: file URL}."""
    M.validate(plan)
    comp, urls = computed(plan), {}
    for kind, ref, name in R.plan_pages(plan):
        path = os.path.join(out, name + ".html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(R.fill(R.page_data(plan, comp, kind, ref)))
        urls[name] = "file://" + path
    return urls


def small(week, recipes=None, sessions=(), foods=None, weeks=1, shopping=None, **meta):
    """A plan with a handful of foods, for cases the example does not have. week: {day or "*": [(time, name, part)]}."""
    def food(name, kcal=100, protein=10, **shop):
        return {"name": name, "unit": "g", "allergens": [], "may_contain": [], "category": "Food",
                "per100": {"kcal": kcal, "protein_g": protein, "fat_g": 1, "satfat_g": 0, "carb_g": 10, "sugar_g": 0, "fiber_g": 0, "salt_g": 0},
                "shop": {"buy": "fresh", "pack_size": 100, "pack_label": "100 g", "price": 1.0, **shop}}
    foods = {"bread": food("Bread"), "milk": food("Milk"), "beans": food("Beans"), "bar": food("Bar", kcal=401), **{k: food(**v) for k, v in (foods or {}).items()}}
    days = {d: {"type": "rest", "meals": [{"name": n, "parts": p if isinstance(p, list) else [p], **({"time": t} if t else {})}
                                          for t, n, p in week.get(d, week["*"])]} for d in M.WEEKDAYS}
    return {"meta": {"name": "Small plan", "bw_kg": 70, "allergies": {"status": "none"}, **meta}, "targets": {}, "ingredients": foods,
            "recipes": recipes or {}, "days": days, "shopping": shopping or {},
            "cycle": {"weeks": weeks, "start_date": START.isoformat(), "sessions": list(sessions)}}


BREAD = {"ingredient": "bread", "amount": 100}
STEW = {"title": "Stew", "kind": "batch", "portions": 2, "items": [["beans", 500]], "steps": [["Cook.", 30]]}


def eaten_on(plan, day):
    """(day definition, day totals) of a calendar day, worked out from the plan and not from the page's data."""
    n, weeks = (day - START).days, M.cycle_weeks(plan)
    week, wd = n // 7 % weeks + 1, M.WEEKDAYS[n % 7]
    d = plan.get("week_overrides", {}).get(str(week), {}).get(wd) or plan["days"][wd]
    return d, M.day_acc(plan, d)[0].n


# ----------------------------------------------------------------------------- without a browser

class Labels(unittest.TestCase):
    def test_english_and_german_have_the_same_labels_and_placeholders(self):
        self.assertEqual(sorted(UI), ["de", "en"])
        self.assertEqual(list(UI["en"]), list(UI["de"]))
        for k in UI["en"]:
            self.assertEqual(set(re.findall(r"\{\w+\}", UI["en"][k])), set(re.findall(r"\{\w+\}", UI["de"][k])), k)
            self.assertTrue(UI["de"][k].strip(), k)

    def test_every_label_used_exists_and_every_label_is_used(self):
        """A typo would show the raw key on the page; a leftover would be translated for nothing."""
        with open(os.path.join(ROOT, "assets", "page.html"), encoding="utf-8") as f:
            page = f.read()
        scripts = inspect.getsource(R) + "".join(map(inspect.getsource, (M.allergy_alerts, M.sessions, M._runs)))
        used = set(re.findall(r'\bt\("([a-z_]+)"[,)]', page)) | {k + s for k in re.findall(r'\btn\("([a-z_]+)"', page) for s in ("", "_one")}
        used |= set(re.findall(r'''\bL\[["'](\w+)["']\]''', scripts))
        self.assertGreater(len(used), 100)
        self.assertEqual(sorted(used - set(UI["en"])), [])
        listed = set(re.findall(r'"([\w]+)"', page + scripts))             # keys chosen by a condition or from a table
        built = {p + x for p, xs in (("nav_", ["today", "week", "shop", "cook", "recipes"]), ("day_", M.WEEKDAYS)) for x in xs}
        built |= {"aa_" + k for k in M.FAO} | {k for k in UI["en"] if k.startswith("allergen_")} | set(R.PAGE_MICROS) | set(M.MICRO_LABELS)
        built |= {k for k in UI["en"] if k.endswith("_one") and k[:-4] in listed}
        self.assertEqual(sorted(set(UI["en"]) - used - listed - built), [])

    def test_missing_labels_of_another_language_are_reported_and_english(self):
        p = example(language="fr", ui={"nav_today": "Aujourd'hui"})
        with tempfile.TemporaryDirectory() as tmp:
            plan = os.path.join(tmp, "plan.json")
            with open(plan, "w", encoding="utf-8") as f:
                json.dump(p, f)
            r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "render_pages.py"), plan, os.path.join(tmp, "out")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("no 'fr' wording", r.stderr)
            self.assertIn("nav_week", r.stderr)
            self.assertNotIn("nav_today", r.stderr)
            for line in r.stdout.splitlines():                              # stdout is the list of written files, nothing else
                self.assertTrue(os.path.isfile(line), line)
        ui = R.page_data(p, computed(p))["ui"]
        self.assertEqual((ui["nav_today"], ui["nav_week"]), ("Aujourd'hui", UI["en"]["nav_week"]))

    def test_built_in_languages_have_no_missing_labels(self):
        for lang in ("en", "de", "de-AT", "en-US"):
            self.assertEqual(M.missing_labels(example(language=lang)), [], lang)

    def test_label_mistakes_are_plan_errors(self):
        for ui, message in (({"nav_todya": "Heute"}, "unknown label 'nav_todya'"), ({"week_n": "KW {nr}"}, "nothing fills in {nr}"),
                            ({"today": 5}, "meta.ui.today must be text"), (["today"], "meta.ui must be an object")):
            with self.assertRaises(M.PlanError) as e:
                M.validate(example(ui=ui))
            self.assertIn(message, str(e.exception))
        M.validate(example(ui={"week_n": "KW {n}"}))

    def test_a_translation_cannot_drop_what_an_allergy_line_says(self):
        for ui in ({"allergy_unknown": ""}, {"allergy_unknown": "  "}, {"allergy_conflict": "Allergènes !"}, {"allergy_conflict": "{name} ?"}, {"nav_today": ""}):
            with self.assertRaises(M.PlanError, msg=ui) as e:
                M.validate(example(ui=ui))
            self.assertIn(next(iter(ui)), str(e.exception))
        M.validate(example(ui={"allergy_conflict": "{list} dans {name}"}))

    def test_run_names_the_plan_leaves_out_are_translated(self):
        p = small({"*": [("12:00", "Lunch", {"recipe": "stew"})]}, {"stew": STEW}, language="de",
                  sessions=[{"day": "Sun", "prior": True, "cook": {"stew": 4}}])
        text = json.dumps([[r["label"] for r in M.compute(p)["shopping"]["runs"]], [c["label"] for c in R.cookday_pages(p)]])
        for english in ("Stock-up", "Batch shop", "Fresh run", "Cook day"):
            self.assertNotIn(english, text)
        self.assertIn(UI["de"]["run_stock"], text)

    def test_allergy_lines_are_translated(self):
        p = example(language="de", allergies={"status": "known", "items": ["soy"]})
        lines = [a["text"] for a in M.allergy_alerts(p)]
        self.assertTrue(any("Soja" in x for x in lines), lines)
        self.assertFalse([x for x in lines if "contains" in x or "soy" in x.split()], lines)
        self.assertIn("Soja", R.shopping_markdown(p, computed(p)))


class PlanRules(unittest.TestCase):
    def test_what_is_made_the_evening_before_must_be_bought_by_then(self):
        def warnings(**recipe):
            p = small({"*": [("07:00", "Breakfast", BREAD)], "Wed": [("07:00", "Breakfast", {"recipe": "oats"})]},
                      {"oats": {"title": "Oats", "kind": "single", "items": [["milk", 200]], **recipe}},
                      shopping={"fresh_runs": [{"day": "Sat", "prior": True, "covers": ["Mon", "Tue"]}, {"day": "Wed", "covers": ["Wed", "Thu", "Fri", "Sat", "Sun"]}]})
            return [w for w in M.shopping(p)["warnings"] if "Milk" in w]
        self.assertEqual(warnings(), [])
        self.assertTrue(any("needed on 2026-11-03 but only bought on 2026-11-04" in w for w in warnings(night_before=True)), warnings(night_before=True))

    def test_batch_shop_can_be_ahead_of_the_cook_day(self):
        def batch_days(p):
            return [dt.date.fromisoformat(r["date"]) for r in M.shopping(p)["runs"] if r["kind"] == "batch"]
        p = example()
        sundays = batch_days(p)
        p["shopping"]["batch_days_before"] = 1                                # shops are closed on Sunday
        self.assertEqual(batch_days(p), [d - dt.timedelta(days=1) for d in sundays])
        self.assertEqual({d.weekday() for d in batch_days(p)}, {5})
        runs = M.shopping(p)["runs"]
        self.assertEqual([r["date"] for r in runs], sorted(r["date"] for r in runs))
        for bad in (-1, 7, 1.5, "1", True):
            p["shopping"]["batch_days_before"] = bad
            with self.assertRaisesRegex(M.PlanError, "batch_days_before"):
                M.validate(p)

    def test_flags_name_the_foods_without_a_value(self):
        p = small({"*": [("12:00", "Lunch", [BREAD, {"ingredient": "milk", "amount": 5}])]})
        p["ingredients"]["bread"]["per100"]["b6_mg"] = .1
        p["targets"]["micros"] = {"b6_mg": {"floor": .05, "aim": .05, "ul": 12}}
        flag = next(f for f in M.compute(p)["checks"]["flags"] if "b6_mg" in f)
        self.assertTrue(flag.endswith("no value in: Milk"), flag)

    def test_a_plan_without_sport_is_checked_as_one(self):
        def flags(**targets):
            p = small({"*": [("12:00", "Lunch", BREAD)]}, goal="cut")
            p["ingredients"]["bread"]["per100"]["salt_g"] = 6.4
            p["targets"] = {"salt_max": 6, **targets}
            return " ".join(M.compute(p)["checks"]["flags"])
        self.assertIn("salt 6.4 g is above 6 g", flags(sport_focus="general"))
        self.assertNotIn("energy availability", flags(sport_focus="general"))
        self.assertNotIn("salt", flags())                                     # athletes sweat it out: flagged from 1.5 times the limit
        self.assertIn("energy availability not checked", flags())

    def test_start_date_is_required_and_a_monday(self):
        for bad in (None, "", "2026-11-03", "02.11.2026", "2026-11-31", 20261102):
            p = example()
            p["cycle"]["start_date"] = bad
            with self.assertRaises(M.PlanError, msg=bad) as e:
                M.validate(p)
            self.assertIn("cycle.start_date", str(e.exception))
        p = example()
        del p["cycle"]["start_date"]
        with self.assertRaises(M.PlanError):
            M.validate(p)

    def test_meals_come_in_the_order_of_the_day(self):
        def names(times):
            return [m["name"] for m in M.day_meals({"meals": [{"name": t or "-", "time": t} for t in times]})]
        self.assertEqual(names(["07:30", "19:30", "12:30", "22:00", "9:00"]), ["07:30", "9:00", "12:30", "19:30", "22:00"])
        night_shift = ["18:00", "23:00", "03:00", "08:00"]                  # one step past midnight: written on purpose
        self.assertEqual(names(night_shift), night_shift)
        self.assertEqual(names(["19:00", None, "07:00", "03:00"]), ["19:00", "-", "07:00", "03:00"])   # no clock to sort by

    def test_every_output_uses_that_order_with_unchanged_totals(self):
        p = example()
        times = [m["time"] for m in p["days"]["Mon"]["meals"]]
        self.assertNotEqual(times, sorted(times))                           # the fixture lists 12:30 after 19:30
        comp = computed(p)
        monday = R.plan_data(p, comp)["days"][0]
        self.assertEqual([m["time"] for m in monday["meals"]], sorted(times))
        self.assertAlmostEqual(sum(m["n"]["kcal"] for m in monday["meals"]), monday["n"]["kcal"], delta=1)
        by_name = {m["name"]: M.meal_acc(p, m).n["kcal"] for m in p["days"]["Mon"]["meals"]}
        for m in monday["meals"]:
            self.assertAlmostEqual(m["n"]["kcal"], by_name[m["name"]], delta=0.06)


# ----------------------------------------------------------------------------- in a browser

@unittest.skipUnless(HAVE, "Playwright not installed")
class PageCase(unittest.TestCase):
    """One browser and one set of pages per class; every test gets a fresh browser profile."""
    @staticmethod
    def plan():
        return example()

    @classmethod
    def setUpClass(cls):
        if cls is PageCase:
            raise unittest.SkipTest("shared set-up")
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:
            cls.pw.stop()
            raise unittest.SkipTest(f"Chromium not available: {e}")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.urls = render(cls.plan(), cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.tmp.cleanup()

    def setUp(self):
        self.errors = []

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def context(self, **options):
        c = self.browser.new_context(**{"viewport": PHONE, "timezone_id": "Europe/Berlin", "offline": True, **options})
        self.addCleanup(c.close)
        return c

    def open(self, route="", at="2026-11-04T11:40", name="meal-plan", context=None, running=False, **options):
        page = (context or self.context(**options)).new_page()
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.set_clock(page, at, running)
        page.goto(self.urls[name] + ("#" + route if route else ""))
        return page

    @staticmethod
    def set_clock(page, at, running=False):
        when = dt.datetime.fromisoformat(at).replace(tzinfo=ZoneInfo("Europe/Berlin"))
        page.clock.install(time=when) if running else page.clock.set_fixed_time(when)

    @staticmethod
    def go(page, route):
        page.evaluate("r => { location.hash = r; }", route)
        page.wait_for_function("r => here === r", arg=route)


class Today(PageCase):
    def test_every_day_of_three_cycles_shows_the_engine_s_meals_and_totals(self):
        page, plan = self.open(), self.plan()
        self.assertTrue(plan["week_overrides"])
        for i in range(3 * 28):
            day = START + dt.timedelta(days=i)
            self.go(page, f"day/{day}")
            d, n = eaten_on(plan, day)
            self.assertEqual(page.locator("h1").inner_text(), day.strftime("%A"))
            self.assertIn(f"{day.day} {day.strftime('%B')}", page.locator(".pager").inner_text())
            self.assertIn(f"week {i // 7 % 4 + 1} of 4", page.locator(".pager").inner_text())
            self.assertEqual(page.locator(".meal .what b").all_inner_texts(),
                             [m["name"] for m in sorted(d["meals"], key=lambda m: m["time"])], day)
            self.assertIn(f"of {n['kcal']:,.0f} kcal", page.inner_text("#meters"), day)

    def test_the_next_meal_is_open_with_its_amounts(self):
        page = self.open()                                                  # Wednesday 11:40
        self.assertEqual(page.locator("h1").inner_text(), "Wednesday")
        meal = page.locator(".meal.next")
        self.assertEqual(meal.locator(".at").inner_text(), "12:30")
        self.assertTrue(meal.locator("details").evaluate("d => d.open"))
        self.assertEqual(page.locator(".meal details[open]").count(), 1)
        self.assertIn("Chickpea Sweet Potato Curry", meal.inner_text())
        self.assertIn("1 portion", meal.inner_text())
        self.assertRegex(meal.inner_text(), r"Avocado[^\n]*\s+about ½ piece\s+70 g")
        self.assertLess(meal.bounding_box()["y"] + 60, PHONE["height"] - 64)   # seen without scrolling, above the tab bar

    def test_eaten_meals_count_up_and_stay_on_their_day(self):
        context = self.context()
        page = self.open(context=context)
        n = {m["name"]: M.meal_acc(EXAMPLE, m).n["kcal"] for m in EXAMPLE["days"]["Wed"]["meals"]}
        page.get_by_role("checkbox", name="Oat bowl eaten").check()
        page.get_by_role("checkbox", name="Main meal eaten").check()
        self.assertTrue(page.inner_text("#meters").startswith(f"{n['Oat bowl'] + n['Main meal']:,.0f} of"))
        self.assertEqual(page.locator(".meal.next .what b").inner_text(), "Pre-workout plate")
        page.reload()
        self.assertTrue(page.get_by_role("checkbox", name="Oat bowl eaten").is_checked())
        tomorrow = self.open(context=context, at="2026-11-05T06:00")
        self.assertFalse(tomorrow.get_by_role("checkbox", name="Oat bowl eaten").is_checked())
        self.assertTrue(tomorrow.inner_text("#meters").startswith("0 of"))
        tomorrow.get_by_role("link", name="Previous day").click()
        self.assertTrue(tomorrow.get_by_role("checkbox", name="Oat bowl eaten").is_checked())

    def test_tonight_lists_what_tomorrow_needs(self):
        def tonight(at):
            page = self.open(at=at)
            return page.locator("section", has=page.get_by_role("heading", name="Tonight")).inner_text()
        text = tonight("2026-11-04T20:00")                                  # Thursday eats chili, dal and rice from the freezer
        thursday = [EXAMPLE["recipes"][p["recipe"]] for m in EXAMPLE["days"]["Thu"]["meals"] for p in m["parts"] if "recipe" in p]
        for r in thursday:
            (self.assertIn if r["kind"] == "batch" or r.get("night_before") else self.assertNotIn)(r["title"], text)
        self.assertIn("From the freezer to the fridge", text)
        # Sunday 15 November is a cook day for dal, chili, curry, bolognese and rice: nothing of that is thawed on Saturday
        self.assertNotIn("From the freezer", tonight("2026-11-14T20:00"))

    def test_before_the_start_it_previews_the_first_day(self):
        page = self.open(at="2026-10-20T09:00")
        self.assertIn("Your plan starts on Monday", page.inner_text("header"))
        self.assertEqual(page.locator("h1").inner_text(), "Monday")
        self.assertEqual(page.locator(".meal.next").count(), 0)
        coming = page.locator("section", has=page.get_by_role("heading", name="Coming up")).inner_text()
        self.assertRegex(coming, "Sat,? 31 Oct")                            # the stock-up before week 1 …
        self.assertRegex(coming, "Sun,? 1 Nov")                             # … and the first cook day

    def test_the_day_changes_at_local_midnight_while_the_page_is_open(self):
        page = self.open(at="2026-11-04T23:58", running=True)
        self.assertEqual(page.locator("h1").inner_text(), "Wednesday")
        page.clock.run_for(3 * 60 * 1000)
        self.assertEqual(page.locator("h1").inner_text(), "Thursday")

    def test_links_and_back_button(self):
        page = self.open()
        page.get_by_role("link", name="Chickpea Sweet Potato Curry").first.click()
        self.assertEqual(page.locator("h1").inner_text(), "Chickpea Sweet Potato Curry")
        self.assertEqual(page.locator("#nav [aria-current]").inner_text(), "Recipes")
        page.go_back()
        self.assertEqual(page.locator("h1").inner_text(), "Wednesday")
        for route in ("nonsense", "constructor", "recipe/__proto__", "recipe/nope", "day/tomorrow", "%E0%A4%A"):
            page.goto("about:blank")
            page.goto(self.urls["meal-plan"] + "#" + route)
            self.assertEqual(page.locator("h1").inner_text(), "Wednesday", route)   # an old link still opens the plan


class SmallPlans(PageCase):
    """Plans unlike the example: each test brings its own."""
    def show(self, plan, route="", at="2026-11-04T11:40", **options):
        out = tempfile.mkdtemp(dir=self.tmp.name)
        self.urls = render(plan, out)
        return self.open(route, at, **options)

    def tonight(self, page):
        cards = page.locator("section", has=page.locator("h2", has_text=re.compile("evening|Tonight", re.I)))
        return cards.inner_text() if cards.count() else ""

    def test_fractions_of_a_portion_are_not_rounded(self):
        page = self.show(small({"*": [("12:00", "Lunch", {"recipe": "stew", "portions": .25}), ("18:00", "Dinner", {"recipe": "stew", "portions": .75})]},
                               {"stew": STEW}, [{"day": "Sun", "prior": True, "cook": {"stew": 4}}]))
        page.evaluate("document.querySelectorAll('.meal details').forEach(d => { d.open = true; })")
        self.assertEqual(page.locator(".plate .amt").all_inner_texts(), ["0.25 portion", "0.75 portion"])

    def test_tonight_counts_every_serving_to_make(self):
        oats = {"title": "Oats", "kind": "single", "night_before": True, "items": [["milk", 200]]}
        page = self.show(small({"*": [("07:00", "Breakfast", {"recipe": "oats"}), ("10:00", "Snack", {"recipe": "oats"})]}, {"oats": oats}))
        self.assertRegex(self.tonight(page), r"Oats\s+× 2")

    def test_tonight_thaws_what_tomorrow_s_cooking_does_not_cover(self):
        plan = small({"*": [("12:00", "Lunch", BREAD)], "Fri": [("18:00", "Dinner", {"recipe": "stew", "portions": 3})], "Mon": [("18:00", "Dinner", {"recipe": "stew"})]},
                     {"stew": STEW}, [{"day": "Mon", "cook": {"stew": 1}}, {"day": "Fri", "cook": {"stew": 1}}])
        self.assertRegex(self.tonight(self.show(plan, at="2026-11-05T20:00")), r"Stew\s+1 portion")   # 3 eaten on Friday, 2 cooked that day
        self.assertEqual(self.tonight(self.show(plan, at="2026-11-08T20:00")), "")                    # Monday cooks more than it eats

    def test_evening_jobs_belong_to_the_evening_they_are_for(self):
        oats = {"title": "Oats", "kind": "single", "night_before": True, "items": [["milk", 200]]}
        plan = small({"*": [("07:00", "Breakfast", {"recipe": "oats"})]}, {"oats": oats})
        self.assertEqual(self.tonight(self.show(plan, at="2026-10-20T09:00")), "")       # two weeks early: nothing to prepare yet
        self.assertIn("Tonight", self.tonight(self.show(plan, at="2026-11-01T09:00")))   # the evening before the first day
        self.assertIn("Tonight", self.tonight(self.show(plan)))
        self.assertNotIn("Tonight", self.tonight(self.show(plan, "day/2026-11-10")))     # another day's evening is not tonight

    def test_a_night_shift_day_ends_after_its_last_meal(self):
        context = self.context()
        night = [("18:00", "Start", BREAD), ("23:00", "Break", BREAD), ("03:00", "Second break", BREAD), ("08:00", "Before bed", BREAD)]
        plan = small({"*": [("12:00", "Lunch", BREAD)], "Mon": night})
        page = self.show(plan, at="2026-11-03T02:00", context=context)
        self.assertEqual((page.locator("h1").inner_text(), page.locator(".meal.next .what b").inner_text()), ("Monday", "Second break"))
        page.get_by_role("checkbox", name="Second break eaten").check()
        self.assertEqual(page.locator(".meal.next .what b").inner_text(), "Before bed")
        names = [x.locator(".what b").inner_text() if x.locator(".what b").count() else "now" for x in page.locator("#rail > li").all()]
        self.assertEqual(names, ["Start", "Break", "now", "Second break", "Before bed"])
        later = self.open(at="2026-11-03T09:30", context=context)
        self.assertEqual(later.locator("h1").inner_text(), "Tuesday")
        later.get_by_role("link", name="Previous day").click()
        self.assertTrue(later.get_by_role("checkbox", name="Second break eaten").is_checked())

    def test_damaged_browser_storage_does_not_block_the_page(self):
        for value in ('{"ticks": null}', "null", "[]", "5", '"x"', "{", '{"ticks": 3, "scale": "x", "at": "y"}'):
            context = self.context()
            page = self.open(context=context)
            page.evaluate("v => ['day:plan', 'shop:plan', 'cook:dal', 'timers:plan'].forEach(k => localStorage.setItem(k, v))", value)
            for route, box in (("today", ".meal input"), ("shop", "details.run.next input"), ("recipe/dal", "#ing input")):
                page.goto("about:blank")
                page.goto(self.urls["meal-plan"] + "#" + route)
                page.locator(box).first.check()
                page.reload()
                self.assertTrue(page.locator(box).first.is_checked(), (value, route))

    def test_the_last_runs_of_the_list_stay_until_they_are_over(self):
        plan = small({"*": [("12:00", "Lunch", BREAD)]}, shopping={"horizon_cycles": 1, "fresh_runs": [
            {"day": "Sat", "prior": True, "covers": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]}, {"day": "Sun", "covers": ["Sun"]}]})
        page = self.show(plan, "shop", at="2026-11-07T09:00")
        self.assertRegex(page.locator("details.run.next").inner_text(), r"Sun,? 8 Nov")
        page = self.show(plan, "shop", at="2026-11-12T09:00")
        self.assertIn("covers 1 cycle", page.inner_text("#runs"))

    def test_the_run_that_opens_has_something_to_buy(self):
        page = self.show(small({"*": [("12:00", "Lunch", BREAD)]}), "shop", at="2026-10-31T09:00")   # stock-up and fresh run on one Saturday
        self.assertIn("Bread", page.locator("details.run.next").inner_text())
        page.locator("details.run.next input").first.check()
        page.reload()
        self.assertRegex(page.locator("details.run.next .date").inner_text(), r"Sat,? 7 Nov")         # done: the next one opens

    def test_a_single_shop_is_named_and_ordering_ahead_is_said(self):
        foods = {"bread": {"name": "Bread", "store": "online"}}
        page = self.show(small({"*": [("12:00", "Lunch", BREAD)]}, foods=foods), "shop")
        self.assertIn("Order online", page.locator("details.run.next").inner_text())
        page = self.show(small({"*": [("12:00", "Lunch", BREAD)]}, foods={"bread": {"name": "Bread", "store": "Farm shop"}}), "shop")
        self.assertIn("Farm shop", page.locator("details.run.next").inner_text())

    def test_someone_without_sport_gets_no_protein_theory(self):
        plan = example()
        for focus, shown in ((None, True), ("general", False)):
            if focus:
                plan["targets"]["sport_focus"] = focus
            page = self.show(plan, "recipe/dal")
            page.locator("#nutrition > summary").click()
            text = page.inner_text("#nutrition")
            self.assertEqual("leucine" in text.lower(), shown, focus)
            self.assertIn("Vitamins and minerals", text)

    def test_one_day_s_shopping_is_one_list(self):
        """Stock-up, cook day and weekly shop on one Saturday: bread for the stew and for lunch is one line."""
        plan = small({"*": [("12:00", "Lunch", BREAD), ("18:00", "Dinner", {"recipe": "stew"})]}, {"stew": {**STEW, "items": [["beans", 500], ["bread", 150]]}},
                     [{"label": "Big pot", "day": "Sun", "prior": True, "cook": {"stew": 4}}], shopping={"batch_days_before": 1, "batch_store": "REWE",
                      "fresh_runs": [{"day": "Sat", "prior": True, "covers": M.WEEKDAYS, "store": "REWE + market"}]})
        runs = M.compute(plan)["shopping"]["runs"]
        self.assertEqual({r["date"] for r in runs}, {"2026-10-31"})
        packs = {r["kind"]: {i["name"]: i["packs"] for i in r["items"]} for r in runs}
        self.assertEqual(packs, {"stock": {}, "batch": {"Beans": 20, "Bread": 6}, "fresh": {"Bread": 7}})
        page = self.show(plan, "shop", at="2026-10-31T09:00")
        card = page.locator("details.run").first
        self.assertEqual([x.split("\n")[0] for x in card.locator(".qty").all_inner_texts()], ["20 ×", "13 ×"])
        self.assertEqual(card.locator(".prog").inner_text(), "0/2")
        self.assertIn("Batch shop · Big pot + Fresh run · REWE + market\n", card.locator(".when").inner_text())
        self.assertIn("€33.00", card.locator(".when").inner_text())
        self.go(page, "today")
        self.assertIn("Batch shop · Big pot + Fresh run", page.inner_text("#view"))
        self.go(page, "shop")
        page.get_by_role("checkbox", name="Bread").first.check()
        self.assertEqual(page.locator("details.run").first.locator(".prog").inner_text(), "1/2")
        page.get_by_role("button", name="All runs").click()                   # one by one, the runs know the same ticks
        self.assertEqual(page.locator("details.run .prog").all_inner_texts(), ["0/0", "1/2", "1/1"])
        page.locator("details.run.next").get_by_role("checkbox", name="Bread").uncheck()
        page.get_by_role("button", name="Upcoming").click()
        self.assertEqual(page.locator("details.run").first.locator(".prog").inner_text(), "0/2")      # half of the bread is still to buy

    def test_a_finished_day_shows_its_full_total(self):
        page = self.show(small({"*": [("08:00", "One", {"ingredient": "bar", "amount": 25}), ("12:00", "Two", {"ingredient": "bar", "amount": 25})]}))
        for box in page.locator(".meal input").all():
            box.check()
        eaten, total = re.match(r"(\d+) of (\d+) kcal", page.inner_text("#meters")).groups()
        self.assertEqual(eaten, total)

    def test_plans_without_batches_times_or_targets_open_everywhere(self):
        plan = small({"*": [(None, "Breakfast", BREAD), (None, "Dinner", {"recipe": "a/b ü"})]},
                     {"a/b ü": {"title": "Toast", "kind": "single", "items": [["bread", 50]]}})
        page = self.show(plan)
        self.assertEqual(page.locator("#nav a").all_inner_texts(), ["Today", "Week", "Shop", "Recipes"])
        self.assertEqual(page.locator(".meal.next .what b").inner_text(), "Breakfast")
        for route in ("week", "shop", "recipes"):
            self.go(page, route)
        page.get_by_role("link", name="Toast").click()
        self.assertEqual(page.locator("h1").inner_text(), "Toast")
        self.assertIn("50 g", page.inner_text("#ing"))
        page.reload()
        self.assertEqual(page.locator("h1").inner_text(), "Toast")


class Shop(PageCase):
    def dates(self, page):
        return [x.replace(",", "") for x in page.locator(".run .date").all_inner_texts()]   # "Sat, 7 Nov" in some browsers

    def opened(self, page):
        return page.locator("details.run.next .date").inner_text().replace(",", "")

    def test_every_cycle_of_the_list_can_be_reached(self):
        page = self.open("shop")
        page.get_by_role("button", name="All runs").click()
        for c in range(4, 14):
            button = page.locator("#cycles button", has_text=re.compile(rf"^{c} ·"))
            button.click()
            self.assertEqual(button.get_attribute("aria-pressed"), "true")
            self.assertTrue(button.evaluate("b => { const r = b.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; }"), c)
        self.assertEqual(page.locator("#cycles button").count(), 13)

    def test_hiding_the_last_line_keeps_the_keyboard_in_the_run(self):
        page = self.open("shop", at="2026-11-08T09:00")
        run = page.locator("details.run.next")
        run.get_by_role("button", name="Hide ticked").click()
        for _ in range(run.locator("label.row").count()):
            run.locator("label.row:visible input").first.focus()
            page.keyboard.press("Space")
        self.assertEqual(run.locator("label.row:visible").count(), 0)
        self.assertTrue(run.evaluate("r => r.contains(document.activeElement)"))

    def test_the_first_item_is_on_the_first_screen(self):
        for name, route in (("meal-plan", "shop"), ("shopping-list", "")):
            page = self.open(route, name=name)
            box = page.locator("details.run.next label.row").first.bounding_box()
            self.assertLessEqual(box["y"] + box["height"], PHONE["height"] - (64 if route else 0), name)

    def test_upcoming_runs_cross_the_end_of_the_cycle(self):
        page = self.open("shop", at="2026-11-26T09:00")                     # the last run of cycle 1 was yesterday
        self.assertEqual(self.dates(page), ["Wed 25 Nov", "Sat 28 Nov", "Sun 29 Nov", "Wed 2 Dec", "Sat 5 Dec", "Sun 6 Dec", "Wed 9 Dec"])
        self.assertIn("4 ×", page.locator("details.run.next label.row", has_text="Oats, fine").inner_text())   # cycle 2's amount, not 5

    def test_an_unfinished_run_stays_for_a_while(self):
        context = self.context()
        # untouched: two more days, and today's run is the one that opens
        page = self.open("shop", at="2026-11-08T09:00", context=context)
        late = page.locator("details.run").first
        self.assertEqual(self.dates(page)[0], "Sat 7 Nov")
        self.assertIn("still open", late.inner_text())
        self.assertEqual(self.opened(page), "Sun 8 Nov")
        self.assertNotIn("Sat 7 Nov", self.dates(self.open("shop", at="2026-11-10T09:00", context=context)))
        # started: a week, and it stays the one to finish
        late.locator("> summary").click()
        late.locator("input").first.check()
        for day, stays in ((13, True), (15, False)):
            page = self.open("shop", at=f"2026-11-{day}T09:00", context=context)
            self.assertEqual("Sat 7 Nov" in self.dates(page), stays, day)
            self.assertEqual(self.opened(page) == "Sat 7 Nov", stays, day)

    def test_a_finished_run_leaves_and_old_ticks_do_not_follow(self):
        context = self.context()
        page = self.open("shop", at="2026-11-07T09:00", context=context)
        for box in page.locator("details.run.next label.row input").all():
            box.check()
        n = page.locator("details.run.next label.row").count()
        self.assertEqual(page.locator("details.run.next .prog").inner_text(), f"{n}/{n}")
        self.assertNotIn("Sat 7 Nov", self.dates(self.open("shop", at="2026-11-08T09:00", context=context)))
        page = self.open("shop", at="2027-01-30T09:00", context=context)    # cycle 4 opens on its own runs, unticked
        self.assertEqual(self.dates(page)[0], "Sat 30 Jan")
        self.assertEqual(page.locator("input:checked").count(), 0)

    def test_hide_ticked_moves_on_to_the_next_line(self):
        page = self.open("shop", at="2026-11-07T09:00")
        run = page.locator("details.run.next")
        run.get_by_role("button", name="Hide ticked").click()
        first, second = run.locator("label.row input").nth(0), run.locator("label.row input").nth(1)
        first.focus()
        page.keyboard.press("Space")
        self.assertFalse(run.locator("label.row").nth(0).is_visible())
        self.assertTrue(second.evaluate("el => el === document.activeElement"))

    def test_copied_list_has_what_is_still_to_buy(self):
        context = self.context(permissions=["clipboard-read", "clipboard-write"])
        page = self.open("shop", at="2026-11-07T09:00", context=context)
        rows = page.locator("details.run.next label.row")
        bought, open_ = rows.nth(0).locator("b").inner_text(), rows.nth(1).locator("b").inner_text()
        rows.nth(0).locator("input").check()
        page.locator("details.run.next [data-act=copy]").click()
        page.wait_for_function("!document.getElementById('toast').hidden")
        self.assertEqual(page.inner_text("#toast"), "List copied")
        text = page.evaluate("navigator.clipboard.readText()")
        self.assertIn(open_, text)
        self.assertNotIn(bought, text)


class Cooking(PageCase):
    @classmethod
    def plan(cls):
        p = example()
        del p["ingredients"]["onion"]["shop"]                               # from the garden: never bought, but needed to cook
        return p

    def test_a_page_left_open_moves_on(self):
        """A tablet in the kitchen: next meal, expired ticks and expired size without a reload."""
        page = self.open(at="2026-11-04T08:00", running=True)
        self.assertEqual(page.locator(".meal.next .what b").inner_text(), "Oat bowl")
        page.clock.run_for(2 * 3600 * 1000)
        self.assertEqual(page.locator(".meal.next .what b").inner_text(), "Snack")
        self.assertTrue(page.locator(".meal.next details").evaluate("d => d.open"))
        page.get_by_role("checkbox", name="Snack eaten").check()
        self.assertEqual(page.locator(".meal.next .what b").inner_text(), "Main meal")
        self.assertTrue(page.locator(".meal.next details").evaluate("d => d.open"))
        self.go(page, "recipe/dal")
        page.locator("#ing input").first.check()
        page.clock.run_for(13 * 3600 * 1000)
        self.assertFalse(page.locator("#ing input").first.is_checked())

    def test_ticks_from_the_older_page_expire_too(self):
        context = self.context()
        page = self.open("recipe/dal", at="2026-11-01T10:00", context=context)
        page.evaluate("localStorage.setItem('cook:dal', JSON.stringify({ticks: {'i0:Red lentils, split': true}}))")
        for at, kept in (("2026-11-01T10:05", True), ("2026-11-01T20:00", True), ("2026-11-15T10:00", False)):
            page = self.open("recipe/dal", at=at, context=context)
            self.assertEqual(page.locator("#ing input").first.is_checked(), kept, at)

    def test_two_open_tabs_share_timers_and_keep_their_place(self):
        context = self.context()
        a, b = (self.open("cook/cook-sunday-a", context=context) for _ in range(2))
        a.locator(".timer").nth(0).click()
        b.wait_for_function("document.querySelectorAll('#dock div').length === 1")
        b.locator(".timer").nth(1).click()
        a.wait_for_function("document.querySelectorAll('#dock div').length === 2")
        a.locator("#dock button").first.click()
        b.wait_for_function("document.querySelectorAll('#dock div').length === 1")
        b.locator("#dish2 > summary").click()
        b.locator("#dish2 input").nth(1).focus()
        a.locator("#dish0 > summary").click()
        a.locator("#dish0 input").first.check()
        b.wait_for_function("document.querySelector('#dish0 input').checked")
        self.assertTrue(b.locator("#dish2").evaluate("d => d.open"))
        self.assertTrue(b.locator("#dish2 input").nth(1).evaluate("e => e === document.activeElement"))

    def test_a_small_protein_share_is_still_rated(self):
        page = self.open("recipe/rice")                                     # 1.3 g a part, 30 g in the pot
        page.locator("#nutrition > summary").click()
        self.assertIn("Lysine", page.inner_text("#nutrition"))
        self.assertNotIn("nothing to score", page.inner_text("#nutrition"))

    def test_ticks_and_size_last_for_one_cooking_session(self):
        context = self.context()
        page = self.open("recipe/dal", at="2026-11-01T10:00", context=context)
        page.locator("#ing input").first.check()
        page.get_by_role("button", name="More", exact=True).click()
        for at, kept in (("2026-11-01T21:30", True), ("2026-11-15T10:00", False)):
            page = self.open("recipe/dal", at=at, context=context)
            self.assertEqual(page.locator("#ing input").first.is_checked(), kept, at)
            self.assertEqual(page.locator("output").inner_text(), "1½ ×" if kept else "1 ×", at)

    def test_amounts_follow_the_number_of_batches_and_say_for_what(self):
        page = self.open("recipe/dal")
        row, heading = page.locator("#ing label.row").first, page.locator("#ingSec h2")
        self.assertEqual((row.locator(".amt").inner_text(), heading.inner_text()), ("300 g", "Ingredients for 5 portions"))
        for _ in range(2):
            page.get_by_role("button", name="More", exact=True).click()
        self.assertEqual((row.locator(".amt").inner_text(), heading.inner_text()), ("600 g", "Ingredients for 10 portions"))
        self.assertIn("for the original size", page.locator("#view").inner_text())   # the steps name the amounts of one batch

    def test_a_timer_survives_reload_clearing_and_other_tabs(self):
        page = self.open("recipe/dal", running=True)
        timer = page.locator(".timer").first
        minutes = next(m for _, m in R._steps(EXAMPLE["recipes"]["dal"]) if m)
        self.assertEqual(timer.inner_text(), f"{minutes} min")
        timer.click()
        self.assertRegex(page.inner_text("#dock"), rf"Red Lentil Dal · Step \d+\s+{minutes}:00|{minutes - 1}:5\d")
        page.reload()
        self.assertTrue(page.locator("#dock").is_visible())
        page.get_by_role("button", name="Clear ticks").click()
        self.go(page, "today")
        self.assertTrue(page.locator("#dock").is_visible())
        page.clock.run_for((minutes * 60 + 2) * 1000)
        self.assertIn("Time is up", page.inner_text("#dock"))
        self.assertIn("Red Lentil Dal", page.locator("#live").text_content())
        page.locator("#dock button").click()
        self.assertFalse(page.locator("#dock").is_visible())

    def test_a_cook_day_adds_up_its_dishes(self):
        page = self.open("cook/cook-sunday-a")
        want = {}
        for rk, batches in EXAMPLE["cycle"]["sessions"][0]["cook"].items():
            for it in EXAMPLE["recipes"][rk]["items"]:
                key, amount = M._item(it)[:2]
                want[key] = want.get(key, 0) + amount * batches
        page.locator("#everything > summary").click()
        rows = dict(zip(page.locator("#everything .txt > span:first-child").all_inner_texts(), page.locator("#everything .amt").all_inner_texts()))
        want = {EXAMPLE["ingredients"][k]["name"]: v for k, v in want.items() if k != "water"}
        self.assertEqual(sorted(rows), sorted(want))
        for name, amount in want.items():
            value, unit = rows[name].replace(",", "").split(" ")
            self.assertAlmostEqual(float(value) * (1000 if unit in ("kg", "L") else 1), amount, delta=max(5, amount * .005), msg=name)
        self.assertRegex(page.locator("header").inner_text(), "next on Sun,? 15 Nov")
        # every dish has its own ticks
        page.locator("#dish0 > summary").click()
        page.locator("#dish0 input").first.check()
        self.assertRegex(page.locator("#dish0 .count").inner_text(), r"^1/\d+$")
        self.assertRegex(page.locator("#dish1 .count").inner_text(), r"^0/\d+$")

    def test_nutrition_for_a_portion_or_the_whole_batch(self):
        page = self.open("recipe/dal")
        page.locator("#nutrition > summary").click()
        one = float(re.search(r"Iron\s+≥? ?([\d.]+) mg", page.inner_text("#nutrition"))[1])
        page.get_by_role("button", name="Whole batch").click()
        batch = float(re.search(r"Iron\s+≥? ?([\d.]+) mg", page.inner_text("#nutrition"))[1])
        self.assertAlmostEqual(batch, one * 5, delta=0.3)
        self.assertTrue(page.locator("#nutrition").evaluate("d => d.open"))


class Layout(PageCase):
    VIEWS = ["today", "week", "shop", "cook", "cook/cook-sunday-a", "recipes", "recipe/dal", "recipe/oat_bowl"]
    LANGUAGE = "en"

    @classmethod
    def plan(cls):
        return example(language=cls.LANGUAGE, allergies={"status": "known", "items": ["soy", "sesame"]})

    def unfold(self, page):
        if page.locator("[data-act=more]").count():
            page.locator("[data-act=more]").first.click()
        page.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true; })")

    def test_nothing_is_wider_than_a_small_phone(self):
        page = self.open(viewport={"width": 320, "height": 640})
        # the page uses the system's font, and some are much wider than others: then the amino acid table may scroll in its card
        for spacing, scrolls in (("normal", ".chips, .sr"), (".07em", ".chips, .sr, .pq *")):
            page.evaluate("s => { document.body.style.letterSpacing = s; }", spacing)
            for route in self.VIEWS:
                where = (route, spacing)
                self.go(page, route)
                self.unfold(page)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320, where)
                outside = page.evaluate("""scrolls => [...document.querySelectorAll('#view *')].filter(e => { const r = e.getBoundingClientRect();
                    return r.width && (r.right > 321 || r.left < -1) && !e.closest(scrolls); }).map(e => e.outerHTML.slice(0, 90))""", scrolls)
                self.assertEqual(outside, [], where)
                narrow = page.evaluate("""[...document.querySelectorAll('.txt, .what, .dishes, .loose > span:first-child, .recipes a.hue > span:nth-child(2)')]
                    .filter(e => e.checkVisibility() && e.getBoundingClientRect().width < 120).map(e => e.outerHTML.slice(0, 90))""")
                self.assertEqual(narrow, [], where)
                spills = page.evaluate("""[...document.querySelectorAll('h1, .what, .txt, .dishes, .dish > *, .facts li > *, .recipes a > *, summary > *')]
                    .filter(e => e.checkVisibility() && getComputedStyle(e).display !== 'inline' && e.scrollWidth > e.clientWidth + 1)
                    .map(e => e.outerHTML.slice(0, 90))""")               # a long word runs into the column beside it
                self.assertEqual(spills, [], where)

    def test_larger_text_fits_a_small_phone(self):
        page = self.open(viewport={"width": 320, "height": 640})
        page.evaluate("document.documentElement.style.fontSize = '150%'")
        self.assertEqual(page.evaluate("[...document.querySelectorAll('#nav a')].filter(e => e.scrollWidth > e.clientWidth).map(e => e.textContent)"), [])
        for route in self.VIEWS:
            self.go(page, route)
            self.unfold(page)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320, route)

    def test_things_to_tap_are_big_enough(self):
        page = self.open()
        for route in self.VIEWS:
            self.go(page, route)
            self.unfold(page)
            small = page.evaluate("""[...document.querySelectorAll('button, summary, label, #nav a')].filter(e => e.checkVisibility()
                && e.getBoundingClientRect().height < 44).map(e => e.outerHTML.slice(0, 90))""")
            self.assertEqual(small, [], route)
            links = page.evaluate("""[...document.querySelectorAll('#view a')].filter(e => e.checkVisibility()
                && e.getBoundingClientRect().height < 18).map(e => e.outerHTML.slice(0, 90))""")
            self.assertEqual(links, [], route)

    def test_the_allergy_banner_is_in_every_view(self):
        page = self.open()
        word = {"en": "ALLERGEN CONFLICT", "de": "Soja"}[self.LANGUAGE]
        for route in self.VIEWS:
            self.go(page, route)
            self.assertTrue(page.locator("#alerts").is_visible(), route)
            self.assertIn(word, page.inner_text("#alerts"), route)

    def test_no_page_asks_the_network_for_anything(self):
        context, asked = self.context(offline=False), []
        context.on("request", lambda r: None if r.url.startswith(("file:", "data:")) else asked.append(r.url))
        for name in self.urls:
            page = self.open(name=name, context=context)
            for route in self.VIEWS if name == "meal-plan" else []:
                self.go(page, route)
        self.assertEqual(asked, [])

    def test_handouts_are_the_same_view_without_the_tabs(self):
        for name, route in (("dal", "recipe/dal"), ("cook-sunday-a", "cook/cook-sunday-a"), ("shopping-list", "shop")):
            app, handout = self.open(route), self.open(name=name)
            self.assertEqual(app.locator("#nav a").count(), 5)
            self.assertFalse(handout.locator("#nav").is_visible())
            self.assertEqual(handout.locator("h1").inner_text(), app.locator("h1").inner_text())
            self.assertEqual(handout.locator("label.row").all_inner_texts(), app.locator("label.row").all_inner_texts())
            self.assertEqual(handout.locator("#view a[href^='#']").count(), 0)   # nothing that leads nowhere


class GermanLayout(Layout):
    LANGUAGE = "de"

    @classmethod
    def plan(cls):
        p = super().plan()
        p["recipes"]["oat_bowl"]["title"] = "Haferflocken-Frühstücksschüssel"
        p["recipes"]["curry"]["title"] = "Süßkartoffelkichererbsencurry"
        p["days"]["Wed"]["meals"][0]["name"] = "Haferflockenfrühstück"
        p["ingredients"]["lentils"]["name"] = "Berglinsen, Erzeugergemeinschaftsware"
        return p

    def test_words_dates_and_numbers_are_german(self):
        page = self.open()
        self.assertEqual(page.locator("html").get_attribute("lang"), "de")
        self.assertEqual(page.locator("h1").inner_text(), "Mittwoch")
        self.assertIn("4. November", page.locator(".pager").inner_text())
        self.assertEqual(page.locator("#nav a").first.inner_text(), UI["de"]["nav_today"])
        self.go(page, "shop")
        self.assertRegex(page.locator("details.run.next .when").inner_text(), r"\d+,\d\d\s€")
        english = [v for k, v in UI["en"].items() if len(v) > 12 and "{" not in v and v != UI["de"][k]]
        for route in self.VIEWS:
            self.go(page, route)
            self.unfold(page)
            text = page.inner_text("body")
            self.assertEqual([v for v in english if v in text], [], route)


class WithoutNumbers(PageCase):
    """meta.show_numbers = false: for minors, pregnancy or a history of disordered eating."""
    @staticmethod
    def plan():
        return example(show_numbers=False)

    def test_no_calories_or_macros_anywhere(self):
        page = self.open()
        for route in [*Layout.VIEWS, "recipe/pwo"]:
            self.go(page, route)
            page.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true; })")
            text = page.inner_text("#view")
            self.assertNotRegex(text, r"(?i)kcal|\bg (protein|carbs|fat|fibre)|leucine|your daily targets", route)
        self.go(page, "today")
        self.assertIn("70 g", page.inner_text("#rail"))                     # amounts to cook and eat stay
        for name in ("dal", "cook-sunday-a", "shopping-list"):
            self.assertNotIn("kcal", self.open(name=name).inner_text("#view"), name)


class OtherSettings(PageCase):
    def test_two_plans_in_one_browser_keep_their_ticks_apart(self):
        context, pages = self.context(), []
        for who in ("anna", "ben"):
            out = os.path.join(self.tmp.name, who)
            os.makedirs(out)
            url = render(example(id=who), out)["meal-plan"]
            page = context.new_page()
            self.set_clock(page, "2026-11-04T11:40")
            pages.append((page, url))
        anna, ben = pages
        for route, box in (("recipe/dal", "#ing input"), ("shop", "details.run.next input"), ("today", ".meal input")):
            for page, url in pages:
                page.goto(url + "#" + route)
                page.reload()
            anna[0].locator(box).first.check()
            ben[0].reload()
            self.assertFalse(ben[0].locator(box).first.is_checked(), route)
            anna[0].reload()
            self.assertTrue(anna[0].locator(box).first.is_checked(), route)

    def test_a_sandboxed_preview_works_and_says_that_ticks_are_not_kept(self):
        host = os.path.join(self.tmp.name, "host.html")
        with open(self.urls["meal-plan"][7:], encoding="utf-8") as f:
            srcdoc = f.read().replace("&", "&amp;").replace('"', "&quot;")
        with open(host, "w", encoding="utf-8") as f:
            f.write(f'<!doctype html><title>Host</title><iframe sandbox="allow-scripts" style="width:390px;height:800px" srcdoc="{srcdoc}"></iframe>')
        page = self.context().new_page()
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.set_clock(page, "2026-11-04T11:40")
        page.goto("file://" + host)
        frame = page.frame_locator("iframe")
        frame.locator("#nav a").nth(4).click()
        frame.get_by_role("link", name="Red Lentil Dal").click()
        box = frame.locator("#ing input").first
        box.check()
        frame.locator("#nav a").nth(0).click()
        self.assertEqual(frame.locator("h1").inner_text(), "Wednesday")
        self.assertIn("cannot save your ticks", frame.locator("#view").inner_text())
        frame.locator("#nav a").nth(4).click()
        frame.get_by_role("link", name="Red Lentil Dal").click()
        self.assertTrue(box.is_checked())                                   # kept while the preview is open

    def test_without_javascript_it_says_what_to_do(self):
        page = self.open(java_script_enabled=False)
        self.assertIn("open it in a browser", page.inner_text("body"))

    def test_the_printed_week_has_every_meal_with_amounts(self):
        page = self.open("week")
        page.emulate_media(media="print")
        self.assertFalse(page.locator("#nav").is_visible())
        self.assertEqual(page.locator(".sheet > div").count(), 7)
        text = page.inner_text(".sheet")
        for wd in M.WEEKDAYS:
            for m in EXAMPLE["days"][wd]["meals"]:
                self.assertIn(m["name"], text)
        self.assertIn("Avocado 70 g", text)
        self.assertIn("Weekly Rice Batch 1 training bag", text)

    def test_printouts_stay_short(self):
        """The week goes on the fridge and a recipe on the worktop: two sheets at most, whatever the installed fonts."""
        for name, route in (("meal-plan", "week"), ("dal", ""), ("oat_bowl", "")):
            pdf = self.open(route, name=name).pdf(format="A4", prefer_css_page_size=True)
            self.assertLessEqual(len(re.findall(rb"/Type\s*/Page\b", pdf)), 2, name)


if __name__ == "__main__":
    unittest.main()
