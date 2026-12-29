#!/usr/bin/env python3
"""Core engine for the athlete-meal-plan skill.

Reads a plan.json (schema: references/plan-format.md) and computes everything the
artifacts need: per-recipe / per-meal / per-day nutrients, amino-acid scores,
batch-portion inventory over the cooking cycle, dated shopping runs with pack
rounding and carry-over, costs, and target checks.

CLI:
  python mealplan.py check   plan.json            -> markdown report (targets, micros, batches, cost)
  python mealplan.py compute plan.json out.json   -> computed.json used by the builders
"""
import functools, json, math, os, re, sys, datetime as dt
from collections import defaultdict, OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import energy

MACROS = ["kcal", "protein_g", "fat_g", "satfat_g", "carb_g", "sugar_g", "fiber_g", "salt_g"]
MICROS = ["thiamin_mg", "riboflavin_mg", "niacin_mg", "pantothenic_mg", "b6_mg", "biotin_ug",
          "folate_ug", "b12_ug", "potassium_mg", "phosphorus_mg", "magnesium_mg", "calcium_mg",
          "zinc_mg", "iron_mg", "selenium_ug", "iodine_ug", "vitA_rae_ug", "vitC_mg", "vitD_ug",
          "vitE_mg", "vitK_ug", "sodium_mg", "nitrate_mg"]
NUTRIENTS = MACROS + MICROS
# Nutrient forms that carry their own upper limits (EFSA): form key -> (parent nutrient, label).
# Values are part of the parent total; per100 may give them explicitly. When absent they default to 0
# only where that is certain (see form_value); otherwise they are unknown and limits stay unresolved.
FORMS = OrderedDict([
    ("retinol_ug", ("vitA_rae_ug", "preformed vitamin A (retinol)")),
    # EFSA 2023: the 1,000 µg UL covers the COMBINED supplemental intake of folic acid and the 5-MTHF salts
    # (L-5-MTHF calcium, (6S)-5-MTHF glucosamine), from supplements and fortified foods — not food folate
    ("folate_added_ug", ("folate_ug", "added/supplemental folate (folic acid + 5-MTHF)")),
    ("magnesium_added_mg", ("magnesium_mg", "added/supplemental magnesium")),
    ("nicotinamide_mg", ("niacin_mg", "nicotinamide")),
    ("nicotinic_acid_mg", ("niacin_mg", "nicotinic acid")),
])
FORM_KEYS = list(FORMS)
# supplement forms that follow from the nutrient itself: every magnesium supplement is supplemental
# magnesium, and every folate supplement (folic acid or a 5-MTHF salt) is supplemental folate
SUPPLEMENT_IS_FORM = {"magnesium_added_mg", "folate_added_ug"}
# older plan files: `folic_acid_ug` was the folate limit's basis (read as the combined form) and a per100 key
# (read as a known PART of added folate only — it cannot rule out added 5-MTHF; see form_amount)
LEGACY_FORMS = {"folic_acid_ug": "folate_added_ug"}
AAS = ["his", "ile", "leu", "lys", "met", "cys", "phe", "tyr", "thr", "trp", "val"]
# FAO 2013 scoring pattern, older child/adolescent/adult, mg per g protein
FAO = {"his": 16, "ile": 30, "leu": 61, "lys": 48, "saa": 23, "aaa": 41, "thr": 25, "trp": 6.6, "val": 40}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAYNAMES = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday",
            "Fri": "Friday", "Sat": "Saturday", "Sun": "Sunday"}

# Labels used by the workbook and pages (key, label, unit)
MICRO_LABELS = OrderedDict([
    ("thiamin_mg", ("B1 Thiamin", "mg")), ("riboflavin_mg", ("B2 Riboflavin", "mg")),
    ("niacin_mg", ("B3 Niacin", "mg")), ("pantothenic_mg", ("B5 Pantothenic acid", "mg")),
    ("b6_mg", ("B6", "mg")), ("biotin_ug", ("B7 Biotin", "µg")), ("folate_ug", ("B9 Folate", "µg")),
    ("b12_ug", ("B12", "µg")), ("potassium_mg", ("Potassium (K)", "mg")),
    ("phosphorus_mg", ("Phosphorus (P)", "mg")), ("magnesium_mg", ("Magnesium (Mg)", "mg")),
    ("calcium_mg", ("Calcium (Ca)", "mg")), ("zinc_mg", ("Zinc (Zn)", "mg")), ("iron_mg", ("Iron (Fe)", "mg")),
    ("selenium_ug", ("Selenium (Se)", "µg")), ("iodine_ug", ("Iodine (I)", "µg")),
    ("vitA_rae_ug", ("Vitamin A", "µg RAE")), ("vitC_mg", ("Vitamin C", "mg")), ("vitD_ug", ("Vitamin D", "µg")),
    ("vitE_mg", ("Vitamin E", "mg")), ("vitK_ug", ("Vitamin K", "µg")), ("sodium_mg", ("Sodium (Na)", "mg")),
    ("nitrate_mg", ("Nitrate", "mg")),
])
AA_LABELS = OrderedDict([("his", "Histidine"), ("ile", "Isoleucine"), ("leu", "Leucine"), ("lys", "Lysine"),
                         ("met", "Methionine"), ("cys", "Cysteine"), ("phe", "Phenylalanine"),
                         ("tyr", "Tyrosine"), ("thr", "Threonine"), ("trp", "Tryptophan"), ("val", "Valine")])


class PlanError(Exception):
    pass


# ----------------------------------------------------------------------------- words on the pages

UI_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "ui.json")


@functools.lru_cache(maxsize=1)
def _ui_languages():
    with open(UI_FILE, encoding="utf-8") as f:
        return json.load(f)


def language(plan):
    """meta.language as a language tag ("en", "de", "de-AT"); English when it is not set."""
    return str(plan.get("meta", {}).get("language") or "en")


def labels(plan):
    """Every fixed word on the pages: English, replaced by the built-in language meta.language names, replaced
    by meta.ui (the athlete's own wording, or a language that is not built in)."""
    built_in = _ui_languages()
    return {**built_in["en"], **built_in.get(language(plan).split("-")[0].lower(), {}),
            **(plan.get("meta", {}).get("ui") or {})}


def missing_labels(plan):
    """Labels that will show in English although the plan asks for another language."""
    built_in = _ui_languages()
    lang = language(plan).split("-")[0].lower()
    if lang in built_in:
        return []
    return sorted(set(built_in["en"]) - set(plan.get("meta", {}).get("ui") or {}))


def say(text, **values):
    """Fill {placeholders} in a label; unknown ones stay as they are. Never str.format: labels come from the plan."""
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), text)


# ----------------------------------------------------------------------------- loading

def load(path):
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    validate(plan)
    return plan


def _item(it):
    """Recipe item -> (key, amount, note, display). Accepts list or dict."""
    if isinstance(it, dict):
        return it["ingredient"], float(it["amount"]), it.get("note"), it.get("display")
    it = list(it) + [None, None]
    return it[0], float(it[1]), it[2], it[3]


ALLERGY_STATUSES = ("none", "known", "unknown")
CLOCK = re.compile(r"([01]?\d|2[0-3]):[0-5]\d")
HEX_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")


def _ui_errors(ui):
    """meta.ui may only replace labels that exist, and only use the placeholders the original fills in."""
    if not isinstance(ui, dict):
        return ["meta.ui must be an object of labels (see assets/ui.json)"]
    en, errs = _ui_languages()["en"], []
    for k, v in ui.items():
        if k not in en:
            errs.append(f"meta.ui: unknown label '{k}' (see assets/ui.json)")
        elif not isinstance(v, str) or not v.strip():
            errs.append(f"meta.ui.{k} must be text")
        else:
            used, filled = set(re.findall(r"\{\w+\}", v)), set(re.findall(r"\{\w+\}", en[k]))
            if used - filled:
                errs.append(f"meta.ui.{k}: nothing fills in {', '.join(sorted(used - filled))}")
            if k.startswith("allergy_") and filled - used:      # without them the line no longer says which food or allergen
                errs.append(f"meta.ui.{k} must contain {', '.join(sorted(filled - used))}")
    return errs


