"""Issue #7: plan strings are data — they must never become markup or script in generated pages."""
import copy, json, os, re, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import mealplan as M
import render_pages as R

PROBE = 'Oats "><img src=x onerror="window.__ingredientInjection=1">'
QUOTES = "Mum's \"special\" <b>oats</b> & co"
SCRIPT_CLOSE = "</script><script>window.__scriptInjection=1</script>"


def page_script():
    with open(os.path.join(ROOT, "assets", "page.html"), encoding="utf-8") as f:
        t = f.read()
    return t[t.index("<script>") + 8:t.index("</script>")]


def template_literals(js):
    """Every template literal of the script, nested ones included, as (tag, static parts, expressions)."""
    found, n = [], len(js)

    def quoted(i, q):
        while js[i] != q:
            i += 2 if js[i] == "\\" else 1
        return i + 1

    def regex(i):
        in_class = False
        while js[i] != "/" or in_class:
            in_class = {"[": True, "]": False}.get(js[i], in_class)
            i += 2 if js[i] == "\\" else 1
        return i + 1

    def code(i, nested):
        """Read code up to the end (or, inside ${…}, to its closing brace); returns the index after it."""
        depth, last = 0, ""
        while i < n:
            c = js[i]
            if js.startswith("//", i):
                i = js.index("\n", i)
                continue
            if js.startswith("/*", i):
                i = js.index("*/", i) + 2
                continue
            if c in "\"'":
                i, last = quoted(i + 1, c), c
                continue
            if c == "/" and (not last or last in "(,=:[!&|?{};+"):       # a regular expression, not a division
                i, last = regex(i + 1), c
                continue
            if c == "`":
                i, last = template(i), c
                continue
            if c == "}" and nested and not depth:
                return i
            depth += {"{": 1, "}": -1}.get(c, 0)
            if not c.isspace():
                last = c
            i += 1
        if nested or depth:
            raise ValueError("unbalanced script")
        return i

    def template(i):
        tag = re.search(r"[\w$]*$", js[max(0, i - 20):i])[0]
        parts, exprs, start = [], [], i + 1
        i += 1
        while js[i] != "`":
            if js.startswith("${", i):
                parts.append(js[start:i])
                end = code(i + 2, True)
                exprs.append(js[i + 2:end].strip())
                i = start = end + 1
            else:
                i += 2 if js[i] == "\\" else 1
        parts.append(js[start:i])
        found.append((tag, parts, exprs))
        return i + 1

    code(0, False)
    return found


class TemplateAudit(unittest.TestCase):
    """Escaping is by construction: html`…` escapes every value put into it, and paint(), the only place that writes
    markup into the page, takes nothing else. These checks make sure nobody walks around that."""
    @classmethod
    def setUpClass(cls):
        cls.js = page_script()
        cls.literals = template_literals(cls.js)

    def test_the_scanner_sees_the_templates(self):
        self.assertGreater(sum(tag == "html" for tag, _, _ in self.literals), 100)
        got = template_literals("const a = /[`'\"]/g.test(x) ? html`<b title=\"${y}\">${z ? `<i>${q}` : ''}</b>` : 1 / 2; // `\n")
        self.assertEqual(got, [("", ["<i>", ""], ["q"]), ("html", ['<b title="', '">', "</b>"], ["y", "z ? `<i>${q}` : ''"])])

    def test_markup_is_written_in_one_place_only(self):
        self.assertEqual(re.findall(r".*innerHTML.*", self.js),
                         ["const paint = (el, h) => { el.innerHTML = str(h); };"])
        self.assertEqual(self.js.count("new Html("), 1)               # only html`…` makes trusted markup
        for sink in ("outerHTML", "insertAdjacentHTML", "document.write", "createContextualFragment", "DOMParser",
                     "setHTML", "srcdoc", "eval(", "new Function", "javascript:"):
            self.assertNotIn(sink, re.sub(r"//.*", "", self.js), sink)

    def test_every_markup_literal_escapes_its_values(self):
        for tag, parts, _ in self.literals:
            if re.search(r"</?[a-zA-Z]", "\0".join(parts)):
                self.assertEqual(tag, "html", parts[0][:80])

    def test_values_stand_where_escaping_protects_them(self):
        """Escaping protects text and quoted attributes. Tag names, unquoted attributes, handlers, URLs and styles need more."""
        for tag, parts, exprs in self.literals:
            if tag != "html":
                continue
            self.assertNotRegex("\0".join(parts), r"\son\w+\s*=", "inline event handler")
            for before, e, after in zip(parts, exprs, parts[1:]):
                self.assertNotRegex(before, r"[=<]$|</$", f"unquoted value: {before[-40:]}${{{e}}}")
                attr = re.search(r'([\w-]+)="([^"]*)$', before)
                if attr and attr[1] in ("href", "src") and not attr[2].startswith("#"):   # "#…" only leads to a view of this page
                    self.assertRegex(e, r"^(safeUrl|recipeLink)\(", f"{attr[0]}${{{e}}}")
                if attr and attr[1] == "style":
                    if attr[2].endswith("width:"):                   # a percentage worked out in the page
                        self.assertTrue(after.startswith("%"), f"{attr[0]}${{{e}}}")
                    else:                                            # the two checked colours (AccentColours below)
                        self.assertRegex(e, r"^hue\([\w.\[\]]+\)$", f"{attr[0]}${{{e}}}")

    def test_esc_covers_quotes_and_links_are_restricted(self):
        self.assertIn('"\'":"&#39;"', self.js)
        self.assertIn('x.protocol === "https:" || x.protocol === "http:"', self.js)


