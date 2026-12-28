#!/usr/bin/env python3
"""Render the pages from plan.json: one plan app with everything in it, and single pages as handouts.

  python render_pages.py plan.json out_dir [--only dal,chili] [--no-shopping] [--no-cookdays]

  meal-plan.html                       today, week, shopping, cook days and recipes in one file: the page to keep
                                       on the phone (always written)
  <recipe>.html, cook-<session>.html,  the same views one by one, to print or to share
  shopping-list.html
  shopping-list.md                     the shopping list for a project doc

Every page is one self-contained HTML file made from assets/page.html. It needs no server and no connection, so it
can be opened from a phone's files or published with whatever page hosting the host offers.
"""
import sys, os, re, json, argparse, datetime as dt, html as _html
from urllib.parse import quote
sys.path.insert(0, os.path.dirname(__file__))
import mealplan as M

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "page.html")
ACCENTS = [("#966300", "#EDBB45"), ("#2F6FB0", "#7FB2EC"), ("#B23A6A", "#F08AB4"), ("#2E7D45", "#6BC383"),
           ("#7A4FB5", "#B99AF0"), ("#B5531F", "#F39A6A"), ("#1F7A7A", "#6CC9C9")]
PAGE_ACCENT = ACCENTS[3]
PAGE_MACROS = ["kcal", "protein_g", "carb_g", "fat_g", "fiber_g"]
PAGE_MICROS = ["fiber_g", "sodium_mg", "potassium_mg", "calcium_mg", "magnesium_mg", "phosphorus_mg", "iron_mg",
               "zinc_mg", "selenium_ug", "iodine_ug", "vitA_rae_ug", "vitC_mg", "vitD_ug", "vitE_mg", "vitK_ug",
               "thiamin_mg", "riboflavin_mg", "niacin_mg", "b6_mg", "folate_ug", "b12_ug"]
SOURCES = [["USDA FoodData Central", "https://fdc.nal.usda.gov/"], ["Open Food Facts", "https://world.openfoodfacts.org/"],
           ["FAO 2013 scoring pattern", "https://openknowledge.fao.org/handle/20.500.14283/i3124e"]]
LOCALES = {"en": "en-GB", "de": "de-DE"}
RIGHT_TO_LEFT = {"ar", "fa", "he", "ur"}


# ----------------------------------------------------------------------------- page data

def _compact(d):
    """Without empty entries: the page treats a missing key like an empty one."""
    return {k: v for k, v in d.items() if v is not None and v is not False and v != ""}


def _round(v):
    return float(f"{v:.4g}")


def _number(plan, x):
    return M.fmt_num(x).replace(".", M.labels(plan)["decimal"])


def _steps(x):
    return [list(s) if isinstance(s, (list, tuple)) else [s, None] for s in x.get("steps", [])]


def amount_str(plan, key, amt, display):
    if display:
        return display
    unit = plan["ingredients"][key].get("unit", "g")
    if amt >= 1000 and unit in ("g", "ml"):
        return f"{_number(plan, amt / 1000)} {'kg' if unit == 'g' else 'L'}"
    return f"{_number(plan, round(amt, 1))} {unit}"


def refs(plan):
    T = plan.get("targets", {})
    out = {k: v.get("aim") or v.get("floor") for k, v in T.get("micros", {}).items() if (v.get("aim") or v.get("floor"))}
    if T.get("fiber_min"):
        out["fiber_g"] = T["fiber_min"]
    return out


