# plan.json format

One file drives every output. `assets/example_plan.json` is a complete, valid example (a 4-week
vegetarian lean-gain plan with four batch mains, a weekly rice batch, A/B cook days and a week
override) — copy its structure. `python3 scripts/mealplan.py check plan.json` validates the file
and lists every unknown key reference.

## Top level

```json
{
  "meta": {...},
  "targets": {...},
  "ingredients": {"<key>": {...}},
  "recipes": {"<key>": {...}},
  "days": {"Mon": {...}, "Tue": {...}, "...": {}, "Sun": {...}},
  "week_overrides": {"2": {"Sat": {...}}},
  "cycle": {...},
  "shopping": {...}
}
```

## meta

| key | meaning |
|---|---|
| name | plan name shown on pages |
| athlete, bw_kg | body weight drives protein/kg and per-feeding targets on pages |
| id | short key for this plan (e.g. `"anna"`); needed when one browser opens several plans, because ticks are stored under it. Never change it later |
| language | language of the page labels, `"en"` (default) or `"de"`; any other tag works with `ui`. Write the plan's own texts in the same language |
| ui | labels that differ from `assets/ui.json`, e.g. `{"nav_today": "Aujourd'hui"}`: single words the athlete prefers, or a whole language. Keep the `{placeholders}`. `render_pages.py` lists labels that are still missing |
| currency, locale, country | `"EUR"`, `"de-DE"` — number, date and price formatting (default from `language`) |
| show_numbers | `false` hides calories, macros and nutrition panels on all pages (see SKILL.md → Safety) |
| allergies | **required.** `{"status": "none" \| "known" \| "unknown", "items": ["peanuts", "sesame"], "traces_matter": true, "note": "…"}`. `known` needs at least one item; unanswered = `unknown`, never `none` |
| ffm_kg, exercise_kcal, goal | fat-free mass (from `targets.py` → `bmr.ffm_kg`) and planned exercise energy per day type, e.g. `{"training": 435, "rest": 0}` — the check computes energy availability per day; a day can override with its own `exercise_kcal`. `goal: "cut"` makes a missing EA check a flag. Not needed with `targets.sport_focus: "general"` |
| freezer_portions | freezer capacity in containers (number ≥ 0); the check flags any peak above it. `0` means no freezer, so every frozen batch portion is flagged; leave it out only when capacity is genuinely not a constraint |
| workbook_notes | list of short notes for the athlete (e.g. week-2/4 swaps), shown on the Week tab of the plan page and under the Week summary title of the workbook. Don't write about sheets or files here |
| ref_label | footer text for the micro bars, e.g. "Bars show % of your daily aim (D-A-CH + athlete adjustments)." |
| sources | `[["USDA FoodData Central","https://fdc.nal.usda.gov/"], …]` for the page footers |
| shopping_title, shopping_desc, shopping_notes | shopping page text |

## targets

```json
{
  "training": {"kcal": 3000, "protein_g": 215, "carb_g": 365, "fat_g": 76},
  "rest":     {"kcal": 2700, "protein_g": 215, "carb_g": 290, "fat_g": 76},
  "free_kcal": 200, "fiber_min": 30, "salt_max": 6,
  "micros": {"iodine_ug": {"floor": 200, "aim": 200, "ul": 600, "supplement": 133,
                           "supplement_note": "400 µg tablet every 3rd day"}}
}
```
- `free_kcal` is on top of the planned meals: the pages show it as "free for extras", the totals leave it out.
- `sport_focus: "general"` (written by `targets.py`) marks a plan for someone who does no sport: the check
  skips energy availability and flags salt from `salt_max` on (for athletes from 1.5 times that, because
  of sweat), and the pages leave out protein per meal, leucine and the amino-acid score.

`micros` keys are the nutrient keys below; take them from `targets.py` output, together with
`targets.reference` (the reference edition and population the floors come from — the check report
prints it). `supplement` is a
daily average and is added to food in checks and in the workbook ("Supplements / day" row).

Upper limits: `ul` applies to the **total** intake. `limits: [{"basis": "<form key>", "ul": n}]`
applies to one form only (magnesium → `magnesium_added_mg` 250; folate → `folate_added_ug` 1000;
vitamin A → `retinol_ug` 3000; niacin → `nicotinamide_mg` 900 and `nicotinic_acid_mg` 10). Say what form a
supplement is in with `supplement_forms`, e.g. `{"supplement": 20, "supplement_forms": {"nicotinamide_mg": 20}}`.
A magnesium supplement always counts as added magnesium, and a folate supplement always counts as added
folate (EFSA 2023: the folate UL covers folic acid **and** the 5-MTHF salts combined — methylfolate is not
exempt); for the others an unknown supplement form
leaves the limit **unresolved** (reported, never "ok").