class AccentColours(unittest.TestCase):
    """Accents are written into style attributes, so anything but #RRGGBB is a plan error."""
    def test_only_two_hex_colours_are_accepted(self):
        with open(os.path.join(ROOT, "assets", "example_plan.json"), encoding="utf-8") as f:
            p = json.load(f)
        r = p["recipes"]["dal"]
        r["accent"] = ["#A86F00", "#edbb45"]
        M.validate(p)
        for bad in (["#fff", "#000"], ["#A86F00"], "#A86F00", ["red;}</style><script>window.__x=1</script>", "#000000"],
                    ["#A86F00;background:url(https://x.example/)", "#EDBB45"], ["#A86F00\n", "#EDBB45"], [1, 2]):
            r["accent"] = bad
            with self.assertRaises(M.PlanError, msg=bad) as e:
                M.validate(p)
            self.assertIn("accent", str(e.exception))


def hostile_plan():
    with open(os.path.join(ROOT, "assets", "example_plan.json"), encoding="utf-8") as f:
        p = json.load(f)
    p["ingredients"]["oats"]["name"] = PROBE
    p["ingredients"]["pumpkin"]["name"] = QUOTES
    p["ingredients"]["oats"]["unit"] = "g"
    p["ingredients"]["chia"]["shop"]["link"] = "javascript:window.__linkInjection=1"
    p["ingredients"]["hemp"]["shop"]["pack_label"] = SCRIPT_CLOSE
    r = p["recipes"]["oat_bowl"]
    r["title"] = 'Bowl </title><img src=x onerror="window.__titleInjection=1">'
    r["steps"].append([PROBE, '5"><img src=x onerror="window.__stepInjection=1">'])
    r["notes"].append(SCRIPT_CLOSE)
    p["meta"]["sources"] = [["evil", "javascript:window.__srcInjection=1"], ["ok", "https://fdc.nal.usda.gov/"]]
    p["meta"]["workbook_notes"] = [PROBE, SCRIPT_CLOSE]
    p["days"]["Mon"]["label"] = 'Monday (<img src=x onerror="window.__stepInjection=1">)'
    p["days"]["Mon"]["meals"][0]["name"] = PROBE
    p["cycle"]["sessions"][0]["label"] = 'Sunday "><img src=x onerror="window.__titleInjection=1">'
    p["cycle"]["sessions"][0]["notes"] = [SCRIPT_CLOSE]
    p["shopping"]["fresh_runs"][0]["label"] = PROBE
    return p


class RenderedData(unittest.TestCase):
    def test_script_data_cannot_close_the_script_element(self):
        p = hostile_plan()
        comp = json.loads(json.dumps(M.compute(p), default=M._json_default))
        for kind, ref in (("app", None), ("recipe", "oat_bowl"), ("shopping", None)):
            html = R.fill(R.page_data(p, comp, kind, ref))
            script = html[html.index("const APP = "):]
            script = script[:script.index("\n")]
            self.assertIn("__ingredientInjection", script)
            self.assertNotIn("<", script)
            self.assertNotIn(">", script)
            self.assertNotIn("<img", html[:html.index("<body>")])
            self.assertEqual(html.count("<script"), 1)

    def test_a_placeholder_in_plan_text_is_not_filled_in(self):
        p = hostile_plan()
        p["recipes"]["oat_bowl"]["title"] = "__DATA__ __TITLE__"
        html = R.fill(R.page_data(p, json.loads(json.dumps(M.compute(p), default=M._json_default)), "recipe", "oat_bowl"))
        self.assertIn("<title>__DATA__ __TITLE__</title>", html)


try:
    from playwright.sync_api import sync_playwright
    HAVE_BROWSER = True