def validate(plan):
    errs = []
    ing = plan.get("ingredients", {})
    rec = plan.get("recipes", {})
    al = plan.get("meta", {}).get("allergies")
    if not isinstance(al, dict) or al.get("status") not in ALLERGY_STATUSES:
        errs.append('meta.allergies.status is required: "none", "known" or "unknown" '
                    '(an unanswered allergy question is "unknown", never "none")')
    elif al["status"] == "known" and not al.get("items"):
        errs.append('meta.allergies.status is "known" but meta.allergies.items is empty')
    elif al["status"] == "none" and al.get("items"):
        errs.append('meta.allergies.status is "none" but items are listed — use "known"')
    names = set()
    for k, v in ing.items():
        if "name" not in v:
            errs.append(f"ingredient {k}: missing name")
        elif v["name"] in names:
            errs.append(f"ingredient name '{v['name']}' is used twice (names are workbook lookup keys)")
        names.add(v.get("name"))
        if "per100" not in v:
            errs.append(f"ingredient {k}: missing per100")
    for k, r in rec.items():
        if r.get("kind") not in ("batch", "single"):
            errs.append(f"recipe {k}: kind must be 'batch' or 'single'")
        for it in r.get("items", []):
            key = _item(it)[0]
            if key not in ing:
                errs.append(f"recipe {k}: unknown ingredient '{key}'")
        acc = r.get("accent")                 # written into the page's CSS, so it must be a colour and nothing else
        if acc is not None and not (isinstance(acc, list) and len(acc) == 2
                                    and all(isinstance(c, str) and HEX_COLOUR.fullmatch(c) for c in acc)):
            errs.append(f'recipe {k}: accent must be two colours, light and dark theme: ["#966300", "#EDBB45"]')
    for wk, dd in [("template", plan.get("days", {}))] + [
            (f"week {w}", d) for w, d in plan.get("week_overrides", {}).items()]:
        for day, d in dd.items():
            if day not in WEEKDAYS:
                errs.append(f"{wk}: unknown day '{day}' (use Mon..Sun)")
            for m in d.get("meals", []):
                for p in m.get("parts", []):
                    if "recipe" in p and p["recipe"] not in rec:
                        errs.append(f"{wk} {day} {m.get('name')}: unknown recipe '{p['recipe']}'")
                    if "ingredient" in p and p["ingredient"] not in ing:
                        errs.append(f"{wk} {day} {m.get('name')}: unknown ingredient '{p['ingredient']}'")
    missing = [d for d in WEEKDAYS if d not in plan.get("days", {})]
    if missing:
        errs.append(f"days missing from template week: {missing}")
    fz = plan.get("meta", {}).get("freezer_portions")
    if fz is not None and (isinstance(fz, bool) or not isinstance(fz, (int, float)) or fz < 0):
        errs.append("meta.freezer_portions must be a number ≥ 0 (0 = no freezer) or left out (capacity not checked)")
    sids = [x["id"] for x in plan.get("cycle", {}).get("sessions", []) if x.get("id")]
    if len(sids) != len(set(sids)):
        errs.append("cycle.sessions: session ids must be unique")
    sd = plan.get("cycle", {}).get("start_date")
    try:
        if dt.datetime.strptime(sd, "%Y-%m-%d").weekday() != 0:
            errs.append("cycle.start_date must be a Monday (week 1, day 1)")
    except (TypeError, ValueError):
        errs.append('cycle.start_date is required: the Monday of week 1 as "YYYY-MM-DD" (every date on the pages is '
                    "counted from it)")
    before = plan.get("shopping", {}).get("batch_days_before", 0)
    if isinstance(before, bool) or not isinstance(before, int) or not 0 <= before <= 6:
        errs.append("shopping.batch_days_before must be a whole number of days from 0 to 6")
    if plan.get("meta", {}).get("ui") is not None:
        errs += _ui_errors(plan["meta"]["ui"])
    if errs:
        raise PlanError("\n".join(errs))


# ----------------------------------------------------------------------------- nutrients

def ing_nutrients(ingr, grams):
    """Nutrients for `grams` of an ingredient. None in per100 = unknown (tracked as missing)."""
    p = ingr["per100"]
    out, missing = {}, {}
    for k in NUTRIENTS:
        v = p.get(k)
        if v is None and k == "sodium_mg" and p.get("salt_g") is not None:
            v = p["salt_g"] * 400.0
        if v is None:
            out[k] = 0.0
            missing[k] = grams
        else:
            out[k] = v * grams / 100.0
    for fk in FORM_KEYS:
        known, complete = form_amount(ingr, fk)
        out[fk] = known * grams / 100.0      # a known part counts even when the rest is unknown …
        if not complete:
            missing[fk] = grams                # … but the limit stays unresolved unless that part alone exceeds it
    aa = ingr.get("aa") or {}
    aa_out = {a: (aa.get(a) or 0.0) * grams / 100.0 for a in AAS}
    dig = ingr.get("digestibility", 0.85)
    return out, missing, aa_out, dig


def form_amount(ingr, fk):
    """(known per-100 amount of a nutrient form, complete?). complete=False means the true amount may be
    higher than `known` (0 when nothing is known), so a limit on that form cannot be confirmed.

    - given in per100 → that value, complete
    - legacy `folic_acid_ug` for added folate → a KNOWN PART only: folic acid says nothing about added
      5-MTHF, so the combined amount stays open unless no folate was added at all (PR #48 review)
    - otherwise form_value() below: a value → complete, None → (0, incomplete)"""
    p = ingr["per100"]
    if p.get(fk) is not None:
        return float(p[fk]), True
    parent = FORMS[fk][0]
    for old, new in LEGACY_FORMS.items():
        if new == fk and p.get(old) is not None and p.get(parent) != 0:
            fortified = ingr.get("fortified") is True or parent in (ingr.get("fortified_with") or [])
            if not fortified and p[old] == 0:
                return 0.0, True             # nothing added, and folate forms only occur when added
            return float(p[old]), False      # folic acid known; added 5-MTHF unknown
    v = form_value(ingr, fk)
    return (0.0, False) if v is None else (float(v), True)


def form_value(ingr, fk):
    """Per-100 amount of a nutrient form, or None when it cannot be known (legacy keys: see form_amount).

    - given in per100 → that value
    - parent nutrient known to be 0 → 0
    - retinol: plant and fungal foods contain none (their vitamin A is carotenoids), nor do
      non-food ingredients (origin "other": water, salt, pure compounds) → 0
    - added folate, added magnesium, nicotinamide, nicotinic acid only occur when added: 0 unless the
      ingredient lists the parent nutrient in `fortified_with` (or is marked `"fortified": true`)
    """
    p = ingr["per100"]
    if p.get(fk) is not None:
        return p[fk]
    parent = FORMS[fk][0]
    if p.get(parent) == 0:
        return 0.0
    fortified = ingr.get("fortified") is True or parent in (ingr.get("fortified_with") or [])
    if fk == "retinol_ug":
        if ingr.get("origin") in ("plant", "fungal", "other") and not fortified:
            return 0.0
        return None
    return None if fortified else 0.0


class Acc:
    """Accumulates nutrients, missing-data mass, amino acids and digestible protein."""

    def __init__(self):
        self.n = defaultdict(float)
        self.miss = defaultdict(float)
        self.aa = defaultdict(float)
        self.daa = defaultdict(float)  # digestible amino acids
        self.grams = 0.0

    def add_ing(self, ingr, grams):
        n, miss, aa, dig = ing_nutrients(ingr, grams)
        for k, v in n.items():
            self.n[k] += v
        for k, v in miss.items():
            self.miss[k] += v
        for a, v in aa.items():
            self.aa[a] += v
            self.daa[a] += v * dig
        self.grams += grams

    def add(self, other, f=1.0):
        for src, dst in ((other.n, self.n), (other.miss, self.miss), (other.aa, self.aa), (other.daa, self.daa)):
            for k, v in src.items():
                dst[k] += v * f
        self.grams += other.grams * f

    def score(self):
        p = self.n["protein_g"]
        if p < 3 or sum(self.aa.values()) <= 0:
            return None
        d = self.daa
        vals = {"his": d["his"], "ile": d["ile"], "leu": d["leu"], "lys": d["lys"],
                "saa": d["met"] + d["cys"], "aaa": d["phe"] + d["tyr"], "thr": d["thr"],
                "trp": d["trp"], "val": d["val"]}
        scores = {k: round(v * 1000.0 / p / FAO[k] * 100) for k, v in vals.items()}
        lim = min(scores, key=scores.get)
        return {"scores": scores, "limiting": lim, "diaas_est": scores[lim]}

    def mshare(self):
        if self.grams <= 0:
            return {}
        return {k: round(v / self.grams, 3) for k, v in self.miss.items() if v / self.grams > 0.001}

    def export(self, nd=3):
        return {"n": {k: round(self.n.get(k, 0.0), nd) for k in NUTRIENTS},
                "forms": {k: round(self.n.get(k, 0.0), nd) for k in FORM_KEYS},
                "aa": {a: round(self.aa.get(a, 0.0), nd) for a in AAS},
                "score": self.score(), "mshare": self.mshare(),
                # unfiltered and unrounded: grams of food with an unknown amount of each form. mshare is for
                # display and drops shares ≤ 0.1 %; limit checks must see even a pinch of a fortified food.
                "form_missing_g": {k: self.miss[k] for k in FORM_KEYS if self.miss.get(k, 0) > 0},
                # the same for every nutrient: a total upper limit is only verified when this is 0 — a few
                # grams of a concentrated source can carry a total over its limit (PR #48 review)
                "missing_g": {k: self.miss[k] for k in NUTRIENTS if self.miss.get(k, 0) > 0}}