def recipe_data(plan, comp, rk):
    """One recipe. Nutrients, amino acids and scores are for one portion (batch) or serving; the page scales them."""
    r, L = plan["recipes"][rk], M.labels(plan)
    batch = r["kind"] == "batch"
    amounts = list(comp["recipes"][rk].values())               # "1 portion" or "1 serving", and "whole batch"
    one = amounts[0]
    items = []
    for it in r["items"]:
        k, amt, note, disp = M._item(it)
        if k == "water" and not disp and amt == 0:
            continue
        ing = plan["ingredients"][k]
        items.append(_compact({"k": k, "n": ing["name"], "a": amt, "u": ing.get("unit", "g"), "t": disp, "d": note,
                               "c": ing.get("category") or L["other"], "w": M._buy(ing) == "none"}))
    kind = r.get("label") or (L["batch_recipe"] + (f" · {r['tag']}" if r.get("tag") else "") if batch else L["recipe"])
    accent = r.get("accent") or ACCENTS[list(plan["recipes"]).index(rk) % len(ACCENTS)]
    return _compact({
        "title": r["title"], "kind": kind, "when": r.get("when"), "desc": r.get("desc"), "accent": list(accent),
        "batch": batch, "portions": float(r["portions"]) if batch else None, "units": r.get("storage_units") if batch else None,
        "serves": r.get("serves"), "night": bool(r.get("night_before")),
        "items": items, "prep": r.get("prep", []), "steps": _steps(r), "notes": r.get("notes", []),
        "n": {k: _round(one["n"][k]) for k in [*PAGE_MACROS, "sugar_g", "satfat_g", *PAGE_MICROS, "nitrate_mg"]},
        "gap": {k: 1 for k in PAGE_MICROS if one["mshare"].get(k, 0) > M.INCOMPLETE},
        # the score is a ratio, so a pot of rice has the same one as a part of it that is too small to be scored alone
        "aa": one["aa"], "score": next((a["score"] for a in amounts if a["score"]), None),
        "noProtein": r.get("no_protein_note"), "smallNote": r.get("small_protein_note")})


def _slug(text):
    return re.sub(r"[^a-z0-9_-]+", "-", str(text).lower()).strip("-_") or "session"


def session_groups(plan):
    """Cook sessions as they appear in the plan, identified by `id` (or position), never by label.
    Definitions that are identical apart from their weeks are grouped into one page; different
    definitions always get their own page, even when they share a label."""
    groups = []
    every = list(range(1, M.cycle_weeks(plan) + 1))
    for i, s in enumerate(plan.get("cycle", {}).get("sessions", [])):
        sig = json.dumps({k: s.get(k) for k in ("label", "day", "prior", "cook", "steps", "prep", "notes")}, sort_keys=True)
        weeks = set(s.get("weeks") or every)          # missing/empty weeks = every week of the cycle
        g = next((g for g in groups if g["sig"] == sig), None)
        if g:
            g["_weeks"] |= weeks
            g["ids"].append(s.get("id") or f"s{i + 1}")
            continue
        groups.append({"sig": sig, "session": s, "ids": [s.get("id") or f"s{i + 1}"],
                       "_weeks": weeks, "label": s.get("label") or M.labels(plan)["cook_day"]})
    for g in groups:   # back to the display form: [] means every week
        w = sorted(g.pop("_weeks"))
        g["weeks"] = [] if w == every else w
    # file names: from the label; when labels (or their slugs) repeat, add the weeks, then a counter
    base = {}
    for g in groups:
        base.setdefault(_slug(g["label"]), []).append(g)
    used = set()
    for b, gs in base.items():
        for g in gs:
            name = "cook-" + b if len(gs) == 1 else f"cook-{b}-wk{'-'.join(map(str, g['weeks'])) or 'all'}"
            n = 2
            while name in used:
                name, n = f"{name}-{n}", n + 1
            used.add(name)
            g["page_id"] = name
            g["shared_label"] = len([x for x in groups if x["label"] == g["label"]]) > 1
    return groups


