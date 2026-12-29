# athlete-meal-plan

A skill that turns a conversation into a complete, cookable meal plan, mainly for bodybuilding and
other sports, and just as well for people who do not train. You answer a few questions, approve a
draft, and get a set of outputs that are all generated from one data file:

- **one page for your phone** (`meal-plan.html`) that works offline and has everything in five tabs:
  today's meals with the amounts to weigh, the week, the shopping list, cook days and recipes
- a formula-driven **Excel workbook** if you want to see or change the numbers (week summary,
  micronutrients, essential amino acids, ingredient database, one sheet per day)
- **handouts** to print or share: every recipe, every cook day and the shopping list as single pages

## Using it

1. Ask for what you want: "Make me a meal plan for a cut, I lift 4 times a week", or "I don't do any
   sport and want to lose 5 kg".
2. Pick how much you want to be asked: **Quick start**, **Standard**, or your own depth per topic.
   Allergies and health questions always come first.
3. Read the draft in the chat and say what to change, as often as you like. Nothing is built before
   you approve it.
4. Open `meal-plan.html` in your phone's browser and add it to the home screen. Tick meals, shopping
   and cooking steps as you go; the ticks stay on that device.
5. Weigh yourself most mornings. After 2–3 weeks, come back with your weekly averages and
   `plan.json`, and the plan is adjusted.

The pages speak English and German; the assistant can add other languages.

The skill grew out of a real vegetarian lean-gain plan built over several weeks with Claude, and encodes
the lessons from that: per-dish batch balancing, freezer limits, supplements counted toward
nutrient totals, label values over generic database values, and one source of truth so the
spreadsheet, shopping list and recipes never drift apart.

## How it works

| Phase | What happens |
|---|---|
| 1 · Gather | Reads what is already known (memory, project docs, earlier artifacts, an existing workbook) and turns it into defaults to confirm. |
| 2 · Interview | One opening question: quick start, standard, or choose per topic. The last one sets the depth (skip, quick, standard, deep dive) of seven topics: goal, body composition, training and lifestyle, preferences and restrictions, cooking, the pre-workout process, sourcing and shopping. A short safety screen always runs. |
| 3 · Targets | `targets.py` computes BMR, maintenance for training and rest days, goal adjustment, protein/carbs/fat per day type, and three levels per micronutrient: floor (D-A-CH reference for sex and age), athlete aim, and EFSA upper limit. |
| 4 · Scratchpad | A draft plan is checked by `mealplan.py` (targets, micros, batch inventory, cost) and shown in the chat for approval. Changes are simulated and shown as before → after. |
| 5 · Harden | Generic values are replaced with label values, pack sizes and prices for the products the athlete actually buys. |
| 6 · Build | The workbook and HTML pages are generated from `plan.json`. |
| 7 · Verify | Formula recalculation with zero errors, workbook numbers cross-checked against the engine, pages rendered without errors. |

## Repository layout

```
SKILL.md                      instructions the assistant follows (phases, rules, safety)
scripts/
  targets.py                  energy, macro and micronutrient targets from interview answers
  mealplan.py                 core engine: nutrients, amino-acid scores, batch inventory, shopping, checks
  energy.py                   energy availability (intake − exercise per kg fat-free mass)
  build_workbook.py           Excel workbook with live formulas (openpyxl)
  render_pages.py             the plan page, handouts (recipes, cook days, shopping list), shopping list as markdown
  recalc.py                   recalculate the workbook with headless LibreOffice and list formula errors
  check_workbook.py           cross-check a recalculated workbook against the engine
assets/
  page.html                   template of every page (today, week, shop, cook, recipes)
  ui.json                     the words on the pages, English and German
  example_plan.json           complete worked example plan
references/
  interview.md                question bank per topic and depth
  nutrition.md                formulas, reference values, pre-workout evidence and doses, sources
  plan-format.md              plan.json schema
  sourcing.md                 finding label values, packs and prices (with notes for Germany)
  artifacts.md                output specs and the scratchpad template
docs/specs/                   design decisions (not part of the installed skill)
evals/                        model-level test cases in the `claude plugin eval` layout
tests/                        script regression tests (python3 -m unittest discover tests)
requirements.txt              Python dependencies
```

## Running the scripts directly

Requires Python 3.10+ and `openpyxl` (`pip install -r requirements.txt`). Optional:
LibreOffice for recalculating and error-checking the workbook, Playwright for page screenshots.

```bash
# targets from an interview profile (fields are listed in the script's docstring)
python3 scripts/targets.py profile.json targets.json

# check a plan: day totals vs targets, micronutrients, batch balance, cost, flags
python3 scripts/mealplan.py check assets/example_plan.json

# build the workbook and the pages (open pages/meal-plan.html)
python3 scripts/build_workbook.py assets/example_plan.json Meal_Plan_Macros.xlsx
python3 scripts/recalc.py Meal_Plan_Macros.xlsx
python3 scripts/check_workbook.py assets/example_plan.json Meal_Plan_Macros.xlsx
python3 scripts/render_pages.py assets/example_plan.json pages/
```