def recipe_acc(plan, rkey):
    r = plan["recipes"][rkey]
    acc = Acc()
    for it in r.get("items", []):
        key, amt, _, _ = _item(it)
        acc.add_ing(plan["ingredients"][key], amt)
    return acc  # whole recipe (batch) / one serving (single)


def recipe_portion_acc(plan, rkey):
    r = plan["recipes"][rkey]
    whole = recipe_acc(plan, rkey)
    if r["kind"] == "batch":
        a = Acc()
        a.add(whole, 1.0 / float(r["portions"]))
        return a
    return whole


def part_lines(plan, part):
    """Expand a meal part into ingredient lines: (ing_key, grams, subgroup, from_batch_recipe_or_None)."""
    if "ingredient" in part:
        return [(part["ingredient"], float(part["amount"]), part.get("label", ""), None)]
    rkey = part["recipe"]
    r = plan["recipes"][rkey]
    por = float(part.get("portions", 1))
    lines = []
    if r["kind"] == "batch":
        f = por / float(r["portions"])
        tag = f"{r['title']} · {fmt_num(por)} of {fmt_num(r['portions'])} portions"
        for it in r["items"]:
            k, amt, _, _ = _item(it)
            lines.append((k, amt * f, tag, rkey))
    else:
        tag = r["title"] + ("" if por == 1 else f" × {fmt_num(por)}")
        for it in r["items"]:
            k, amt, _, _ = _item(it)
            lines.append((k, amt * por, tag, None))
    return lines


def fmt_num(x):
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


def day_def(plan, week, day):
    ov = plan.get("week_overrides", {}).get(str(week), {})
    return ov.get(day) or plan["days"][day]


def day_groups(plan):
    """Every distinct day definition actually eaten in the cycle.

    Returns, per weekday, one group for the template definition (the weeks that use it) and one
    group per distinct week override (identical overrides in several weeks are grouped). Each group:
    {"day", "weeks", "override", "def", "label"}; groups with no weeks are omitted.
    """
    W = cycle_weeks(plan)
    out = []
    for day in WEEKDAYS:
        tmpl = plan["days"][day]
        groups = OrderedDict()
        for w in range(1, W + 1):
            d = day_def(plan, w, day)
            key = "template" if d is tmpl else json.dumps(d, sort_keys=True)
            g = groups.setdefault(key, {"day": day, "weeks": [], "override": key != "template", "def": d})
            g["weeks"].append(w)
        for g in groups.values():
            all_weeks = len(g["weeks"]) == W
            g["label"] = day if (all_weeks and not g["override"]) else f"{day} (wk {', '.join(map(str, g['weeks']))})"
            out.append(g)
    return out


def day_meals(d):
    """Meals of a day in the order they are eaten. Times decide when every meal has one, except when the list
    already runs around the clock once (a night shift: 18:00 … 23:00, 03:00 … 08:00), which stays as written."""
    meals = d.get("meals", [])
    times = [str(m.get("time") or "").rjust(5, "0") for m in meals]
    if not all(CLOCK.fullmatch(x) for x in times):
        return meals
    steps_back = sum(a > b for a, b in zip(times, times[1:] + times[:1]))
    if steps_back <= 1:
        return meals
    return [m for _, m in sorted(zip(times, meals), key=lambda x: x[0])]


def meal_acc(plan, meal):
    acc = Acc()
    for p in meal.get("parts", []):
        for k, g, _, _ in part_lines(plan, p):
            acc.add_ing(plan["ingredients"][k], g)
    return acc


def day_acc(plan, d):
    acc = Acc()
    meals = []
    for m in day_meals(d):
        ma = meal_acc(plan, m)
        acc.add(ma)
        meals.append((m, ma))
    return acc, meals


# ----------------------------------------------------------------------------- calendar

def run_date(plan, week, day, prior=False):
    sd = plan.get("cycle", {}).get("start_date")
    if not sd:
        return None
    base = dt.date.fromisoformat(sd)
    return base + dt.timedelta(days=7 * (week - 1) + WEEKDAYS.index(day) - (7 if prior else 0))


def cycle_weeks(plan):
    return int(plan.get("cycle", {}).get("weeks", 1))


def sessions(plan):
    """Expand cooking sessions into concrete (week, day, prior, {recipe: batches})."""
    out = []
    for s in plan.get("cycle", {}).get("sessions", []):
        weeks = s.get("weeks") or list(range(1, cycle_weeks(plan) + 1))
        for w in weeks:
            out.append({"week": w, "day": s.get("day", "Sun"), "prior": bool(s.get("prior", False)),
                        "label": s.get("label") or labels(plan)["cook_day"], "cook": s["cook"]})
    return out


def _units(plan, rk):
    """Freezer containers per portion: recipe.storage_units (containers per batch) / portions."""
    r = plan["recipes"][rk]
    if r.get("storage_units") is None:
        return 1.0
    return float(r["storage_units"]) / float(r["portions"])


def _ordkey(week, day, prior, phase):
    # phase 0 = shopping, 1 = cooking, 2 = eating, so a same-day cook feeds that day's meals
    return (7 * (week - 1) + WEEKDAYS.index(day) - (7 if prior else 0), phase)


# ----------------------------------------------------------------------------- batch inventory

def surplus_policy(plan):
    """cycle.surplus_policy: what happens to batch portions that pile up when a recipe is cooked more
    than it is eaten.
      {"mode": "discard", "keep": 2}              at each cycle end — just before a recipe's first batch of
                                                  the new cycle — portions above `keep` per recipe (or
                                                  {"recipe": n}) are given away / thrown out — modelled
      {"mode": "horizon", "cycles": 6}            no policy; the freezer is verified for this many cycles only
    Missing = no policy: a growing surplus is flagged and nothing is certified beyond the simulation."""
    return plan.get("cycle", {}).get("surplus_policy") or {}


DISCARD_MAX_CYCLES = 64


def _keep_limit(pol, rk):
    keep = pol.get("keep", 0)
    return float(keep.get(rk, 0)) if isinstance(keep, dict) else float(keep)


def _simulate_batches(plan, cycles, pol, batch):
    """One run of the batch-portion simulation over `cycles` cycles (see inventory())."""
    W = cycle_weeks(plan)
    discard = pol.get("mode") == "discard"
    events = []          # (t, phase, owner cycle, week, day, recipe, qty) — phase 0 discard, 1 cook, 2 eat
    end = cycles * 7 * W
    # one cycle beyond the horizon contributes only its events that happen before the horizon ends —
    # the next cycle's prior: true cook feeds the last cycle's Sunday meals
    for c in range(cycles + 1):
        first_cook = {}
        for s in sessions(plan):
            t = _ordkey(s["week"], s["day"], s["prior"], 1)
            for rk, n in s["cook"].items():
                tt = c * 7 * W + t[0]
                if c == cycles and tt >= end:
                    continue
                events.append((tt, 1, c, s["week"], s["day"], rk, n * float(plan["recipes"][rk]["portions"])))
                if rk not in first_cook or tt < first_cook[rk][0]:
                    first_cook[rk] = (tt, s["week"], s["day"])
        # the surplus policy acts at the cycle's chronological boundary for each recipe: just before its
        # first batch of the new cycle comes in (with prior: true that is the Sunday before week 1, ahead
        # of the old cycle's Sunday meal). Portions eaten before that first cook are never discarded.
        if discard and c > 0:
            for rk, (tt, w, day) in first_cook.items():
                events.append((tt, 0, c, w, day, rk, None))
        if c == cycles:
            continue
        for w in range(1, W + 1):
            for day in WEEKDAYS:
                d = day_def(plan, w, day)
                for m in d.get("meals", []):
                    for p in m.get("parts", []):
                        if "recipe" in p and plan["recipes"][p["recipe"]]["kind"] == "batch":
                            t = _ordkey(w, day, False, 2)
                            events.append((c * 7 * W + t[0], 2, c, w, day, p["recipe"], -float(p.get("portions", 1))))
    events.sort(key=lambda e: (e[0], e[1]))
    st = {"stock": defaultdict(float), "peak": defaultdict(float), "peak_by_cycle": defaultdict(float),
          "shortfalls": [], "eaten": defaultdict(lambda: defaultdict(float)),
          "cooked": defaultdict(lambda: defaultdict(float)), "discarded": defaultdict(lambda: defaultdict(float))}
    stock = st["stock"]
    for t, ph, c, w, day, rk, q in events:
        if ph == 0:
            limit = _keep_limit(pol, rk)
            if stock[rk] > limit:
                st["discarded"][c][rk] += stock[rk] - limit
                stock[rk] = limit
            continue
        stock[rk] += q
        if q < 0:
            st["eaten"][c][rk] += -q
            if stock[rk] < -1e-9:
                st["shortfalls"].append({"cycle": c + 1, "week": w, "day": day, "recipe": rk, "short": round(-stock[rk], 2)})
                stock[rk] = 0.0   # the missing portion came from elsewhere (a start-up cook); no debt carries on
        else:
            st["cooked"][c][rk] += q
        total = sum(v * _units(plan, k) for k, v in stock.items() if v > 0)
        st["peak_by_cycle"][c] = max(st["peak_by_cycle"][c], total)
        if c == cycles - 1:
            st["peak"][rk] = max(st["peak"][rk], stock[rk])
    return st