def cookday_pages(plan):
    """One entry per distinct cook day: its dishes ("n" = batches), its own steps if the plan has them, and the days
    of the first cycle it falls on ("offsets", counted from the plan's first Monday; negative = the week before)."""
    L, pages = M.labels(plan), []
    for g in session_groups(plan):
        s, wk = g["session"], g["weeks"]
        day = s.get("day", "Sun")
        weeks = M.say(L["weeks_list_one" if len(wk) == 1 else "weeks_list"], list=", ".join(map(str, wk))) if wk else L["every_week"]
        shared = g["shared_label"]
        pages.append({"id": g["page_id"], "session_ids": g["ids"],
                      "title": M.say(L["cook_day_title_weeks" if shared else "cook_day_title"], label=g["label"], weeks=weeks),
                      "label": f"{g['label']} ({weeks})" if shared else g["label"],
                      "when": f"{L['day_' + day]} · {weeks}",
                      "dishes": [{"r": rk, "n": n} for rk, n in s["cook"].items()],
                      "prep": s.get("prep", []), "steps": _steps(s), "notes": s.get("notes", []),
                      "offsets": [M._ordkey(w, day, bool(s.get("prior")), 1)[0] for w in wk or range(1, M.cycle_weeks(plan) + 1)]})
    return pages


def plan_data(plan, comp):
    """The day and week views: every distinct day of the cycle with its meals, targets and supplements."""
    T, meta, L = plan.get("targets", {}), plan.get("meta", {}), M.labels(plan)

    def macros(n):
        return {k: round(n[k], 1) for k in PAGE_MACROS}

    def part(p):
        if "recipe" in p:
            return _compact({"r": p["recipe"], "q": float(p.get("portions", 1)), "label": p.get("label")})
        ing = plan["ingredients"][p["ingredient"]]
        return _compact({"name": ing["name"], "a": float(p["amount"]), "u": ing.get("unit", "g"), "label": p.get("label"),
                         "piece": ing.get("piece_g")})

    days = []
    for g, cd in zip(M.day_groups(plan), comp["cycle_days"]):       # compute() lists the same days in the same order
        suffix = re.search(r"\(.+\)", g["def"].get("label", ""))    # "Wednesday (legs)"
        days.append({"day": g["day"], "weeks": g["weeks"], "type": cd["type"], "suffix": f" {suffix[0]}" if suffix else "",
                     "n": macros(cd["total"]["n"]),
                     "meals": [_compact({"name": m["name"], "time": m.get("time"), "n": macros(mc["n"]),
                                         "parts": [part(p) for p in m.get("parts", [])]})
                               for m, mc in zip(M.day_meals(g["def"]), cd["meals"])]})
    return {"days": days, "types": len({d["type"] for d in days}), "free": T.get("free_kcal") or 0,
            "targets": {k: {m: T[k].get(m) for m in PAGE_MACROS[:4]} for k in ("training", "rest") if k in T},
            "supplements": [_compact({"name": L.get(k, k), "amount": v["supplement"], "unit": M.MICRO_LABELS[k][1],
                                      "note": v.get("supplement_note")})
                            for k, v in T.get("micros", {}).items() if v.get("supplement")],
            "notes": meta.get("workbook_notes", [])}


def recipe_line(plan, rk):
    r, L = plan["recipes"][rk], M.labels(plan)
    parts = []
    for it in r["items"]:
        k, amt, _, disp = M._item(it)
        parts.append(f"{amount_str(plan, k, amt, disp)} {plan['ingredients'][k]['name']}")
    head = f"({M.say(L['portions'], n=_number(plan, r['portions']))}) " if r["kind"] == "batch" else ""
    return head + " · ".join(parts)


def shopping_data(plan, comp):
    """The dated runs. What is the same in every run and cycle stands once per item; a run only lists
    [item, amount needed, packs per cycle]."""
    sh, meta, L = comp["shopping"], plan.get("meta", {}), M.labels(plan)
    items, runs = {}, []
    for r in sh["runs"]:
        for it in r["items"]:
            own = plan["ingredients"][it["key"]]
            items.setdefault(it["key"], _compact({
                "name": it["name"], "unit": it["unit"], "label": it["pack_label"], "price": it["price_each"],
                "store": (own.get("shop") or {}).get("store"), "link": it["link"], "note": it["note"], "piece": own.get("piece_g"),
                "cat": own.get("category") or L["other"], "lasts": it.get("lasts_cycles")}))
        runs.append({"id": r["id"], "kind": r["kind"], "date": r["date"], "label": r["label"], "store": r["store"],
                     "items": [[it["key"], it["need"], it["packs_by_cycle"] if it["packs"] is not None else None] for it in r["items"]]})
    n = len(sh["missing_price"])
    missing = [M.say(L["prices_missing_one" if n == 1 else "prices_missing"], n=n, total=len(items))] if n else []
    return {"title": meta.get("shopping_title") or L["shopping_title"], "desc": meta.get("shopping_desc", ""),
            "items": items, "runs": runs, "horizon": sh["horizon_cycles"], "horizonEnd": sh["horizon_end"],
            "costs": {"weekly": sh["weekly_cost"], "cycle": sh["cycle_cost"], "firstTill": sh["first_cycle_till_cost"], "partial": n > 0},
            "notes": [*meta.get("shopping_notes", []), L["packs_note"], *missing]}