except Exception:
    HAVE_BROWSER = False


@unittest.skipUnless(HAVE_BROWSER, "Playwright not installed")
class BrowserProbe(unittest.TestCase):
    def test_no_executable_element_is_created(self):
        p = hostile_plan()
        with tempfile.TemporaryDirectory() as tmp:
            plan_path = os.path.join(tmp, "plan.json")
            with open(plan_path, "w", encoding="utf-8") as f:
                json.dump(p, f)
            sys.argv = ["render_pages.py", plan_path, tmp]
            R.main()
            with sync_playwright() as pw:
                try:
                    browser = pw.chromium.launch()
                except Exception as e:  # no browser binary
                    self.skipTest(f"Chromium not available: {e}")
                monday = p["cycle"]["start_date"]
                views = ["oat_bowl.html", "shopping-list.html", "meal-plan.html#shop", "meal-plan.html#recipe/oat_bowl",
                         f"meal-plan.html#day/{monday}", f"meal-plan.html#week/{monday}", "meal-plan.html#recipes", "meal-plan.html#cook",
                         *(f"meal-plan.html#cook/{c['id']}" for c in R.cookday_pages(p))]
                for page_name in views:
                    page = browser.new_page()
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.clock.set_fixed_time(monday + "T12:00")             # a date the shopping list covers
                    page.goto("file://" + os.path.join(tmp, page_name))
                    unfold = "document.querySelectorAll('details').forEach(d => { d.open = true; })"
                    if "shop" in page_name:
                        page.click("text=All runs")
                        page.evaluate(unfold)
                        page.locator("[data-act=more]").first.click()    # the lines with links
                    page.evaluate(unfold)
                    page.wait_for_timeout(300)
                    flags = page.evaluate("['__ingredientInjection','__titleInjection','__stepInjection','__scriptInjection',"
                                          "'__linkInjection','__srcInjection'].filter(k => window[k])")
                    self.assertEqual(flags, [], page_name)
                    self.assertEqual(page.evaluate("document.querySelectorAll('img, script:not(:first-of-type)').length"), 0, page_name)
                    self.assertEqual(page.evaluate("[...document.querySelectorAll('a[href]')].filter(a => !/^(https?:|#)/.test(a.getAttribute('href')))"
                                                   ".length"), 0, page_name)
                    self.assertEqual(errors, [], page_name)
                    if page_name in ("oat_bowl.html", "meal-plan.html#recipe/oat_bowl"):
                        text = page.inner_text("#ing")
                        self.assertIn('onerror="window.__ingredientInjection=1"', text)   # shown literally
                        self.assertIn(QUOTES, text)
                        self.assertIn(SCRIPT_CLOSE, page.inner_text("#notes"))
                browser.close()


@unittest.skipUnless(HAVE_BROWSER, "Playwright not installed")
class TickIdentity(unittest.TestCase):
    """Review on PR #31: ingredient ticks keep the ingredient's identity, and hostile names round-trip."""
    def render(self, plan, tmp):
        plan_path = os.path.join(tmp, "plan.json")
        with open(plan_path, "w", encoding="utf-8") as f:
            json.dump(plan, f)
        sys.argv = ["render_pages.py", plan_path, tmp, "--only", "oat_bowl", "--no-shopping", "--no-cookdays"]
        R.main()

    def test_replaced_ingredient_starts_unticked(self):
        p = hostile_plan()
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            try:
                browser = pw.chromium.launch()
            except Exception as e:
                self.skipTest(f"Chromium not available: {e}")
            self.render(p, tmp)
            page = browser.new_page()
            url = "file://" + os.path.join(tmp, "oat_bowl.html")
            page.goto(url)
            boxes = page.locator("#ing input[type=checkbox]")
            n = boxes.count()
            for i in range(n):
                boxes.nth(i).check()          # includes the ingredients with quotes and markup in their names
            page.reload()
            self.assertEqual([boxes.nth(i).is_checked() for i in range(n)], [True] * n)
            first = p["recipes"]["oat_bowl"]["items"][0][0]
            p["recipes"]["oat_bowl"]["items"][0][0] = next(k for k in p["ingredients"]
                                                         if k != first and k not in {it[0] for it in p["recipes"]["oat_bowl"]["items"]}
                                                         and p["ingredients"][k].get("unit") == "g")
            self.render(p, tmp)
            page.reload()
            self.assertFalse(boxes.nth(0).is_checked())                     # new ingredient at a ticked position
            self.assertEqual([boxes.nth(i).is_checked() for i in range(1, n)], [True] * (n - 1))
            browser.close()


if __name__ == "__main__":
    unittest.main()