def _discard_converged(st, cycles, batch):
    """Discard mode is steady only when the last cycle repeats the one before: same freezer peak, same
    discards, and every recipe's cooked − eaten − discarded back at zero (nothing left accumulating)."""
    if cycles < 2:
        return False
    a, b = cycles - 2, cycles - 1
    if abs(st["peak_by_cycle"][a] - st["peak_by_cycle"][b]) > 1e-6:
        return False
    for rk in batch:
        if abs(st["discarded"][a][rk] - st["discarded"][b][rk]) > 1e-6:
            return False
        if st["cooked"][b][rk] - st["eaten"][b][rk] - st["discarded"][b][rk] > 1e-6:
            return False
    return True


def inventory(plan, cycles=3):
    """Simulate batch portions over several cycles. Returns per-recipe stats, shortfalls, and whether
    the freezer actually reaches a steady state (no recipe accumulating spare portions every cycle).
    With a discard policy the simulation runs until it has converged (up to DISCARD_MAX_CYCLES), so a
    `keep` level the stock only reaches after many cycles is not mistaken for a steady state."""
    batch = [k for k, r in plan["recipes"].items() if r["kind"] == "batch"]
    pol = surplus_policy(plan)
    mode = pol.get("mode")
    if mode == "horizon":
        cycles = max(cycles, int(pol.get("cycles", cycles)))
    st = _simulate_batches(plan, cycles, pol, batch)
    converged = None
    if mode == "discard":
        while not (converged := _discard_converged(st, cycles, batch)) and cycles < DISCARD_MAX_CYCLES:
            cycles = min(DISCARD_MAX_CYCLES, cycles * 2)
            st = _simulate_batches(plan, cycles, pol, batch)
    last = cycles - 1
    cooked, eaten, discarded = st["cooked"][last], st["eaten"][last], st["discarded"][last]
    per = {}
    for rk in batch:
        per[rk] = {"title": plan["recipes"][rk]["title"], "eaten": eaten[rk], "cooked": cooked[rk],
                   "spare": cooked[rk] - eaten[rk], "peak_stored": round(st["peak"][rk], 2)}
    # drift: freezer contents keep rising from one cycle to the next (spare portions accumulate);
    # in discard mode only what the policy has not yet removed counts
    growing = {rk: cooked[rk] - eaten[rk] - discarded[rk] for rk in batch
               if cooked[rk] - eaten[rk] - discarded[rk] > 1e-9}
    if mode == "discard" and not converged and not growing:
        growing = {rk: v["spare"] for rk, v in per.items() if v["spare"] > 1e-9}
    drift = round(sum(v * _units(plan, rk) for rk, v in growing.items()), 2)   # containers added per cycle
    steady = bool(converged) if mode == "discard" else not growing
    return {"per_recipe": per, "peak_total_portions": round(st["peak_by_cycle"][last], 2),
            "peak_by_cycle": [round(st["peak_by_cycle"][c], 2) for c in range(cycles)],
            "steady": steady, "growing": growing if not steady else {}, "drift_per_cycle": drift if not steady else 0.0,
            "cycles_simulated": cycles, "policy": mode, "converged": converged,
            "discarded_per_cycle": {rk: round(v, 2) for rk, v in discarded.items() if v > 1e-9},
            "steady_shortfalls": [s for s in st["shortfalls"] if s["cycle"] == cycles],
            "startup_shortfalls": [s for s in st["shortfalls"] if s["cycle"] == 1]}


# ----------------------------------------------------------------------------- shopping

def _runs(plan):
    """Concrete shopping runs for one cycle: list of dicts with week/day/prior/kind/covers."""
    W, L = cycle_weeks(plan), labels(plan)
    cfg = plan.get("shopping", {})
    runs = []
    st = cfg.get("stock_run", {"day": "Sat", "prior": True})
    runs.append({"id": "stock", "kind": "stock", "week": 1, "day": st.get("day", "Sat"), "prior": st.get("prior", True),
                 "label": st.get("label") or L["run_stock"], "store": st.get("store", "")})
    for i, s in enumerate(sessions(plan)):
        runs.append({"id": f"batch-{s['week']}-{i}", "kind": "batch", "week": s["week"], "day": s["day"],
                     "prior": s["prior"], "label": (cfg.get("batch_label") or L["run_batch"]) + f" · {s['label']}",
                     "store": cfg.get("batch_store", ""), "session": s})
    fr = cfg.get("fresh_runs") or [{"day": "Sat", "prior": True, "covers": WEEKDAYS}]
    for w in range(1, W + 1):
        for j, f in enumerate(fr):
            runs.append({"id": f"fresh-{w}-{j}", "kind": "fresh", "week": w, "day": f["day"],
                         "prior": f.get("prior", False), "covers": f.get("covers", WEEKDAYS),
                         "label": f.get("label") or L["run_fresh"], "store": f.get("store", "")})
    for r in runs:
        # shops may be closed on the cook day (Sundays): shopping.batch_days_before buys that many days ahead
        before = cfg.get("batch_days_before", 0) if r["kind"] == "batch" else 0
        day, phase = _ordkey(r["week"], r["day"], r["prior"], 0)
        date = run_date(plan, r["week"], r["day"], r["prior"])
        r["t"], r["date"] = (day - before, phase), date and date - dt.timedelta(days=before)
    runs.sort(key=lambda r: r["t"])
    return runs


def _buy(ingr):
    sh = ingr.get("shop")
    if not sh:
        return "none"
    return sh.get("buy", "stock")


def horizon_cycles(plan):
    """How many cycles the shopping list is computed for: shopping.horizon_cycles, else about one year."""
    h = plan.get("shopping", {}).get("horizon_cycles")
    return int(h) if h else max(4, math.ceil(52 / cycle_weeks(plan)))