## ingredients

(`//` comments below are explanations only — JSON files cannot contain them.)

```json
"chunks": {
  "name": "Soy chunks, dry",            // unique — it is the lookup key in the workbook
  "unit": "g",                           // "g" (default) or "ml" (drinks, also water); values are per 100 of this unit
  "category": "Powders (online)",        // shopping-list group
  "source": "Vantastic Foods label (macros); USDA FDC 174276 soy flour defatted (micros)",
  "per100": {"kcal": 332, "protein_g": 49, "fat_g": 1.2, "satfat_g": 0.3, "carb_g": 27,
             "sugar_g": 7, "fiber_g": 8.8, "salt_g": 0.01, "iron_mg": 9, "magnesium_mg": 290},
  "aa": {"his": 1.27, "ile": 2.2, "leu": 3.82, "lys": 3.04, "met": 0.64, "cys": 0.64,
         "phe": 2.45, "tyr": 1.76, "thr": 1.86, "trp": 0.64, "val": 2.3},   // g per 100 g
  "digestibility": 0.9,
  "allergens": ["soy"],                  // what the product contains (see list below); [] = none
  "may_contain": [],                     // trace warnings from the label
  "origin": "plant",                     // plant | fungal | animal | other (water, salt, pure compounds) — only animal foods contain preformed retinol
  "fortified_with": [],                  // parent nutrients added by the maker, e.g. ["calcium_mg", "vitD_ug", "folate_ug"]
  "piece_g": null,                       // grams per piece when bought by the piece
  "shop": {"buy": "stock", "pack_size": 1000, "pack_unit": "g", "pack_label": "Vantastic Soja Schnetzel 1 kg",
           "price": 8.99, "store": "online", "link": "https://…", "shelf_days": null, "carry": true,
           "note": "the fine variant suits the dal"}
}
```

Nutrient keys (`per100`): `kcal protein_g fat_g satfat_g carb_g sugar_g fiber_g salt_g` and
`thiamin_mg riboflavin_mg niacin_mg pantothenic_mg b6_mg biotin_ug folate_ug b12_ug potassium_mg
phosphorus_mg magnesium_mg calcium_mg zinc_mg iron_mg selenium_ug iodine_ug vitA_rae_ug vitC_mg
vitD_ug vitE_mg vitK_ug sodium_mg nitrate_mg`.
Nutrient **forms** with their own upper limits (optional per100 keys): `retinol_ug` (preformed
vitamin A, part of `vitA_rae_ug`), `folate_added_ug` (folic acid + added 5-MTHF from fortification, part of `folate_ug`; the older key
`folic_acid_ug` counts as a known part of it only — in a fortified food the 5-MTHF share stays unknown,
so give `folate_added_ug` to resolve the limit),
`magnesium_added_mg` (added/supplemental magnesium), `nicotinamide_mg`, `nicotinic_acid_mg` (part of
`niacin_mg`). When a form is not given it is 0 where that is certain — the parent nutrient is 0;
retinol in a `plant`, `fungal` or `other` ingredient; added folate, added magnesium and the niacin forms in a food not
`fortified_with` that nutrient — and unknown otherwise; a form limit with any unknown amount stays
"UL unresolved".

Leave a key **out** (or `null`) when unknown — it is tracked as missing data; write `0` only when the
true value is zero. A total with missing values is a **lower bound**: the check, report, workbook
("Food without a value" and "Status" rows) and pages show it with "≥". A lower bound can show that a
minimum is met or an upper limit is exceeded, but never that intake stays *below* an upper limit —
that stays "UL unverified" until the values are filled in. `sodium_mg` defaults to `salt_g × 400`.
Carbs are net carbs (EU-label style); fibre separate. For US-label data subtract fibre from total
carbohydrate.

Allergen names: use the EU's 14 regulated allergens — `gluten`, `crustaceans`, `eggs`, `fish`,
`peanuts`, `soy`, `milk`, `nuts` (tree nuts), `celery`, `mustard`, `sesame`, `sulphites`, `lupin`,
`molluscs` — plus anything the athlete names (e.g. `kiwi`, `lactose`). Lower case. An ingredient with
no `allergens` key is "not checked", which the check reports when the athlete has allergies.

`shop.buy`:
- `stock` — bought once per cycle on the stock-up run (dry goods, tins, frozen, powders, spices).
  `meta.freezer_portions` counts cooked boxes only: with a small freezer make frozen goods `fresh` with
  `shelf_days: 90`, so they are bought week by week
- `fresh` — bought on the fresh run that covers the day it is eaten (leaves, fruit, drinks)
- `batch` — bought on the cook day for the batch session (onions, peppers, roots); day use of a
  batch-class item goes on the fresh run
