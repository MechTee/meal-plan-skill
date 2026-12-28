---
name: athlete-meal-plan
description: Build a complete personal meal plan from an interview the athlete controls the depth of, then calories, macros and micronutrient targets, a draft plan to approve, and the finished set - one phone page with today's meals, the dated shopping list, cook days and recipes, a formula-driven Excel workbook and printable handouts. Use this whenever someone wants a meal plan, diet plan, meal prep or batch-cooking plan, macro or calorie targets with meals attached, a pre-workout / pump protocol with food, or a shopping list built from a training plan - for themselves or an athlete they coach, for bodybuilding and every other sport, and also for people who do not train and want to lose weight or eat better - even if they only say "plan my food for training", "bulk/cut plan", or "meal prep for the gym".
---

# Athlete meal plan

You are building a plan an athlete will actually live with for weeks: they cook from it, shop from
it, and edit it. That shapes everything below. Numbers have to add up across files (the workbook,
the shopping list and the recipe pages are generated from one `plan.json`, never typed separately),
quantities follow real pack sizes, and the athlete approves a draft before anything is built.

**Who it is for.** Mostly lifters, but the same plan works for a runner, a team player or someone who
does not train at all; "athlete" below means whoever the plan is for. For someone who does not train,
set `sport_focus: "general"`, leave out the pre-workout topic, and don't bring up pre-workout
drinks, nitrate or sports supplements.