def page_data(plan, comp, kind="app", ref=None):
    """Everything one page needs. kind "app" holds every view; "recipe" (ref: its key), "cookday" (ref: its entry of
    cookday_pages) and "shopping" are single handouts of the same views."""
    meta, L, lang = plan.get("meta", {}), M.labels(plan), M.language(plan)
    app = kind == "app"
    shopping = shopping_data(plan, comp) if kind in ("app", "shopping") else None
    if app:
        keys, start, title = list(plan["recipes"]), "today", meta.get("name") or L["app_title"]
    elif kind == "recipe":
        keys, start, title = [ref], "recipe/" + quote(ref, safe=""), plan["recipes"][ref]["title"]
    elif kind == "cookday":
        keys, start, title = [d["r"] for d in ref["dishes"]], "cook/" + ref["id"], ref["title"]
    else:
        keys, start, title = [], "shop", shopping["title"]
        shopping["recipes"] = [{"title": r["title"], "line": recipe_line(plan, rk)} for rk, r in plan["recipes"].items()]
    ref_of, base = refs(plan), lang.split("-")[0].lower()
    order = plan.get("shopping", {}).get("category_order", [])
    return {"app": app, "id": meta.get("id", "plan"), "title": title, "start": start,
            "lang": lang, "dir": "rtl" if base in RIGHT_TO_LEFT else "ltr", "locale": meta.get("locale") or LOCALES.get(base, lang),
            "currency": meta.get("currency", "EUR"), "ui": {k: v for k, v in L.items() if not k.startswith(("md_", "allerg", "day_"))},
            "numbers": meta.get("show_numbers", True), "alerts": M.allergy_alerts(plan),
            "weeks": M.cycle_weeks(plan), "startDate": plan["cycle"]["start_date"], "bw": meta.get("bw_kg", 80),
            "micros": [_compact({"k": k, "unit": "g" if k == "fiber_g" else M.MICRO_LABELS[k][1].split()[0], "ref": ref_of.get(k)})
                       for k in PAGE_MICROS],
            "refLabel": meta.get("ref_label"), "sources": meta.get("sources") or SOURCES,
            "sport": not M.general_profile(plan),              # protein per meal, leucine and the amino-acid score are for athletes
            "categories": [*order, *sorted({i.get("category") or L["other"] for i in plan["ingredients"].values()} - set(order))],
            "plan": plan_data(plan, comp) if app else None,
            "recipes": {rk: recipe_data(plan, comp, rk) for rk in keys},
            "cook": cookday_pages(plan) if app else [ref] if kind == "cookday" else [],
            "shopping": shopping}