- omit `shop` for things never bought (tap water, herbs from the garden). Tap water has the key `water`:
  the list of things to get out on a cook day leaves it out

`pack_unit: "pc"` + `piece_g` for items sold per piece (kiwi 75 g, avocado ~150 g flesh, lemon
juice per lemon). `pack_label` is read after a count ("2 ×"), so write "tin 400 g" or "piece", not "1 piece".
`shelf_days` makes leftovers expire; `carry: false` forbids carry-over. `store` groups
a run by shop; when its name contains "online", that group comes first with a note to order ahead.

## recipes

```json
"dal": {"title": "Red Lentil Dal", "kind": "batch", "portions": 5, "storage_units": null,
        "tag": "lean", "when": "Batch · Sunday A", "desc": "…",
        "items": [["lentils", 300], ["tomatoes", 800, null, "2 × 400 g"], ["chunks", 100, "fine variant blends in"]],
        "prep": ["Soak the soy chunks in 400 ml of the water for 10 minutes."],
        "steps": [["Simmer half-covered. Stir every few minutes, it sticks easily.", 20], ["Divide into 5 equal portions…", null]],
        "notes": ["Keeps 3 days in the fridge or 3 months in the freezer."], "accent": ["#966300", "#EDBB45"]}
```
- `kind`: `batch` (cooked in sessions, eaten as portions from the freezer/fridge) or `single`
  (made fresh each time; `items` are one serving).
- Items: `[ingredient_key, amount, note?, display?]` — amount in the ingredient's unit; `display`
  overrides the shown amount ("2 tins").
- `portions` may be "parts": a rice batch of 400 g dry split into 23 parts lets days take 4 or 3
  parts. Set `storage_units` (containers per batch, e.g. 6 bags) so the freezer count is right.
- `steps`: `[text, minutes|null]` — minutes become a timer button on the page.
- `night_before: true` on a `single` recipe (overnight oats) puts it on the evening before under
  "Tonight, for tomorrow", and the check expects its ingredients to be bought by then. Batch portions
  appear there by themselves, to move from freezer to fridge.
- `when` is one short line ("Sunday A", "Daily · 07:30"). `accent` is two colours as `#RRGGBB`: one dark
  enough for white text (light theme) and one light enough for black text (dark theme). Leave it out for
  the built-in palette.

### Writing recipes

The athlete stands in the kitchen with a phone. Each step is one action they can finish and tick:

- Say what goes in, at what heat, for how long, and how it looks when it is done: "Fry the onion in the
  oil over medium heat until soft and golden" (8 min), not "Cook onion in oil".
- Every ingredient of `items` appears in `prep` or `steps`, with the same name. When an amount is used
  in two places, name both parts ("400 ml of the water", "the remaining 700 ml").
- `prep` is what happens before the first pan is hot: soaking, chopping, rinsing, weighing the empty pot.
- Batch recipes end with dividing, cooling and freezing. `notes` say how long the food keeps and how to
  reheat it (steaming hot all the way through, at least 70 °C). Cooked rice cools within an hour.
- Use `display` for household measures the scale is wrong for: `"2 tins"`, `"1 tsp"`, `"½ avocado"`.
- Timers only where someone would set one.

## days and week_overrides

```json
"Mon": {"label": "Monday", "type": "training", "meals": [
  {"name": "Pre-workout plate", "time": "15:30", "parts": [
     {"recipe": "salad"}, {"recipe": "dal", "portions": 1}, {"recipe": "rice", "portions": 4},
     {"ingredient": "avocado", "amount": 70, "label": "fat topper"}]}]}
```
- All seven days are required (`Mon` … `Sun`). `type` is `training` or `rest` (picks targets). Without
  training use `rest` for all seven; the pages then don't mention day types.
- `time` is `"HH:MM"`. When every meal of a day has one, the outputs show the day in that order
  (a night shift that runs past midnight stays in the order written).
- `label` on a part is shown with it: `{"recipe": "rice", "portions": 4, "label": "1 training bag"}`
  reads "1 training bag" instead of "4 parts".
- `label` may carry a suffix, e.g. `"Wednesday (legs)"` → sheet title "Wednesday — Training (legs)".
- `week_overrides` replaces whole days in specific weeks of the cycle (`"2": {"Sat": {…}}`).
  Overrides are first-class: `mealplan.py check` evaluates every actual day of the cycle (labels like
  `Sat (wk 2, 4)`), micronutrient averages and maxima cover all `weeks × 7` days, and the workbook
  gets one extra day sheet per distinct override (`Sat wk2+4`; identical overrides in several weeks
  share a sheet) plus a cycle calendar on the Week summary.

## cycle