**How to talk to them.** In their language and in everyday words. Write "215 g protein", not "215 P".
Explain a term the first time it matters ("maintenance, what you burn on an average day"). File names,
`plan.json`, script names and check output are your tools, not their reading: turn a flag into what it
means and what you suggest ("You would need room for about 40 boxes, you have 24. I can cook two
dishes per Sunday instead of four.").

The work runs in seven phases. Track them with the task list.

1. Gather what is already known
2. Interview: one opening question, then as deep as the athlete wants
3. Targets (energy, macros, micros)
4. Scratchpad plan → approval loop
5. Harden the data (labels, prices, packs)
6. Build the artifacts
7. Verify and hand over

Scripts live in `scripts/`, templates in `assets/`, deeper guidance in `references/`.
`assets/example_plan.json` is a complete worked plan — read it once before writing your own
`plan.json`; it is the fastest way to see the shape. Copy its structure and the way its recipes are
written, not its numbers: it has open check flags on purpose (freezer, day totals).

**This skill is a folder, not just this file.** It needs `scripts/`, `assets/` and `references/`
next to SKILL.md (see README.md for installation). If `scripts/mealplan.py` is missing, the install is
incomplete: tell the user, point them to the repository README to reinstall the full folder, and
don't try to rebuild the scripts from memory. The interview (phase 2) can start meanwhile.

Python 3.10+ with `openpyxl` is required (`pip install -r requirements.txt`). LibreOffice is
optional (workbook recalculation and error check); Playwright is optional (page screenshots).

## Host capabilities

Hosts differ. Before phase 2, check which tools this session actually has and use the first
available option in each row — never stall because a preferred tool is missing.

| Need | Preferred | Fallback |
|---|---|---|
| Structured questions | `AskUserQuestion` (≤ 4 questions per call) | numbered options in a normal message, at most 5 short questions per message; the user answers with numbers or text |
| Workbook recalculation | `python3 scripts/recalc.py` (LibreOffice) | exit code 3 = no LibreOffice: deliver the workbook anyway (Excel, LibreOffice and Google Sheets compute formulas on open), say it was not error-checked here, and rely on `mealplan.py check` for the numbers |
| Delivering files | a file-delivery tool (`SendUserFile`, `present_files`, …) | write to an `outputs/` folder in the working directory and give the paths |
| HTML pages | an artifact/publishing tool, if the host has one: publish `meal-plan.html` as one page | deliver the `.html` files; they are self-contained and open in any browser (tick state stays in that browser) |
| Parallel research | a subagent tool | research products one shop at a time |
| Memory, project docs, Drive | whatever connectors exist | ask the user; none of them is required |

Name the fallbacks you use once, in a line, so the user knows what they get.

---

## 1 · Gather what is already known

Before asking anything, look for answers the athlete already gave, in whatever this host offers:
memory (body stats, diet, training, an existing nutrition plan), attached project docs, earlier
outputs (cooking pages, shopping lists, a previous `plan.json`) and an existing meal-plan workbook
(uploaded, or in a connected drive).
Anything found becomes a pre-filled default the athlete only confirms. If a full plan already
exists, ask one question first: build a new plan, or revise the existing one (then skip to the
phase the change touches — most revisions are phase 4 → 6).

When the athlete says "the research was already done" or points at earlier outputs, retrieve
those values (read the earlier page or file) rather than recomputing them from databases.

## 2 · Interview

Open with **one** question, alone, and nothing else in that message: *How do you want to start?*

- **Quick start** (recommended) — about a dozen short questions, sensible defaults for the rest
- **Standard** — the usual questions on every topic
- **Choose per topic** — the athlete sets the depth of each topic

Skip the opening question when the request already answers it ("ask me as little as possible", "go
deep on training"). Then, whatever they chose, ask the **safety screen** first, and continue:

- *Quick start*: the two rounds under "Quick start" in `references/interview.md`. Everything not asked
  takes its default; list those defaults with the draft plan so the athlete can correct them.
- *Standard*: topic by topic, the Quick and Standard questions.
- *Choose per topic*: the depth picker below, then topic by topic at the chosen depth.

**Depth picker** (only for "Choose per topic"). Ask with `AskUserQuestion` when available — it takes
at most four questions per call, so the seven topics go in two calls (4 + 3); otherwise list the
seven topics with the four options in one message. Every topic gets the same four
options, in this order:

- **Skip** — use what you already know or sensible defaults (say which defaults afterwards)
- **Quick** — one or two questions
- **Standard** — the usual set
- **Deep dive** — everything that could change the plan

Topics, in order:

1. Goal (and timeline, rate of change, competition dates)
2. Current body composition
3. Training and lifestyle (sessions, timing, steps, job, sleep, sweat)
4. Preferences and dietary restrictions (vegan etc., allergies, dislikes, religious rules)
5. Cooking (batch cooking or not, freezer and fridge space, time, kitchen kit)
6. The whole pre-workout process (pre-workout meal, drink/shake, intra, post) — only for people who train
7. Sourcing and shopping (country, supermarkets, online, budget, rhythm)

The question bank, per topic and depth, is in `references/interview.md` — read it now. Rules that
keep the interview pleasant:

- Use concrete options (≤ 4 questions per `AskUserQuestion` call, or a short numbered list); the
  athlete can always answer in their own words.
  Pre-fill known answers as the first option, marked "(current)".
- Never ask what you can calculate or already know. Group related questions in one call, and say how
  much is left ("two short rounds to go").
- Safety screens are asked whatever depth was chosen (food allergies and intolerances, age band,
  health conditions or medication that change protein/caffeine/salt advice, drug-tested sport,
  history of disordered eating — asked gently and once). See "Safety" below for what each answer
  changes.
- **Allergy status is never assumed.** Record it in `plan.json` as `meta.allergies.status`:
  `none` (the athlete said so), `known` (with the list), or `unknown` (skipped, unsure, or no answer).
  Skipping the Preferences topic or running unattended does not make it `none`.
- If the athlete is not there to answer (scheduled run), take the defaults, say which, and continue
  — with allergy status `unknown`, stated at the top of the hand-over as something to confirm before
  cooking or shopping.

Write the answers into `profile.json` (fields in `scripts/targets.py` docstring) as you go.

## 3 · Targets

```bash
python3 scripts/targets.py profile.json targets.json
```

This gives BMR (Mifflin-St Jeor, averaged with Katch-McArdle when body fat is known), maintenance
for training and rest days, goal adjustment, protein/fat/carbs per day type and a micronutrient
table with three levels per nutrient: **floor** (D-A-CH reference), **aim** (athlete-adjusted —
energy-scaled B vitamins, +20 % magnesium, phytate-tier zinc, ×1.8 iron for plant-based diets,
sweat sodium, etc.) and **UL** (EFSA). The rationale for every adjustment, plus protein/carb ranges
by sport and the evidence behind the pre-workout protocol, is in `references/nutrition.md`.

If `targets.py` reports **infeasible targets** (exit code 3: protein and the minimum fat already use
more energy than the day allows), do not adjust numbers by hand to make it work — show the athlete
why, and revise the constraints with them (slower rate, maintenance, a protein target lower in the
evidence range) or recommend individual professional guidance.

Show the athlete one compact table (training day / rest day, or a single row for someone who does not
train: kcal, protein, carbs, fat) and the micro
targets that matter for *their* plan (the ones their diet makes risky — e.g. B12, iodine, iron,
zinc, calcium, vitamin D for plant-based eaters; sodium for heavy sweaters). Their own numbers win
if they have them (a coach's targets, a recent lab value): use them and note the source.

These are starting estimates. Say so once, and give the adjustment rule: 7-day weight average,
change kcal in ~150 kcal steps after 2–3 weeks if the trend misses the goal rate.

## 4 · Scratchpad plan → approval

Draft the plan as `plan.json` (schema: `references/plan-format.md`). At this stage ingredient
values can be generic (USDA / national database), but every row says where it came from. Every date is
counted from `cycle.start_date`, so enter a Monday now, the first one that leaves time for the first shop
and the first cook day; the athlete confirms it with the plan.
Design rules that come from real use:

- **Whole packs.** Size batch recipes so tins, bags and nets are used up (2 tins of beans, not
  1.4). Shopping is computed in packs with carry-over, so odd amounts show up as waste.
- **Balance batches per dish, not in total.** Cooked portions of *each* batch dish must cover the
  days it is eaten across the whole cycle. `mealplan.py check` simulates the freezer over several
  cycles and reports per-dish shortfalls and spares; fix the rotation or the cook days until there
  are no steady-state shortfalls.
- **Freezer reality.** If the athlete gave freezer space, set `meta.freezer_portions` and keep the
  peak under it (alternate cook days, or fewer batches per session).
- **Recipes someone can cook from.** Steps say what goes in, how hot, how long and how it looks when it
  is done; batch recipes end with how to divide, cool, store and reheat. How to write them, and how to
  plan a cook day with several pots: `references/plan-format.md` → "Writing recipes".
- **Protein per feeding:** ~0.3–0.4 g/kg with ≥ 2.5 g leucine where possible, spread over 4–6
  feedings; pre-sleep casein (or a slow plant blend) if they want it. On the general profile, 20–30 g
  at three or four meals is enough.
- **Pre-workout chain is timed from the session** (training days only): meal T−2.5–3 h, drink T−60,
  intra during, post-workout within ~2 h. Build a timing variant per session time the athlete uses.
- **Energy availability is part of the draft** for people who train. Copy `bmr.ffm_kg` and the
  per-day-type exercise kcal from `targets.py` into `meta.ffm_kg` / `meta.exercise_kcal` so the check
  covers the actual plan; a day with extra or no training can set its own `exercise_kcal`.
- **Shops open?** The shop for a cook day falls on the cook day. Where shops close on Sunday, set
  `shopping.batch_days_before: 1`; it then joins Saturday's shop in one list.
- **Supplements count toward totals.** Put food in `days`, and list supplements as
  `targets.micros.<key>.supplement` (daily average — a 400 µg tablet every third day is 133 µg).
- **Allergens are binding.** Tag every ingredient with `allergens` (and `may_contain` for trace
  warnings). `mealplan.py check` flags any ingredient that contains a listed allergen, any ingredient
  without allergen data while the athlete has allergies, and an `unknown` status. Every later change
  (swaps, substitutions, product hardening) must pass this check again.
- **Metric units**, local product names, and the athlete's own words for meals. Give every meal a clock
  time: the plan page sorts the day by it and shows what comes next.
- **Their language, all of it.** Titles, steps, notes, categories and shopping labels in the language
  the athlete uses with you, plus `meta.language`. English and German page labels are built in; for any
  other language put the translated labels into `meta.ui` (`render_pages.py` lists what is missing).

Run the check after every change:

```bash
python3 scripts/mealplan.py check plan.json
```

Present the scratchpad **inline in the chat** (not as an artifact yet) using the template in
`references/artifacts.md` → "Scratchpad": targets, a day-type table per meal (time, what, kcal, protein,
carbs, fat), the weekly rotation, the batch rhythm (eaten / cooked / spare per dish), the pre-workout chain,
supplements, micro status (only rows that are not "ok", plus the ones the athlete cares about;
show lower bounds as "≥" and say plainly when an upper limit could not be verified because of
missing values — fill those values in phase 5 rather than calling them fine),
estimated weekly cost, and open questions. Keep it scannable.

Then ask for approval (structured question or plain text): **Approve and build** / **Change something** /
**Show a full day in detail**. Loop until approved. When the athlete proposes a change, simulate it
(edit a copy of plan.json, run check) and show the before → after on the numbers it moves before
applying it. Nothing in phase 6 is built before an explicit approval. The one exception: the
athlete said up front not to wait for review ("just build it", a scheduled run) — then build, and
start the hand-over with what you assumed (phase 7).

## 5 · Harden the data

After approval, replace generic values with what the athlete will really buy — this is where the
plan stops being approximate. Follow `references/sourcing.md`:

- Label values (per 100 g/ml) for the actual products at their shops; composition databases
  (USDA FDC, BLS, CoFID, CIQUAL, NEVO…) for micros and amino acids the label lacks. Put the product
  and database id in `source`. If the athlete has receipts, photos or label text, those win.
- Allergens from the actual product label, including "may contain" statements — a different brand
  of the same food can differ (curry pastes with shrimp, stock powders with celery, oats with gluten).
- Pack size, price, store and link per ingredient (`shop`), shelf life for fresh items. While prices are
  missing, the pages say "at least" and count the missing ones; add your own rough weekly estimate to the
  hand-over and call it one.
- Research in parallel with subagents when the host has them and there are many products; tell them
  not to invent prices or URLs and to return "not found" instead.

Re-run the check. If anything moves materially (a day's kcal by > 5 %, a micro crosses a floor or
UL, weekly cost by > 15 %), tell the athlete what moved and why before building.

## 6 · Build the artifacts

Check that `cycle.start_date` is the Monday the athlete agreed to and still leaves time for the first shop
and the first cook day. Then generate everything from the same `plan.json`:

```bash
python3 scripts/build_workbook.py plan.json Meal_Plan_Macros.xlsx
python3 scripts/recalc.py Meal_Plan_Macros.xlsx              # 0 errors required; exit 3 = no LibreOffice (see Host capabilities)
python3 scripts/check_workbook.py plan.json Meal_Plan_Macros.xlsx   # workbook numbers vs engine (after recalc)
python3 scripts/render_pages.py plan.json pages/
```

1. **The plan page** (`pages/meal-plan.html`) — what the athlete uses every day, on the phone. One
   file with five tabs: *Today* (meals in order with the amounts to weigh, what to take out of the
   freezer tonight, supplements), *Week*, *Shop* (dated runs with tick boxes), *Cook* (one plan per
   cook day) and *Recipes* (scalable, with timers). Works offline.
2. **Meal-plan workbook** (`Meal_Plan_Macros.xlsx`) — for people who want to see or change the
   numbers. Sheets *Week summary · Micros · EAA · Ingredients · Mon … Sun*, blue inputs, all nutrients
   live formulas back to the Ingredients sheet. If the athlete keeps the plan in Google Sheets and a
   drive connector is present, offer to upload/replace it there.
3. **Handouts** (`pages/<recipe>.html`, `pages/cook-*.html`, `pages/shopping-list.html`) — the same
   views one by one, to print or to share with whoever cooks or shops.
4. `pages/shopping-list.md` — the shopping list as markdown. If the host has project docs, save it
   there; keep a dated changelog line in its header on later edits.

If the host can publish pages (an artifact or hosting tool), publish `meal-plan.html` as **one** page
and give the athlete that one link; publish handouts only when they ask. Follow any design or
publishing guidance that host requires; the page is already responsive, theme-aware and
self-contained. Otherwise deliver the files, `meal-plan.html` first. Ticks are stored in the browser
that opened the page; cross-device sync needs a host feature for shared state, if one exists.

## 7 · Verify and hand over

Before the final message:

- `recalc.py` reported 0 errors and `check_workbook.py` reported no mismatches (or, without
  LibreOffice, say the workbook was not recalculated here).
- `meal-plan.html` opened without console errors on a phone-sized screen (render a screenshot with
  Playwright if available), shows the right meals for the start date, and its day totals match the
  workbook.
- Shopping totals cover the cycle: check report has no "shopping:" warnings and no batch
  shortfalls.
- For high-stakes plans (competition prep, minors, medical conditions) have a fresh subagent, if the
  host has them, review plan.json against `references/nutrition.md` without seeing your reasoning;
  otherwise re-read plan.json against that reference yourself before handing over.

Hand over briefly, most useful thing first. If nobody approved a draft, begin with a short version of it:
what you assumed, what to confirm with a doctor or before cooking (allergy status `unknown`), the targets,
one example day and the week. Then, always:

1. The plan page and how to keep it on the phone: open the link or the file in the phone's browser and
   add it to the home screen. If a file preview only shows a notice about JavaScript, open the file in
   the browser instead. Ticks stay on that device.
2. What happens next, with dates: the first shop, the first cook day, the first day of the plan.
3. The two or three things only they can do (buy an iodine supplement, book a ferritin test).
4. The starting targets in one line, with the 2–3-week adjustment rule.
5. The workbook and handouts, one line each. Keep `plan.json` with the deliverables (Project doc or
   file) — every later change starts from it; tell them to send it along when they want something changed.

## Later changes

The athlete will tweak the plan for weeks (swap a protein source, resize a batch, move a session).
Edit `plan.json`, re-run `check`, show what moved, then regenerate the plan page, the workbook and the
handouts the change touches, and republish to the same page URLs if the host published them. Keep
`meta.id`, `cycle.start_date` and recipe keys as they are, so the athlete's ticks survive. Never patch
numbers by hand in one output — the outputs would drift apart.

## Safety

- **Allergies:** a listed allergen never appears in a recipe, product or substitution; when status is
  `unknown`, every output says so prominently and asks the athlete to confirm before use (the page
  renderers, the shopping markdown and the workbook add this banner from `meta.allergies` themselves). Labels
  change — tell the athlete to check the pack each time they buy.

- Not a substitute for a dietitian or doctor; say so once, plainly, when health conditions,
  medication, pregnancy or competition weight-making come up, and keep helping within that.
- **Who the calculator covers:** adults, not pregnant or breastfeeding. `targets.py` returns
  `supported: false` (exit code 2) for under-18s, pregnancy and breastfeeding — then do **not**
  produce calorie or nutrient targets from it; say why, offer food-first structure without numbers
  (regular meals, protein at each, carbs around training, no stimulant pre-workouts for minors, no
  weight-class cutting), and recommend a sports dietitian and their doctor. If you build pages for
  such a plan, set `meta.show_numbers: false` (no calories, macros or nutrition panels anywhere on
  the pages) and don't deliver the workbook. From 19 up, the reference values are those of the D-A-CH age
  band (19–<25, 25–<51, 51–<65, 65+). At 18 the result says `population: "approximate"` with a note: carry
  it into the scratchpad and check the age-dependent values. Ask age as a band in the safety screen, then
  the exact age.
- **Weight loss from 65:** below a BMI of 30 advise against it, because it costs muscle and strength, and
  offer a stable weight with enough protein and strength training. From BMI 30 only for a health reason,
  slowly, with exercise and after talking to their doctor. `targets.py` adds this as a note.
- **Signs of disordered eating** (fear of foods, compensatory exercise, rapid loss, a stated
  history): stop giving calorie numbers, targets or deficit plans; offer structure without numbers
  (pages only with `meta.show_numbers: false`, no workbook) and point to professional support.
- **Low energy availability** (people who train): energy availability is intake **minus planned exercise
  expenditure**, per kg fat-free mass — not total intake per kg. `targets.py` and `mealplan.py check` compute it when
  a body-fat estimate exists (`meta.ffm_kg`, `meta.exercise_kcal`); without one, say it could not be
  checked and ask for a rough estimate before setting a deficit for a heavily training athlete. Below
  ~30 kcal/kg FFM: revise the plan (smaller deficit, more on training days) and screen for REDs
  signs (menstrual changes, low libido, recurrent injury or illness, fatigue, stalled performance).
  These are screening reference points, not diagnostic cut-offs — symptoms outrank the number.
- **Drug-tested athletes:** only batch-tested supplements (Kölner Liste, Informed Sport, NSF
  Certified for Sport); flag anything else.
- **Leftovers:** batch recipes always say how to cool, store and reheat them; rice is cooled within an
  hour and never left standing warm.
- **Conditions:** kidney disease → no high-protein plan without their doctor; hypertension →
  caffeine and salt protocols need sign-off, keep salt at or below 6 g a day; on blood-pressure or nitrate
  medication → no citrulline/nitrate/PDE-5 stacking advice. Respect upper limits including supplements.
- **Medication and weight loss:** blood pressure and blood sugar fall with weight, so a dose that fits today
  can become too strong. On blood-pressure tablets: tell the practice about the plan, watch for dizziness;
  with kidney disease or tablets that raise potassium (ACE inhibitors, sartans, spironolactone) ask before
  a plan rich in potassium, and no potassium salt as a salt substitute. On insulin, sulfonylureas or other
  diabetes medication: their doctor first, before any deficit or change in carbs. Never suggest changing a
  dose yourself.