def shopping(plan, cycles=None):
    """Dated shopping runs for the coming cycle (cycle 1, dates from cycle.start_date) with pack
    rounding, carry-over of leftovers (FIFO, with expiry from shop.shelf_days) and per-cycle pack
    counts so alternating buys ("2 bags one cycle, 1 the next") and slow movers ("lasts ~3 cycles")
    are visible. Cost is reported three ways:
      - first_cycle_till_cost: what cycle 1 costs at the till (includes stocking slow movers)
      - cycle_cost / weekly_cost: recurring cost = value of the food eaten (need / pack x price, so slow
        movers keep their share however long a pack lasts) + value of what is thrown away (leftovers
        with carry: false, lots that expire), measured from the discards in a long simulation. Use this
        for the budget. Stock that merely carries over is neither cost nor waste.
      - consumed_value_per_cycle / waste_per_cycle: the two parts."""
    W = cycle_weeks(plan)
    cycles = cycles or horizon_cycles(plan)   # every cycle the list can show is simulated — nothing is extrapolated
    ING = plan["ingredients"]
    runs = _runs(plan)
    warnings = []
    # demand[run_id][ingredient] = list of [day_offset, grams]: what that run must supply, and when it is
    # eaten or cooked (day 0 = Monday of week 1). Dates matter: a purchase must come before use and
    # the food must still be within its shelf life on the day it is used.
    demand = defaultdict(lambda: defaultdict(list))
    fresh_by_week_day = {}
    for r in runs:
        if r["kind"] == "fresh":
            for d in r["covers"]:
                if (r["week"], d) in fresh_by_week_day:
                    warnings.append(f"week {r['week']} {d} is covered by two fresh runs")
                fresh_by_week_day[(r["week"], d)] = r["id"]
    batch_run_for = {(r["week"], r["day"], r["prior"]): r["id"] for r in runs if r["kind"] == "batch"}

    def add(k, g, rid, when):
        b = _buy(ING[k])
        if b == "none":
            return
        if b == "stock":
            demand["stock"][k].append([when, g])
        elif rid:
            demand[rid][k].append([when, g])

    for w in range(1, W + 1):
        for day in WEEKDAYS:
            when = _ordkey(w, day, False, 2)[0]
            for m in day_def(plan, w, day).get("meals", []):
                for p in m.get("parts", []):
                    r = plan["recipes"][p["recipe"]] if "recipe" in p else {}
                    if r.get("kind") == "batch":
                        continue  # bought with the cook session
                    used = when - 1 if r.get("night_before") else when     # made the evening before it is eaten
                    for k, g, _, _ in part_lines(plan, p):
                        rid = fresh_by_week_day.get((w, day))
                        if not rid and _buy(ING[k]) not in ("stock", "none"):
                            warnings.append(f"no fresh run covers week {w} {day} ({ING[k]['name']})")
                        add(k, g, rid, used)
    for s in sessions(plan):
        rid = batch_run_for[(s["week"], s["day"], s["prior"])]
        when = _ordkey(s["week"], s["day"], s["prior"], 1)[0]
        for rk, n in s["cook"].items():
            for it in plan["recipes"][rk]["items"]:
                k, amt, _, _ = _item(it)
                add(k, amt * n, rid, when)

    def label(off):
        d = run_date(plan, 1, "Mon") + dt.timedelta(days=off) if plan.get("cycle", {}).get("start_date") else None
        return d.isoformat() if d else f"day {off}"

    # lots[k] = [[grams_left, bought_on, expires_on|None]]; a lot serves a use only if bought_on <= use <= expires_on
    lots = defaultdict(list)
    per_cycle = []
    discarded = defaultdict(float)          # grams thrown away over the whole simulation
    horizon = budget_horizon(plan, demand, cycles)
    for c in range(horizon):
        cyc = {}
        shift = 7 * W * c
        for r in runs:
            bought_on = r["t"][0] + shift
            for k, uses in demand.get(r["id"], {}).items():
                uses = sorted([u + shift, g] for u, g in uses if g > 0)
                if not uses:
                    continue
                sh = ING[k].get("shop") or {}
                shelf = int(sh["shelf_days"]) if sh.get("shelf_days") else None
                # drop only lots that are empty or expired before this run's earliest use: a run may cover days
                # before its purchase date, and older lots still serve those days if fresh then (#9).
                # Expired grams are thrown away — that is the waste the budget counts (#10).
                first_use = uses[0][0]
                discarded[k] += sum(l[0] for l in lots[k] if l[0] > 1e-6 and l[2] is not None and l[2] < first_use)
                lots[k] = [l for l in lots[k] if l[0] > 1e-6 and (l[2] is None or l[2] >= first_use)]
                have = sum(l[0] for l in lots[k])
                # serve from earlier purchases that are still usable on the day of use
                short = []
                for u, g in uses:
                    for l in lots[k]:
                        if g <= 1e-9:
                            break
                        if l[1] <= u and (l[2] is None or u <= l[2]):
                            take = min(l[0], g)
                            l[0] -= take
                            g -= take
                    if g > 1e-9:
                        short.append([u, g])
                need_new = sum(g for _, g in short)
                pack_amt = _pack_amount(ING[k])
                packs = math.ceil(need_new / pack_amt - 1e-9) if pack_amt else None
                bought = packs * pack_amt if pack_amt else need_new
                expires = bought_on + shelf if shelf is not None else None
                if c == 0:
                    early = [u for u, _ in short if u < bought_on]
                    late = [u for u, _ in short if expires is not None and u > expires]
                    if early:
                        warnings.append(f"{ING[k]['name']}: needed on {', '.join(label(u) for u in early)} but only bought on "
                                        f"{label(bought_on)} ({r['label']}) — buy it earlier")
                    if late:
                        warnings.append(f"{ING[k]['name']}: used on {', '.join(label(u) for u in late)}, past its {shelf}-day "
                                        f"shelf life after the {r['label']} on {label(bought_on)} — add a fresh run closer to those days")
                leftover = bought - need_new
                if leftover > 1e-6 and sh.get("carry", True):
                    lots[k].append([leftover, bought_on, expires])
                elif leftover > 1e-6:
                    discarded[k] += leftover            # carry: false — the rest of the pack is thrown away
                cyc[(r["id"], k)] = (packs, have, sum(g for _, g in uses))
        per_cycle.append(cyc)
    need_of = {(rid, k): sum(g for _, g in uses) for rid, dd in demand.items() for k, uses in dd.items()}
    end = 7 * W * horizon                        # lots already past their date when the simulation ends
    for k, ls in lots.items():
        discarded[k] += sum(l[0] for l in ls if l[0] > 1e-6 and l[2] is not None and l[2] < end)
    waste = 0.0
    for k, g in discarded.items():
        price, pack_amt = (ING[k].get("shop") or {}).get("price"), _pack_amount(ING[k])
        if price is not None and pack_amt:
            waste += g / pack_amt * price
    waste /= horizon

    out_runs = []
    till = 0.0
    prorated = 0.0
    for r in runs:
        items = []
        for k in sorted(demand.get(r["id"], {}), key=lambda k: ING[k]["name"]):
            need = need_of[(r["id"], k)]
            if need <= 0:
                continue
            ingr = ING[k]
            sh = ingr.get("shop") or {}
            pack_amt = _pack_amount(ingr)
            packs, have, _ = per_cycle[0][(r["id"], k)]
            seq = [pc[(r["id"], k)][0] for pc in per_cycle[:cycles]]
            price = sh.get("price")
            it = {"key": k, "name": ingr["name"], "need": round(need, 1), "unit": ingr.get("unit", "g"),
                  "packs": packs, "packs_by_cycle": seq,
                  "pack_label": sh.get("pack_label") or (f"{fmt_num(sh.get('pack_size'))} {sh.get('pack_unit', 'g')}" if sh.get("pack_size") else ""),
                  "price_each": price, "cost": round(packs * price, 2) if (packs is not None and price is not None) else None,
                  "store": sh.get("store") or r.get("store", ""), "link": sh.get("link"),
                  "category": ingr.get("category", "Other"), "note": sh.get("note")}
            if r["kind"] == "stock" and pack_amt:
                it["lasts_cycles"] = round(pack_amt / need, 1) if need else None
                if len(set(seq)) > 1:
                    it["alternating"] = f"{min(seq)}–{max(seq)} per cycle (next cycles: {', '.join(str(x) for x in seq[:6])}{', …' if len(seq) > 6 else ''})"
            if price is not None and pack_amt:
                prorated += need / pack_amt * price
            items.append(it)
        cost = round(sum(i["cost"] or 0 for i in items), 2)
        till += cost
        out_runs.append({**{k: v for k, v in r.items() if k not in ("t", "session")},
                         "date": r["date"].isoformat() if r["date"] else None, "items": items, "cost": cost})
    missing_price = sorted({i["name"] for r in out_runs for i in r["items"] if i["price_each"] is None})
    recurring = prorated + waste
    hz_end = run_date(plan, 1, "Sun") + dt.timedelta(days=7 * W * (cycles - 1) + 7 * (W - 1)) if runs and runs[0]["date"] else None
    return {"runs": out_runs, "horizon_cycles": cycles, "horizon_end": hz_end.isoformat() if hz_end else None,
            "first_cycle_till_cost": round(till, 2), "cycle_cost": round(recurring, 2),
            "weekly_cost": round(recurring / W, 2), "consumed_value_per_cycle": round(prorated, 2),
            "waste_per_cycle": round(waste, 2), "budget_cycles_simulated": horizon,
            "warnings": sorted(set(warnings)), "missing_price": missing_price}


BUDGET_CYCLES = 13        # minimum cycles simulated to measure discards (≈ one year of 4-week cycles)
BUDGET_MAX_CYCLES = 260   # cap for very slow movers


def budget_horizon(plan, demand, cycles):
    """Cycles to simulate so every item with a shelf life gets through at least two packs — expiry waste
    of slow movers (a spice jar opened once a year) only shows once a pack has run out its shelf life."""
    ING = plan["ingredients"]
    need = defaultdict(float)
    for dd in demand.values():
        for k, uses in dd.items():
            need[k] += sum(g for _, g in uses)          # uses: [[day_offset, grams], …] (#9)
    longest = 0.0
    for k, g in need.items():
        sh = ING[k].get("shop") or {}
        pack_amt = _pack_amount(ING[k])
        if g > 0 and pack_amt and sh.get("shelf_days"):
            longest = max(longest, pack_amt / g)
    # never shorter than the shopping horizon itself (#22); the cap only limits the extra length for slow movers
    return int(max(cycles, min(BUDGET_MAX_CYCLES, max(BUDGET_CYCLES, math.ceil(2 * longest) + 1))))


def _pack_amount(ingr):
    sh = ingr.get("shop") or {}
    pack = float(sh.get("pack_size") or 0)
    if sh.get("pack_unit") == "pc":
        return pack * float(ingr.get("piece_g") or 0)
    return pack


# ----------------------------------------------------------------------------- full compute

