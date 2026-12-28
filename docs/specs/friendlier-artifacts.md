# Friendlier artifacts

Status: decided 2026-12-28 (one-page app, one opening question, general profile, English + German labels).

## Goal

Someone who follows a plan can answer these on a phone, with one hand, offline, within one screen:
what do I eat now, what do I weigh, what do I buy next, what do I cook next.

## Problems this fixes (reproduced on `assets/example_plan.json`)

- No page says what to eat today; the daily schedule exists only in the workbook. 14 pages, no links between them.
- Shopping list on a 390 px phone: 10,681 px long, text columns down to 41 px, first item at 689 of 844 px.
- The list reopens on the cycle of the last tick, so after one cycle it says "No runs to show"; the same happens
  between the last run of a cycle and the next stock-up. A run you are a day late for disappears.
- Recipes select "1 portion" while the amounts are for the whole batch; old ticks never clear; "Clear ticks"
  orphans a running timer and a reload loses it.
- Cook-day pages say "follow its own page" without a link and compare a whole session with one meal's protein target.
- `[hidden]` sections still show (empty Prep / Notes headings).
- Every page waits for Google Fonts before its first paint.
- People who are not lifters: no profile, and protein per kg body weight ignores body fat.

## Scope

1. `meal-plan.html`: one self-contained page with Today, Week, Shop, Cook, Recipes. The single recipe, cook-day and
   shopping pages stay as handouts, built from the same template (`assets/page.html`).
2. Labels in `assets/ui.json` (English, German). `meta.language` picks one, `meta.ui` overrides or adds a language.
3. Interview opens with one question: Quick start, Standard, or Choose per topic.
4. `sport_focus: "general"` and a protein cap per kg fat-free mass. `targets.py` writes the profile into
   `targets.sport_focus`, so the check and the pages leave out what only concerns athletes.
5. Workbook: meals in time order, ingredient names follow the ID, ID dropdown, printable sheets. Same sheets and columns.
6. Runs that fall on one day are one shopping list on the page; `shopping.batch_days_before` moves the cook-day shop
   ahead where shops are closed on Sunday.

## Non-goals

- Weight log, accounts, sync between devices, push notifications.
- Translating the workbook.
- New runtime or Python dependencies.
- Changing the example plan's numbers: tests use its open flags as fixtures.

## Acceptance checks

- Today shows the right day for any date, including week overrides and later cycles.
- At 320 px no view scrolls sideways and no text column is narrower than 120 px.
- The first shopping item is on the first screen of a 390 × 844 phone.
- No page makes a network request.
- Upcoming runs cross the cycle boundary; an unfinished run stays visible for some days.
- Ticks older than 12 hours are gone on recipe and cook-day pages; timers survive a reload.
- A page left open moves on by itself: next meal, midnight, expired ticks, changes made in another tab.
- With prices missing, no cost is shown as if it were complete.
- English and German have the same label keys and placeholders; a missing label in another language falls back to
  English and is reported.
- Plan strings never become markup (browser probe with a hostile plan).
- Lean athletes keep their protein targets.