The engine simulates several cooking cycles, so it reports per-dish shortfalls and spares, peak
freezer use, alternating pack purchases ("2 bags one cycle, 1 the next"), and both the first-cycle
cost at the till and the pro-rated weekly cost.

## Installing as a skill

The skill is the whole folder — `SKILL.md` alone is not enough, because the instructions call the
scripts, templates and references next to it. Everything it needs is in this repository; it does not
depend on any private project, connector or other skill.

**Claude Code**

```bash
git clone https://github.com/MechTee/meal-plan-skill ~/.claude/skills/athlete-meal-plan
pip install -r ~/.claude/skills/athlete-meal-plan/requirements.txt
```

(or clone into `.claude/skills/athlete-meal-plan` inside a project to scope it to that project).

**Claude apps (upload a skill)**

1. Open [Releases](https://github.com/MechTee/meal-plan-skill/releases) and choose a version.
2. Download **`athlete-meal-plan.zip`** under **Assets** (not GitHub's automatic **Source code (zip)**).
3. Upload that ZIP in the app's skill settings.

The release ZIP contains a single `athlete-meal-plan/` folder with the skill, scripts, templates,
references, Python requirements and regression tests. For a Claude Code install without Git,
extract it into `~/.claude/skills/` (or a project's `.claude/skills/`) and install its requirements
as shown above.

**ChatGPT Work (personal skill import)**

Use a ChatGPT Work environment that offers `@skill-creator` and personal skills. OpenAI
documents standalone skills in the ChatGPT desktop app; this is not a universal ZIP-upload
installation method for every ChatGPT app or workspace. See
[OpenAI's skill documentation](https://learn.chatgpt.com/docs/build-skills).

1. Download `athlete-meal-plan.zip` from [Releases](https://github.com/MechTee/meal-plan-skill/releases),
   or build it using the command below.
2. Start a **Work** conversation, attach the complete ZIP, and send:

   ```text
   @skill-creator Install the attached athlete-meal-plan.zip as a personal skill named
   athlete-meal-plan. Preserve its instructions and keep the bundled scripts, assets,
   references and requirements.txt together. Check that Python 3.10+ and the dependencies
   in requirements.txt are available in the execution environment.
   ```

3. Wait for confirmation that installation succeeded. Start a new Work conversation and use
   the `@` menu to select the installed `athlete-meal-plan` skill when asking for a meal plan.

Attaching the ZIP to an ordinary chat does not by itself install a reusable skill. The import
uses the same complete ZIP as Claude; distributing it through ChatGPT's Plugin Directory
would require separate plugin packaging and publication.

**Build a ZIP yourself** (also works before the first release is published)

```bash
git clone https://github.com/MechTee/meal-plan-skill athlete-meal-plan
cd athlete-meal-plan
git archive --format=zip --prefix=athlete-meal-plan/ -o ../athlete-meal-plan.zip HEAD \
  SKILL.md README.md requirements.txt scripts assets references tests evals
```

Install the resulting `athlete-meal-plan.zip` using the instructions for your app above.

**Host differences.** The skill checks what the session can do and falls back when a tool is
missing: structured questions → numbered questions in chat; LibreOffice recalculation → workbook
delivered unrecalculated (it computes on open) with the numbers verified by the engine instead;
file or page publishing tools → files written to an `outputs/` folder; subagents → sequential
research.

**Check an install:** `python3 -m unittest discover tests` runs the script regression tests.

## Release packaging

The **Package skill** GitHub Actions workflow builds the ZIP and runs the regression tests from
the extracted package, with the page tests in Chromium, on pull requests, pushes to `main`, manual
workflow runs and published releases. Each successful run keeps the tested ZIP in its
**skill-package** workflow artifact; extract that artifact download once to get the installable
`athlete-meal-plan.zip` inside.

To publish a downloadable version, create and publish a GitHub release with a tag that includes
this workflow (after it has been merged). Stable releases and prereleases both trigger packaging
from the tagged commit. Once the workflow succeeds, `athlete-meal-plan.zip` appears in that
release's **Assets**. Re-running the release workflow replaces the asset with the same name.
Manual workflow runs only build and test; they do not publish a release.

## Notes and limits

- Targets are starting estimates. The plan tells the athlete to adjust calories from the 7-day
  average weight after 2–3 weeks.
- `example_plan.json` uses generic composition values for illustration; it is not a verified plan, and
  its check report has open flags on purpose (freezer space, day totals).
- Ticks are stored in the browser that opened the page. They do not sync between devices, and some
  file previews do not run the page at all: open it in the browser itself.
- The workbook is in English only.
- Reference values reflect D-A-CH and EFSA tables as known in 2026. The skill is told to confirm
  values it is unsure of against the current tables.
- Not a substitute for a dietitian or doctor. The skill has explicit rules for minors, signs of
  disordered eating, low energy availability, drug-tested athletes and medical conditions.