def compute(plan):
    W = cycle_weeks(plan)
    res = {"meta": plan.get("meta", {}), "targets": plan.get("targets", {}), "recipes": {}, "days": {}, "weeks": {}}
    for rk, r in plan["recipes"].items():
        if r["kind"] == "batch":
            res["recipes"][rk] = {"1 portion": recipe_portion_acc(plan, rk).export(),
                                  "Whole batch": recipe_acc(plan, rk).export()}
        else:
            res["recipes"][rk] = {"1 serving": recipe_acc(plan, rk).export()}
    for day in WEEKDAYS:
        d = plan["days"][day]
        a, meals = day_acc(plan, d)
        res["days"][day] = {"type": d.get("type", "training"), "total": a.export(),
                            "meals": [{"name": m["name"], **ma.export()} for m, ma in meals]}
    # every distinct day actually eaten (template + week overrides), and the per-week calendar
    res["cycle_days"] = []
    for g in day_groups(plan):
        a, meals = day_acc(plan, g["def"])
        res["cycle_days"].append({"day": g["day"], "weeks": g["weeks"], "override": g["override"], "label": g["label"],
                                  "type": g["def"].get("type", "training"), "total": a.export(),
                                  "meals": [{"name": m["name"], **ma.export()} for m, ma in meals]})
    for w in range(1, W + 1):
        res["weeks"][w] = {}
        for cd in res["cycle_days"]:
            if w in cd["weeks"]:
                res["weeks"][w][cd["day"]] = cd["total"]["n"]
    res["inventory"] = inventory(plan)
    res["shopping"] = shopping(plan)
    res["checks"] = checks(plan, res)
    return res


def used_ingredients(plan):
    """Ingredient keys that are actually eaten or cooked in the cycle (template, overrides, sessions)."""
    used = set()
    W = cycle_weeks(plan)
    for w in range(1, W + 1):
        for day in WEEKDAYS:
            for m in day_def(plan, w, day).get("meals", []):
                for p in m.get("parts", []):
                    for k, _, _, _ in part_lines(plan, p):
                        used.add(k)
    for s in sessions(plan):
        for rk in s["cook"]:
            for it in plan["recipes"][rk]["items"]:
                used.add(_item(it)[0])
    return used


def scanned_ingredients(plan):
    """Everything the allergy check must cover: every ingredient eaten or cooked in the cycle plus every
    ingredient of every recipe in plan.recipes — render_pages publishes all of them (recipe pages and the
    shopping list's quick reference), including recipes no longer on the schedule."""
    keys = used_ingredients(plan)
    for r in plan.get("recipes", {}).values():
        for it in r.get("items", []):
            keys.add(_item(it)[0])
    return keys


def allergy_alerts(plan):
    """Allergy lines every generated output shows prominently (pages, shopping lists, workbook), in the plan's
    language. [{"level": "warn"|"info", "text": …}] — warn while the status is unknown or the check has findings."""
    a, L = allergy_check(plan), labels(plan)

    def names(allergens):
        return ", ".join(L.get("allergen_" + x, x) for x in allergens)

    if a["status"] == "unknown":
        return [{"level": "warn", "text": L["allergy_unknown"]}]
    warn = [say(L["allergy_conflict"], name=c["ingredient"], list=names(c["allergens"])) for c in a["conflicts"]]
    warn += [say(L["allergy_traces"], name=c["ingredient"], list=names(c["allergens"])) for c in a["traces"]]
    if a["unchecked"]:
        warn.append(say(L["allergy_unchecked"], list=", ".join(a["unchecked"])))
    out = [{"level": "warn", "text": x} for x in warn]
    if a["status"] == "known":
        out.append({"level": "info", "text": say(L["allergy_free"], list=names(a["items"]))})
    return out


def allergy_check(plan):
    """Allergy findings. Every flag here is blocking: resolve before the plan is approved or cooked."""
    al = plan.get("meta", {}).get("allergies") or {"status": "unknown"}
    out = {"status": al.get("status", "unknown"), "items": [a.lower() for a in al.get("items", [])],
           "conflicts": [], "traces": [], "unchecked": [], "flags": []}
    if out["status"] == "unknown":
        out["flags"].append("ALLERGY STATUS UNKNOWN — confirm allergies and intolerances with the athlete "
                            "before anything is cooked or bought")
        return out
    if out["status"] == "none":
        return out
    want = set(out["items"])
    traces_matter = al.get("traces_matter", True)
    for k in sorted(scanned_ingredients(plan)):
        ing = plan["ingredients"][k]
        if "allergens" not in ing:
            out["unchecked"].append(ing["name"])
            continue
        hit = want & {a.lower() for a in ing.get("allergens", [])}
        if hit:
            out["conflicts"].append({"ingredient": ing["name"], "allergens": sorted(hit)})
        trace = want & {a.lower() for a in ing.get("may_contain", [])}
        if trace and traces_matter:
            out["traces"].append({"ingredient": ing["name"], "allergens": sorted(trace)})
    for c in out["conflicts"]:
        out["flags"].append(f"ALLERGEN CONFLICT: {c['ingredient']} contains {', '.join(c['allergens'])}")
    for c in out["traces"]:
        out["flags"].append(f"ALLERGEN TRACES: {c['ingredient']} may contain {', '.join(c['allergens'])}")
    if out["unchecked"]:
        out["flags"].append("ALLERGENS NOT CHECKED for: " + ", ".join(out["unchecked"]) +
                            " — add `allergens` from the product label")
    return out
# Share of a day's food mass without a value above which the MINIMUM side is worded as a lower bound
# ("met (known part alone)"). Never used to confirm an upper limit: a total UL is only "within UL" when no
# food at all lacks a value (limit_status, missing_g), since a pinch of a concentrated source can exceed it.
INCOMPLETE = 0.01


def micro_status(avg, peak, lim, missing_share):
    """Status of one nutrient. Missing values were summed as 0, so with incomplete data the known total
    is a LOWER BOUND: it can show a minimum is met, or that an upper limit is exceeded, but never that
    intake stays below an upper limit."""
    floor, aim, ul = lim.get("floor"), lim.get("aim"), lim.get("ul")
    complete = missing_share <= INCOMPLETE
    if floor and avg < floor:
        min_status = "below floor" if complete else "unverified — known part below floor"
    elif aim and avg < aim:
        min_status = "below aim" if complete else "unverified — known part below aim"
    elif floor or aim:
        min_status = "met" if complete else "met (known part alone)"
    else:
        min_status = "n/a"
    if not ul:
        ul_status = "n/a"
    elif peak > ul:
        ul_status = "ABOVE UL"
    else:
        ul_status = "within UL" if complete else "UL unverified"
    if ul_status == "ABOVE UL":
        status = "ABOVE UL" + ("" if complete else " (known part alone)")
    elif complete:
        status = {"below floor": "below floor", "below aim": "below aim"}.get(min_status, "ok")
    else:
        parts = [min_status] + ([ul_status] if ul_status == "UL unverified" else [])
        status = "data incomplete: " + "; ".join(parts)
    flag = status != "ok" and not (not complete and min_status == "met (known part alone)" and ul_status == "n/a")
    return {"complete": complete, "lower_bound": not complete, "min_status": min_status, "ul_status": ul_status,
            "status": status, "flag": flag}
def limit_status(res, key, lim, avg, peak, missing_share, missing_g=None):
    """Status of one nutrient: the minimum side from micro_status() (#4: incomplete data makes the total a
    lower bound) and every upper limit from limit_check() (#6: total or a specific form). A total limit
    that is not exceeded can only be confirmed when NO food lacks a value (missing_g, unrounded grams per
    day — not the display share, which tolerates INCOMPLETE and drops ≤ 0.1 %); a form limit needs a known
    amount of that form in every food."""
    out = micro_status(avg, peak, {**lim, "ul": None}, missing_share)
    complete = out["complete"]
    if missing_g is None:
        missing_g = max((cd["total"].get("missing_g", {}).get(key, 0) for cd in res["cycle_days"]), default=0)
    checks_ = [limit_check(res, key, lim, L) for L in limits_of(lim)]
    for x in checks_:
        if x["basis"] == "total" and x["status"] == "ok" and missing_g > 0:
            x["status"] = "unverified"
            g = fmt_num(round(missing_g, 3)) if missing_g >= 0.001 else "< 0.001"
            x["reason"] = f"UL {x['ul']:g} unverified — {g} g of food per day has no {key} value"
    above = [x for x in checks_ if x["status"] == "above"]
    unverified = [x for x in checks_ if x["status"] == "unverified"]
    unresolved = [x for x in checks_ if x["status"] == "unresolved"]
    if not checks_:
        ul_status = "n/a"
    elif above:
        ul_status = "ABOVE UL"
    elif unverified:
        ul_status = "UL unverified"
    elif unresolved:
        ul_status = "UL unresolved"
    else:
        ul_status = "within UL"
    if above:
        # "(known part alone)": a total limit exceeded although some food has no value — form limits are
        # judged on the form's own data (limit_check), not on the total's completeness
        st = "ABOVE UL" + "".join(f" ({x['label']})" for x in above if x["basis"] != "total") + \
             ("" if missing_g == 0 or not any(x["basis"] == "total" for x in above) else " (known part alone)")
    else:
        if complete:
            st = {"below floor": "below floor", "below aim": "below aim"}.get(out["min_status"], "ok")
        else:
            st = "data incomplete: " + out["min_status"]
        if unverified:
            st = "UL unverified" if st == "ok" else st + "; UL unverified"
    if unresolved and not above:
        st = (st + "; " if st != "ok" else "") + "UL unresolved: " + "; ".join(x["reason"] for x in unresolved)
    flag = st != "ok" and not (not complete and out["min_status"] == "met (known part alone)"
                               and ul_status in ("n/a", "within UL"))
    out.update({"ul_status": ul_status, "status": st, "flag": flag, "limits": checks_})
    return out