```json
"cycle": {"weeks": 4, "start_date": "2026-11-02",
  "sessions": [
    {"label": "Sunday A", "weeks": [1, 3], "day": "Sun", "prior": true,
     "cook": {"dal": 1, "chili": 1, "curry": 1, "bolo": 1, "rice": 1},
     "prep": ["You need two large pots, two medium pots, kitchen scales, 20 boxes and 6 freezer bags."],
     "steps": [["Start the rice. Soak the soy chunks for each dish in its own bowl.", 12], ["…", 30]]},
    {"label": "Sunday B", "weeks": [2, 4], "day": "Sun", "prior": true, "cook": {"chili": 1, "curry": 1, "rice": 1}}]}
```
- `start_date` is **required**: the Monday of week 1, `"YYYY-MM-DD"`. Every date on the pages and the
  shopping list is counted from it. `prior: true` puts the event in the previous calendar week
  (the Sunday *before* the week it feeds). Sessions happen before that day's meals.
- `surplus_policy` (optional): when a recipe is cooked more often than it is eaten, its spare portions
  pile up every cycle and the freezer never reaches a steady state — the check flags this. Either
  rebalance, or declare what happens to spares: `{"mode": "discard", "keep": 2}` (portions above
  `keep` per recipe — or `{"chili": 3}` — are given away or thrown out at each cycle end, i.e. just
  before the recipe's first batch of the new cycle is cooked; the check simulates until the freezer
  has converged and reports that peak) or
  `{"mode": "horizon", "cycles": 6}` (no policy; the freezer is verified for that many cycles only).
- Sessions are identified by an optional `id` (unique) or their position — not by `label`. Two
  sessions may share a label ("Sunday"); each distinct definition gets its own cook-day page
  (`cook-sunday-wk1-3.html`, `cook-sunday-wk2-4.html`, titled with the weeks). Definitions that are
  identical except for their weeks share one page.
- `cook` maps batch recipe → number of batches. `steps`/`prep`/`notes` feed the cook-day page. With
  several dishes, write `steps`: the order that keeps the stove busy (rice first, long simmers next,
  chopping while something cooks, portioning last), not the recipes again; the page shows each dish's
  own steps below. `prep` lists pots, boxes and bags. Without `steps` the page goes dish by dish.

## shopping

```json
"shopping": {
  "stock_run": {"day": "Sat", "prior": true, "label": "Stock-up", "store": "REWE + online"},
  "fresh_runs": [{"day": "Sat", "prior": true, "label": "Weekly fresh run", "store": "REWE + Lidl",
                  "covers": ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]}],
  "batch_label": "Batch shop", "batch_store": "REWE",
  "category_order": ["Fruit & veg", "Dry goods", "Tins", "Frozen"]}
```
- `category_order` (optional): the ingredient categories in the order of the athlete's shop, so the list
  is walked once. Categories not listed follow alphabetically.
- One stock-up run per cycle (week 1), one batch shop per cook session (same day), and the fresh
  runs every week. Split fresh runs for perishables, e.g. Sat covers Sun–Wed and Wed covers Thu–Sat.
- `batch_days_before` (optional, default 0): do the batch shop that many days before the cook day. Set 1
  for a Sunday cook day where shops are closed on Sunday (Germany, Austria, Switzerland and others).
- Runs on the same day are one list on the plan page: the athlete walks the shop once.
- Every use has a date. A purchase only serves uses on or after the day it is bought and on or before
  its expiry (`shelf_days`). The check warns when a covered day comes **before** its fresh run ("buy it
  earlier") or **after** the shelf life ("add a fresh run closer to those days") — split fresh runs
  until these warnings are gone.
- `horizon_cycles` (optional, default ≈ one year: `ceil(52 / weeks)`): how many cycles the shopping list
  is simulated for. Every cycle in that range has its own computed quantities (`packs_by_cycle`); the
  page shows nothing beyond it, rather than guessing. The end date is fixed by this number and
  `cycle.start_date`, so re-rendering an unchanged plan gives the same end: to extend an expired list,
  raise `horizon_cycles` (to at least the cycle the page reports) and re-render.
- The engine buys whole packs, reuses leftovers first (FIFO, expired lots dropped), and reports per
  item `packs` for the coming cycle, `packs_by_cycle` (alternating buys) and `lasts_cycles` for slow
  movers. Cost: `first_cycle_till_cost` (what the first cycle costs at the till), `cycle_cost` /
  `weekly_cost` (recurring cost — use this for the budget) = `consumed_value_per_cycle` (food eaten,
  pro-rated per pack, so a slow mover still costs its share every cycle) + `waste_per_cycle` (what
  is actually thrown away: leftovers with `carry: false` and expired lots, measured in a long
  simulation). Stock that carries over is neither.