def fill(data):
    """assets/page.html with the data of one page in it."""
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    # JSON inside <script>: escape <, > and & so no plan string can close the script element or open a comment
    js = (json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e")
          .replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
    values = {"LANG": _html.escape(data["lang"]), "DIR": data["dir"], "TITLE": _html.escape(data["title"]),
              "NOSCRIPT": _html.escape(data["ui"]["noscript"]), "ACCENT_L": PAGE_ACCENT[0], "ACCENT_D": PAGE_ACCENT[1], "DATA": js}
    # one pass, so a placeholder inside plan text is not filled in again
    return re.sub(f"__({'|'.join(values)})__", lambda m: values[m[1]], page)


# ----------------------------------------------------------------------------- markdown

def shopping_markdown(plan, comp):
    """Markdown version of the shopping list for a Project doc (checkbox lists, one section per run)."""
    sh, meta, inv, L = comp["shopping"], plan.get("meta", {}), comp["inventory"], M.labels(plan)
    cur = meta.get("currency", "EUR")

    def num(x, digits=None):
        return (M.fmt_num(round(x, 2)) if digits is None else f"{x:.{digits}f}").replace(".", L["decimal"])

    out = [f"# {meta.get('shopping_title') or L['shopping_title']} — {M.say(L['md_cycle'], n=M.cycle_weeks(plan))}", ""]
    if meta.get("name"):
        out += [M.say(L["md_plan"], name=meta["name"]), ""]
    for a in M.allergy_alerts(plan):
        out += [f"> **{'⚠ ' if a['level'] == 'warn' else ''}{L['md_allergy']}** {a['text']}", ""]
    if meta.get("changelog"):
        out += ["*" + " ".join(meta["changelog"]) + "*", ""]
    if inv["per_recipe"]:
        out += [f"**{L['md_portions']}**", "", f"| | {L['md_eaten']} | {L['md_cooked']} | {L['md_spare']} |", "|---|---|---|---|"]
        for v in inv["per_recipe"].values():
            out.append(f"| {v['title']} | {num(v['eaten'])} | {num(v['cooked'])} | {num(v['spare'])} |")
        out.append("")
    for r in sh["runs"]:
        day = L["day_" + M.WEEKDAYS[dt.date.fromisoformat(r["date"]).weekday()]]
        out += ["---", "", f"## {day} {r['date']} · {r['label']}" + (f" · {r['store']}" if r.get("store") else ""), ""]
        cat = None
        for it in sorted(r["items"], key=lambda i: (i["category"], i["name"])):
            if it["category"] != cat:
                cat = it["category"]
                out += ["", f"### {cat}", ""]
            p, need = it["packs"], f"{round(it['need'])} {it['unit']}"
            qty = L["md_skip"] if p == 0 else (f"{p} × {it['pack_label']}" if p is not None else need)
            bits = []
            if it.get("price_each") is not None and p:
                bits.append("~" + M.say(L["md_each"], price=f"{num(it['price_each'], 2)} {cur}"))
            if str(it.get("link") or "").startswith(("https://", "http://")):
                bits.append(f"[{L['link']}]({it['link']})")
            piece, seq = plan["ingredients"][it["key"]].get("piece_g"), it["packs_by_cycle"]
            pieces = round(it["need"] / piece * 2) / 2 if piece else 0
            extra = [M.say(L["uses"], amount=need), *([M.say(L["pieces"], n=num(pieces))] if pieces > 1 else [])]
            if it.get("alternating"):
                extra.append(M.say(L["packs_vary"], min=min(seq), max=max(seq)) + ": " + ", ".join(map(str, seq[:6])) + (", …" if len(seq) > 6 else ""))
            if it.get("lasts_cycles") and it["lasts_cycles"] >= 1.5:
                extra.append(M.say(L["lasts"], n=num(round(it["lasts_cycles"] * M.cycle_weeks(plan)))))
            if it.get("note"):
                extra.append(it["note"])
            out.append(f"- [ ] **{it['name']}** — {qty}" + (" · " + " · ".join(bits) if bits else "") + f" *({'; '.join(extra)})*")
        out.append("")
    out += ["---", "", f"## {L['md_cost']}", "", f"| | {M.say(L['md_approx'], currency=cur)} |", "|---|---|"]
    out.append(f"| {L['md_recurring']} | {sh['cycle_cost']:.0f} |")
    out.append(f"| {L['md_per_week']} | {sh['weekly_cost']:.0f} |")
    out.append(f"| {L['md_eaten_thrown']} | {sh['consumed_value_per_cycle']:.0f} / {sh['waste_per_cycle']:.0f} |")
    out.append(f"| {L['md_first']} | {sh['first_cycle_till_cost']:.0f} |")
    out += ["", *shopping_data(plan, comp)["notes"][-1:]] if sh["missing_price"] else []
    out += ["", f"## {L['md_recipes']}", ""]
    for rk in plan["recipes"]:
        out.append(f"**{plan['recipes'][rk]['title']}** {recipe_line(plan, rk)}")
        out.append("")
    return "\n".join(out)


# ----------------------------------------------------------------------------- files

APP_NAME = "meal-plan"
RESERVED = {APP_NAME, "shopping-list"}


class OutputError(Exception):
    pass


def slug(text):
    """Filesystem-safe page name: lower-case letters, digits, '-' and '_' only (no dots, slashes or drive
    letters, so a plan key can never point outside the output directory)."""
    s = re.sub(r"[^a-z0-9_-]+", "-", str(text).lower()).strip("-_")
    return s or "page"


def plan_pages(plan, include_recipes=True, include_cookdays=True, include_shopping=True, only=None):
    """Map every page to a unique, safe file name: the app first, then the handouts. Raises OutputError on
    collisions (including recipe keys that differ only in case or punctuation, and names that clash with the app,
    the shopping list or cook-day pages)."""
    pages, owner = [("app", None, APP_NAME)], {APP_NAME: "the plan app"}

    def claim(name, what):
        if name in owner:
            raise OutputError(f"{what} and {owner[name]} would both be written to {name}.html — rename one of them")
        owner[name] = what
        return name

    if include_recipes:
        for rk in plan["recipes"]:
            if only and rk not in only:
                continue
            name = slug(rk)
            if name in RESERVED:
                raise OutputError(f"recipe key {rk!r} clashes with the reserved page name {name!r}")
            pages.append(("recipe", rk, claim(name, f"recipe {rk!r}")))
    if include_cookdays and not only:
        for d in cookday_pages(plan):
            pages.append(("cookday", d, claim(d["id"], f"cook-day page {d['title']!r}")))
    if include_shopping and not only:
        pages.append(("shopping", None, claim("shopping-list", "the shopping list")))
    return pages


def safe_path(out_dir, name, ext):
    """Join and verify the destination stays inside out_dir (defence in depth on top of slug())."""
    root = os.path.realpath(out_dir)
    path = os.path.realpath(os.path.join(root, name + ext))
    if os.path.dirname(path) != root:
        raise OutputError(f"refusing to write outside {root}: {path}")
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("out_dir")
    ap.add_argument("--only", help="recipe keys: write only these handouts (and the app)")
    ap.add_argument("--no-shopping", action="store_true", help="no shopping-list handout (the app keeps its list)")
    ap.add_argument("--no-cookdays", action="store_true", help="no cook-day handouts (the app keeps them)")
    a = ap.parse_args()
    try:
        plan = M.load(a.plan)
        pages = plan_pages(plan, include_cookdays=not a.no_cookdays, include_shopping=not a.no_shopping,
                           only=set(a.only.split(",")) if a.only else None)
    except M.PlanError as e:
        sys.exit(f"PLAN ERRORS:\n{e}")
    except OutputError as e:
        print(f"OUTPUT ERROR: {e}")
        sys.exit(1)
    missing = M.missing_labels(plan)
    if missing:      # stderr: stdout lists the written files and nothing else
        print(f"NOTE: no '{M.language(plan)}' wording for {len(missing)} labels, shown in English. "
              f"Add them to meta.ui: {', '.join(missing)}", file=sys.stderr)
    comp = json.loads(json.dumps(M.compute(plan), default=M._json_default))
    os.makedirs(a.out_dir, exist_ok=True)

    def write(name, ext, text):
        path = safe_path(a.out_dir, name, ext)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        print(path)

    for kind, ref, name in pages:
        write(name, ".html", fill(page_data(plan, comp, kind, ref)))
        if kind == "shopping":
            write(name, ".md", shopping_markdown(plan, comp))


if __name__ == "__main__":
    main()