def limits_of(lim):
    """Upper limits of one nutrient: `limits` [{basis, ul}] plus the legacy total `ul`."""
    out = [dict(x) for x in lim.get("limits", [])]
    for x in out:
        x["basis"] = LEGACY_FORMS.get(x.get("basis", "total"), x.get("basis", "total"))
    if lim.get("ul") and not any(x.get("basis", "total") == "total" for x in out):
        out.append({"basis": "total", "ul": lim["ul"]})
    return out


def limit_check(res, key, lim, L):
    """Compare the right quantity with one limit. basis "total" = whole nutrient (food + supplements);
    a form key = only that form (food form + supplement form). Unknown form → "unresolved", never ok."""
    basis, ul = L.get("basis", "total"), float(L["ul"])
    supp = float(lim.get("supplement") or 0)
    totals = [cd["total"] for cd in res["cycle_days"]]     # every day of the cycle, overrides included (#3)
    if basis == "total":
        peak = max(t["n"].get(key, 0) for t in totals) + supp
        return {"basis": basis, "label": "total", "ul": ul, "peak": round(peak, 2),
                "status": "above" if peak > ul else "ok", "reason": ""}
    label = FORMS.get(basis, (None, basis))[1]
    food = max(t["forms"].get(basis, 0) for t in totals)
    miss = max(t.get("form_missing_g", {}).get(basis, 0) for t in totals)
    forms = lim.get("supplement_forms") or {}
    if basis in forms:
        s_form = float(forms[basis])
    elif supp == 0:
        s_form = 0.0
    elif basis in SUPPLEMENT_IS_FORM:
        s_form = supp
    else:
        s_form = None
    known = food + (s_form or 0)
    out = {"basis": basis, "label": label, "ul": ul, "peak": round(known, 2)}
    if known > ul:
        return {**out, "status": "above", "reason": ""}
    if s_form is None:
        return {**out, "status": "unresolved",
                "reason": f"{label} limit {ul:g} — supplement form unknown (set supplement_forms.{basis})"}
    if miss > 0:   # strict: any food with an unknown amount of this form could carry it over the limit
        return {**out, "status": "unresolved",
                "reason": f"{label} limit {ul:g} — {fmt_num(round(miss, 3)) if miss >= 0.001 else '< 0.001'} g of food "
                          f"per day has no {basis} value"}
    return {**out, "status": "ok", "reason": ""}


def general_profile(plan):
    """True when the targets are for someone who does no sport (targets.py writes targets.sport_focus)."""
    return plan.get("targets", {}).get("sport_focus") == "general"


def foods_without(plan):
    """nutrient or form key → names of the foods in the plan that have no value for it, the most used first."""
    grams = defaultdict(float)
    for g in day_groups(plan):
        for m in g["def"].get("meals", []):
            for p in m.get("parts", []):
                for k, amt, _, _ in part_lines(plan, p):
                    grams[k] += amt * len(g["weeks"])
    out = defaultdict(list)
    for k in sorted((k for k in grams if grams[k] > 0), key=grams.get, reverse=True):
        for key in ing_nutrients(plan["ingredients"][k], 1)[1]:
            out[key].append(plan["ingredients"][k]["name"])
    return out


def checks(plan, res):
    T = plan.get("targets", {})
    general = general_profile(plan)
    alg = allergy_check(plan)
    out = {"days": [], "micros": [], "flags": list(alg["flags"]), "allergies": alg}
    for cd in res["cycle_days"]:
        day = cd["label"]
        n = cd["total"]["n"]
        t = T.get(cd["type"], {})
        row = {"day": day, "weeks": cd["weeks"], "override": cd["override"], "type": cd["type"]}
        for k in ("kcal", "protein_g", "carb_g", "fat_g", "fiber_g", "salt_g"):
            row[k] = round(n[k], 1)
            if k in t:
                row[k + "_target"] = t[k]
                row[k + "_delta"] = round(n[k] - t[k], 1)
        out["days"].append(row)
        if "kcal" in t and abs(n["kcal"] - t["kcal"]) > 0.05 * t["kcal"]:
            out["flags"].append(f"{day}: kcal {n['kcal']:.0f} vs target {t['kcal']} (>5 % off)")
        if "protein_g" in t and n["protein_g"] < t["protein_g"] - 10:
            out["flags"].append(f"{day}: protein {n['protein_g']:.0f} g is >10 g under target {t['protein_g']} g")
        if T.get("fiber_min") and n["fiber_g"] < T["fiber_min"]:
            gap = cd["total"]["mshare"].get("fiber_g", 0)       # this cycle day, overrides included
            if gap > INCOMPLETE:
                out["flags"].append(f"{day}: fibre ≥ {n['fiber_g']:.0f} g known, under {T['fiber_min']} g — "
                                    f"{gap:.0%} of the food has no fibre value, so the true total may be higher")
            else:
                out["flags"].append(f"{day}: fibre {n['fiber_g']:.0f} g under {T['fiber_min']} g")
        if T.get("salt_max") and general and round(n["salt_g"], 1) > T["salt_max"]:
            out["flags"].append(f"{day}: salt {n['salt_g']:.1f} g is above {T['salt_max']:g} g")
        elif T.get("salt_max") and n["salt_g"] > T["salt_max"] * 1.5:
            out["flags"].append(f"{day}: salt {n['salt_g']:.1f} g (pre-workout/intra salt may justify it — check)")
        sc = cd["total"]["score"]
        if sc and sc["scores"][sc["limiting"]] < 100:
            out["flags"].append(f"{day}: day-level amino-acid score {sc['scores'][sc['limiting']]} (limiting {sc['limiting']})")
    # energy availability per day: (intake − planned exercise) / fat-free mass
    meta = plan.get("meta", {})
    ffm, ex = meta.get("ffm_kg"), meta.get("exercise_kcal") or {}
    out["energy_availability"] = []
    if general:
        out["ea_note"] = ("not used: it compares food with training, and these targets are for someone who does no sport "
                          "(targets.py checks the intake against the resting need instead)")
    # every day definition of the cycle, week overrides included (#3); labels like "Sat (wk 2, 4)"
    for g, cd in () if general else zip(day_groups(plan), res["cycle_days"]):
        d = g["def"]
        exercise = d.get("exercise_kcal", ex.get(d.get("type", "training")))
        r = energy.assess(cd["total"]["n"]["kcal"], exercise, ffm)
        r["day"] = cd["label"]
        out["energy_availability"].append(r)
        if r["band"] == "low":
            out["flags"].append(f"{r['day']}: energy availability {energy.describe(r)}")
    # what was actually checked decides the note — not whether the meta-level defaults exist
    missing = [r for r in out["energy_availability"] if r["value"] is None]
    if missing:
        days = ", ".join(r["day"] for r in missing)
        reasons = "; ".join(sorted({r["reason"] for r in missing}))
        msg = (f"energy availability not checked for {days} ({reasons}) — set meta.ffm_kg and meta.exercise_kcal "
               "for every day type (from targets.py), or exercise_kcal on the day, so intake can be checked "
               "against training load")
        out["ea_note"] = msg
        if meta.get("goal") == "cut":
            out["flags"].append(msg)
    mt, without = T.get("micros", {}), foods_without(plan)
    # every actual day of the cycle (W x 7), so week overrides count in averages and maxima
    actual = [cd for cd in res["cycle_days"] for _ in cd["weeks"]]
    for k, lim in mt.items():
        vals = [cd["total"]["n"].get(k, 0) for cd in actual]
        miss = max(cd["total"]["mshare"].get(k, 0) for cd in actual)
        avg = sum(vals) / len(vals)
        worst = max(actual, key=lambda cd: cd["total"]["n"].get(k, 0))["label"]
        row = {"key": k, "avg": round(avg, 2), "min": round(min(vals), 2), "max": round(max(vals), 2),
               "floor": lim.get("floor"), "aim": lim.get("aim"),
               "ul": "; ".join(f"{x['ul']:g}" + ("" if x.get("basis", "total") == "total" else f" ({FORMS.get(x['basis'], (0, x['basis']))[1]})")
                               for x in limits_of(lim)) or None,
               "supplement": lim.get("supplement", 0), "missing_share": miss, "max_day": worst}
        tot_avg = avg + (lim.get("supplement") or 0)
        tot_max = max(vals) + (lim.get("supplement") or 0)
        row["avg_incl_supp"] = round(tot_avg, 2)
        row.update(limit_status(res, k, lim, tot_avg, tot_max, miss))
        out["micros"].append(row)
        if row["flag"]:
            # name the quantity that broke each limit: the total on its highest day, or the form's own peak
            extra = "".join(f"; highest day {worst} {tot_max:.1f}" if x["basis"] == "total"
                            else f"; {x['label']} peak {x['peak']:g} vs UL {x['ul']:g}"
                            for x in row["limits"] if x["status"] == "above")
            extra += "".join(f"; {x['reason']}" for x in row["limits"] if x["status"] == "unverified" and row["complete"])
            gaps = without.get(k, [])
            if gaps and (not row["complete"] or any(x["status"] == "unverified" for x in row["limits"])):
                extra += "; no value in: " + ", ".join(gaps[:5]) + (f" and {len(gaps) - 5} more" if len(gaps) > 5 else "")
            out["flags"].append(f"micro {k}: {row['status']} — cycle avg {'≥ ' if not row['complete'] else ''}{tot_avg:.1f} "
                                f"(floor {lim.get('floor')}, aim {lim.get('aim')}, UL {row['ul']}"
                                + (f"; {miss:.0%} of the food has no value" if not row["complete"] else "") + f"){extra}")
    inv = res["inventory"]
    for s in inv["steady_shortfalls"]:
        out["flags"].append(f"batch shortfall: {s['recipe']} short {s['short']} portions in week {s['week']} {s['day']}")
    fz = plan.get("meta", {}).get("freezer_portions")
    if not inv["steady"]:
        grow = ", ".join(f"{plan['recipes'][rk]['title']} +{fmt_num(round(v, 2))}" for rk, v in inv["growing"].items())
        if inv["policy"] == "discard":
            out["flags"].append(f"batch surplus still grows after {inv['cycles_simulated']} cycles under the discard "
                                f"policy ({grow} portions per cycle) — `keep` is above anything the freezer reaches; "
                                "lower it or rebalance cooking vs eating")
        elif inv["policy"] == "horizon":
            out["flags"].append(f"batch surplus grows every cycle ({grow} portions); freezer verified for "
                                f"{inv['cycles_simulated']} cycles only — rebalance or plan to use the spares before then")
        else:
            out["flags"].append(f"batch surplus grows every cycle ({grow} portions, freezer +{fmt_num(inv['drift_per_cycle'])} "
                                "containers per cycle) — no steady state: rebalance cooking vs eating, or set "
                                "cycle.surplus_policy (discard/give away spares, or a verified horizon)")
    if fz is not None and inv["peak_total_portions"] > fz:   # 0 = no freezer: any frozen stock is a problem
        out["flags"].append(f"freezer: peak {inv['peak_total_portions']} containers stored vs capacity {fz}")
    for w in res["shopping"]["warnings"]:
        out["flags"].append("shopping: " + w)
    return out


