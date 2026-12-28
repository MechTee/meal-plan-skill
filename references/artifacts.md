# Outputs: scratchpad, plan page, workbook, handouts

## Scratchpad (phase 4, inline in chat — not an artifact)

Keep it to what the athlete must judge, in their language and in plain words. Template (leave out the
rows that do not apply, e.g. the pre-workout and rest-day parts for someone who does not train):

```markdown
**Your targets**
Training day 3,000 kcal: 215 g protein, 365 g carbs, 76 g fat · rest day 2,700 kcal · 200 kcal a day free for extras
Why: you burn about 2,950 kcal on an average day, this adds a little for slow muscle gain. We adjust after 2–3 weeks.

**I assumed** desk job · 7,000 steps · 5 meals · microwave at work — tell me what is wrong

**Training day (session at 18:00)**
| Time | Meal | What | kcal | Protein g | Carbs g | Fat g |
|---|---|---|---|---|---|---|
| 07:30 | Breakfast | overnight oats, soy drink, isolate, berries, seeds | 690 | 44 | 80 | 19 |
| 15:30 | Pre-workout plate | rucola-beet salad · rice · dal (batch) | 720 | 40 | 120 | 7 |
| 17:00 | Pre-workout drink | citrulline 15 g · beta-alanine 4 g · taurine 2 g · salt 2 g · glycerol 40 g in 1.3 L | 170 | 0 | 40 | 0 |
| … | | | | | | |
| | **Total** | | **3,190** | **209** | **350** | **86** |

**Rest day** — same table, only rows that differ.

**Your week** | Mon dal, then curry | Tue chili, then bolognese | …

**Cook days** — Sunday A (weeks 1, 3): 4 dishes, 20 boxes · Sunday B (weeks 2, 4): chili and curry
| Dish | You eat per 4 weeks | You cook | Left over |

**Vitamins and minerals to watch** — only what is not covered, plus what their diet makes risky
**Supplements** — dose · when · why
**Cost** about €72 a week
**Before I build it** — 1–3 questions
```

A flag from the check goes in as what it means and what you suggest, not as the flag text.

Then ask (structured question if available, else plain text): "Approve and build" (recommended when there are no flags) / "Change
something" / "Show a full day in detail".

## Workbook (`build_workbook.py`)

For athletes who want to see or change the numbers. Sheets, in order — this matches the athlete's
established workbook and must stay this way:

| Sheet | Content |
|---|---|
| Week summary | one row per distinct day (template days, plus override days labelled "· weeks 2, 4"): type, kcal, protein, fat, sat, unsat, carbs, fibre, salt (green links to day sheets), targets (blue), Δ; cycle average weighted by how many weeks use each row; cycle calendar (kcal and protein for every week × day); micronutrient table per day (links to Micros) with food average, supplements/day, average incl. supplements, floor, aim, UL, % of aim; EAA table per day (links to EAA) with FAO-pattern scoring and the limiting amino acid |
| Micros | per day block: one row per meal × 23 micronutrients (SUMPRODUCT/SUMIF formulas into Ingredients), day total |
| EAA | per day block: per meal protein (link) + 11 essential amino acids, total, "Leucine ≥ 2.5 g?" |
| Ingredients | per 100 g/ml: macros, Source, 23 micros (outline-grouped), 11 amino acids (grouped), digestibility |
| Mon … Sun (+ override days, e.g. "Sat wk2+4") | "Meal / ingredient · Sub-group · Amount (g/ml) · Ingredient (lookup) · kcal · Protein · Fat · sat · unsat · Carbs · Fiber · Salt"; meals in the order of the day, meal header rows, subtotals, day total, target, Δ, energy split, protein per kg |

Lookups: every formula matches ingredients by the **ID** column on the Ingredients sheet (e.g.
`ING_SOY_CHUNKS`, derived from the plan key, letters/digits/underscore only) — never by the display
name, because spreadsheet matching ignores case and treats `*`, `?`, `~` as wildcards. On the day
sheets the ID in "Ingredient ID (lookup)" is a dropdown; the name in column A and the nutrients follow
it. To swap an ingredient, pick another ID. For a new food, add its row on the Ingredients sheet first.

Conventions: Arial; blue = inputs, green = cross-sheet links, black = formulas; header fill
`#E8ECE6`; batch portions are expanded into scaled ingredient rows with the batch named in
"Sub-group" so every gram is visible and editable. Every sheet prints on A4 landscape, one page wide;
the Ingredients and day sheets repeat their header row. The workbook is in English whatever the plan's
language is.

After building: run `scripts/recalc.py` (0 errors required) and `scripts/check_workbook.py`
(workbook vs engine). If the athlete already has a workbook in this format and only
wants it updated, edit theirs in place (keep their manual edits and formulas; openpyxl
`insert_rows` does not adjust formula references, so insert rows with LibreOffice or rebuild the
affected sheet) instead of regenerating.

## The plan page (`render_pages.py` → `meal-plan.html`)

One self-contained file, built for a phone in one hand: no network, no web fonts, works offline. Each
tab answers one question without scrolling past reference data first.

| Tab | Question | What it shows |
|---|---|---|
| Today | What do I eat now, what do I weigh? | meals by clock time, the next one opened with its amounts; circles fill as meals are eaten, kcal and protein count up; tonight's freezer portions and `night_before` recipes for tomorrow; next shop and cook day; supplements |
| Week | What is coming? | the dishes per day, shops and cook days, what is the same every day, daily targets; prints as the full week with every meal |
| Shop | What do I buy next? | the next shopping days across cycles, the next one with something to buy opened; runs on the same day are one list. A day you did not finish stays for two days, for a week once started. Whole packs by shop section, online orders first. With prices missing the costs say "at least". "All runs" shows the runs one by one, for any cycle up to `horizon_cycles` |
| Cook | What do I do on cook day? | dishes and boxes, everything to get out, the session's own steps, then each dish with ingredients, steps and timers |
| Recipes | How do I make this? | ingredients (scalable), steps with timers, storage; protein quality, vitamins and minerals folded away |

Behaviour worth knowing when you describe it: ticks are stored in the browser that opened the page
(meals per date, shopping per run and cycle); ticks on recipes and cook days disappear after 12 hours,
so the next cook day starts clean; timers survive a reload and keep the screen on while they run.

Words on the page come from `assets/ui.json` (English and German) in `meta.language`; `meta.ui`
replaces single labels or supplies another language. Everything else on the page comes from
`plan.json`: to change a page, change the plan and re-render — don't hand-edit HTML.

## Handouts (`<recipe>.html`, `cook-<session>.html`, `shopping-list.html`)

The same views as single files without the tab bar, for the kitchen printer or for someone who only
cooks or only shops. Both kinds come from `assets/page.html`.

Markdown (`shopping-list.md`): checkbox list per run with the same data plus the portions-per-cycle
table, cost table and recipe quick reference. If the host has project docs, save it there (e.g.
`shopping-list-<N>-weeks.md`, replacing an older version after reading it) and keep a one-line
dated changelog in `meta.changelog`.

Delivery: the plan page first, as one published page or one file. Republish to the same URL on later
changes (keep published URLs in `meta.pages`, `meal-plan` first, handouts by recipe key).