# ----------------------------------------------------------------------------- report

def report(plan, res):
    L = []
    m = plan.get("meta", {})
    L.append(f"# Plan check — {m.get('name', 'meal plan')}\n")
    alg = res["checks"]["allergies"]
    label = {"none": "none (confirmed by the athlete)", "unknown": "UNKNOWN — confirm before cooking or shopping",
             "known": "known: " + ", ".join(alg["items"])}[alg["status"]]
    L.append(f"**Allergies:** {label}")
    if alg["status"] == "known":
        L.append(f"Conflicts: {len(alg['conflicts'])} · trace warnings: {len(alg['traces'])} · "
                 f"ingredients without allergen data: {len(alg['unchecked'])}")
    L.append("")
    L.append("## Days vs targets\n")
    L.append("| Day | Type | kcal | Δ | Protein g | Δ | Carbs g | Fat g | Fibre g | Salt g |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in res["checks"]["days"]:
        L.append(f"| {r['day']} | {r['type']} | {r['kcal']:.0f} | {r.get('kcal_delta', 0):+.0f} | {r['protein_g']:.0f} | "
                 f"{r.get('protein_g_delta', 0):+.0f} | {r['carb_g']:.0f} | {r['fat_g']:.0f} | {r['fiber_g']:.0f} | {r['salt_g']:.1f} |")
    if res["checks"]["micros"]:
        L.append("\n## Micronutrients (cycle average over every day incl. week overrides, food + listed supplements)\n")
        ref = plan.get("targets", {}).get("reference")
        if ref:
            L.append(f"Floors: {ref.get('name')}, {ref.get('population')} (checked {ref.get('checked')}).\n")
        else:
            L.append("Floors: reference version not recorded in plan.json (copy targets.reference from targets.py).\n")
        L.append("| Nutrient | Avg/day | incl. supp | Floor | Aim | UL | Food without data | Status |")
        L.append("|---|---|---|---|---|---|---|---|")
        for r in res["checks"]["micros"]:
            lab = MICRO_LABELS.get(r["key"], (r["key"], ""))
            ge = "≥ " if r["lower_bound"] else ""
            L.append(f"| {lab[0]} ({lab[1]}) | {ge}{r['avg']:.1f} | {ge}{r['avg_incl_supp']:.1f} | {r['floor'] or '–'} | {r['aim'] or '–'} | "
                     f"{r['ul'] or '–'} | {r['missing_share']:.0%} | {r['status']} |")
        L.append("\n“≥” = some food has no value for this nutrient, so the true intake is at least this much. "
                 "An upper limit can only be confirmed once those values are filled in.")
    L.append("\n## Energy availability (intake − planned exercise, per kg fat-free mass)\n")
    if res["checks"].get("ea_note"):
        L.append(res["checks"]["ea_note"] + "\n")
    for r in res["checks"]["energy_availability"]:
        if r["value"] is not None:
            L.append(f"- {r['day']}: {energy.describe(r)}")
    inv = res["inventory"]
    if inv["per_recipe"]:
        if inv["steady"]:
            L.append("\n## Batch portions per cycle (steady state)\n")
        else:
            L.append(f"\n## Batch portions per cycle — NOT steady: the freezer grows every cycle "
                     f"(peaks by cycle: {', '.join(fmt_num(x) for x in inv['peak_by_cycle'])})\n")
        L.append("| Batch | Eaten | Cooked | Spare | Peak stored |")
        L.append("|---|---|---|---|---|")
        for rk, v in inv["per_recipe"].items():
            L.append(f"| {v['title']} | {fmt_num(round(v['eaten'], 2))} | {fmt_num(round(v['cooked'], 2))} | {fmt_num(round(v['spare'], 2))} | {fmt_num(v['peak_stored'])} |")
        L.append(f"\nPeak freezer containers at once: {fmt_num(inv['peak_total_portions'])}"
                 + ("" if inv["steady"] else f" in cycle {inv['cycles_simulated']} — and rising"))
        if inv["discarded_per_cycle"]:
            L.append("Surplus policy discards per cycle: " + ", ".join(f"{plan['recipes'][rk]['title']} {fmt_num(v)}"
                                                                         for rk, v in inv["discarded_per_cycle"].items()))
        if inv["startup_shortfalls"]:
            L.append(f"\nFirst cycle from an empty freezer runs short {len(inv['startup_shortfalls'])}× — plan an extra start-up cook (see shortfalls in computed.json).")
    sh = res["shopping"]
    L.append(f"\n## Cost\n\nRecurring cost ≈ {sh['cycle_cost']:.2f} per cycle · ≈ {sh['weekly_cost']:.2f} per week "
             f"= food eaten ≈ {sh['consumed_value_per_cycle']:.2f} + thrown away ≈ {sh['waste_per_cycle']:.2f} per cycle "
             f"(discards measured over {sh['budget_cycles_simulated']} simulated cycles). "
             f"First cycle at the till ≈ {sh['first_cycle_till_cost']:.2f} (includes stocking slow movers).")
    if sh["missing_price"]:
        n = len({i["key"] for r in sh["runs"] for i in r["items"]})
        L.append(f"\nThe real cost is higher: {len(sh['missing_price'])} of {n} items have no price yet "
                 f"({'; '.join(sh['missing_price'])})")
    L.append("\n## Flags\n")
    L += [f"- {f}" for f in res["checks"]["flags"]] or ["- none"]
    return "\n".join(L)


def _json_default(o):
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    raise TypeError(type(o))


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("check", "compute"):
        print(__doc__)
        sys.exit(2)
    try:
        plan = load(sys.argv[2])
    except PlanError as e:
        print("PLAN ERRORS:\n" + str(e))
        sys.exit(1)
    res = compute(plan)
    if sys.argv[1] == "check":
        print(report(plan, res))
    else:
        out = sys.argv[3] if len(sys.argv) > 3 else "computed.json"
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1, default=_json_default)
        print(f"wrote {out}")
