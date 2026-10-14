# Stress Testing Platform — how it works, and how to get the workbook's answers

A briefing for a supervisor or reviewer. It covers what the system is, how a
number gets from the workbook to the screen, how to set the assumptions so the
platform reproduces the workbook's own results, and what will still differ and
why.

---

## 1. What the system is

The Bank of Tanzania's stress-testing model is a large Excel workbook
(`ST_Model.xlsm`) — sixteen sheets of linked formulas that take a reporting
round's balance-sheet and credit data and compute what happens to each bank's
capital, liquidity and rating under four credit shocks, two interest-rate
shocks, three FX shocks, an income shock, a liquidity run and an interbank
contagion test.

This platform is that workbook rebuilt as a web application:

- a **PostgreSQL** database holding the round's data and assumptions,
- a **Flask** API (23 endpoints) that runs the calculations, and
- a **React** dashboard (12 tabs) that displays them.

It exists because the workbook, while authoritative, is hard to audit, can only
hold one round at a time, and contains defects that are hard to see in a grid of
formulas. The platform reproduces the workbook's calculations sheet by sheet,
proves the reproduction against the workbook's own cells, and *documents* every
place it deliberately departs from the file.

---

## 2. How a number gets from the workbook to the screen

```
ST_Model.xlsm
   │  load_data_sheet.py     reads the Data sheet: 380 line items × 64 entities
   │  seed_assumptions.py    reads Assumptions S: 134 assumptions
   │  seed_ratings_policy.py reads the CAEL/Core-FSI table: 22 ratios
   │  load_credit_risk_baseline.py
   ▼
PostgreSQL  (per reporting round — currently "2024 round", 2024-03-30)
   │  app.py load_wide()     pivots one round into a grid:
   │                         rows = line items, columns = 64 reporting entities
   ▼
9 engine modules — one per workbook sheet
   model_shocks.py     Credit Risk (PART C)       model_contagion.py  Contagion (PART H)
   model_ir.py         Interest Rate Risk (PART D) model_scenario.py  MF Scenario (PART I)
   model_fx.py         FX Risk (PART E)            model_ratios.py    Ratios (PART J)
   model_income.py     Income Risk (PART F)        model_reports.py   Reports (PART K)
   model_liquidity.py  Liquidity Risk (PART G)
   │  each is a pure function of (data grid, assumptions) — no hidden state
   ▼
Flask API → React dashboard
```

Every engine carries the workbook's own row numbers through to the API, so a
figure on screen can be traced straight back to the cell it came from. That is
what makes the verification below possible.

---

## 3. The one thing to understand before any number: two modes

The platform runs in one of two modes for each round, controlled by ordinary
assumptions you can edit and save.

| | **Corrected mode** (the default) | **Sheet mode** |
|---|---|---|
| What it does | The workbook's calculations, with its documented defects corrected | The workbook's calculations exactly as the file computes them, defects and all |
| Use it for | Reporting — the numbers the Bank should actually read | Verification — proving the rebuild reproduces the file |
| Set by | all `sheet_*` switches = 0, Capital basis = Tier 1 & 2, Shock 4 synthetic = 1 | the reverse (see §5) |

**State clearly which mode produced any figure you present.** The two differ on
every capital ratio, because the workbook reads Tier 1 for its capital while the
platform's corrected mode follows the `Assumptions S!C9` setting of Tier 1 & 2.

---

## 4. How the platform is proven against the workbook

Three scripts, all read-only, run from the project root:

```bash
cd "C:\Users\user\Desktop\stress testing platform"
C:\Users\user\anaconda3\python.exe verification/verify_round.py         --round 2024-03-30
C:\Users\user\anaconda3\python.exe verification/verify_ratings_logic.py --round 2024-03-30
C:\Users\user\anaconda3\python.exe verification/verify_reports.py       --round 2024-03-30
```

`verify_round.py` is the acceptance test. It reads the workbook's own cached
cell values, runs all nine engines, and compares **cell by cell** — the engine's
row number is the sheet's row, the payload key is the sheet's column, and two
cells are equal when the difference is within `1e-6` relative.

What it prints, and what it means:

- `VERDICT: no unexplained differences.` — every single difference from the
  workbook is attributable to a documented decision, named in the output with
  the workbook's own cell and the reason. (Currently 0 unexplained, confirmed
  without the display cap.)
- Any `UNEXPLAINED` line — a cell that differs and is *not* covered by a
  documented reason. This is what the test exists to catch; it is a hard fail.

The verdict is deliberately **not** "the numbers are identical". Matching the
workbook cell for cell would mean reproducing bugs the Bank has been told about.
The claim is stronger and more useful: *every difference is known, named and
justified.*

The companion scripts prove the parts `verify_round` has to excuse:
`verify_ratings_logic.py` feeds the workbook's own cached ratios through the
platform's rating engine and reproduces every cached grade and PD (1280 grades,
1253 PDs, 707 grouped rows); `verify_reports.py` traces the Reports tables back
to their source cells.

---

## 5. How to set the assumptions so the results match the workbook

Seven switches on the **Assumptions** tab, then one setting on
**Ratings & PDs**. All are ordinary editable assumptions; nothing needs a
developer.

| Tab section | Field | Set to | What it changes |
|---|---|---|---|
| Capital Assumptions | Capital basis | **0 — Tier 1** | The sheets read `Data!G75` (Tier 1). The platform's default tests Tier 1 & 2 |
| Reporting — Part-Period Factor | sheet_period_factor | **1** | Use the sheets' own factor `Data!$P$1` = 16 instead of the round's real 6 months |
| Interest Rate Risk — Shared | sheet_parallel_shift | **1** | Use the sheet's own F16:F21 shift cells instead of Assumptions S for every bucket |
| Interest Rate Risk — Shared | sheet_last_liability_row | **1** | Read the ">3 yrs" bucket from the sheet's empty neighbour row |
| FX Risk — Scenario Selection | sheet_fx_pairing | **1** | Pair the FX positions one row out, as the sheet's ranges do |
| Liquidity Risk | sheet_liquidity_columns | **1** | Read six banks from the next bank's columns, as the sheet does |
| Shock 4 — Large Exposures | shock4_synthetic_exposures | **0** | Leave Shock 4 blank, as the sheet does, instead of assuming the agreed exposures |

Then on **Ratings & PDs**: set **Regime = BOT CAEL**, matching the workbook's
own `Assumptions S!C296`. Leave the thresholds, the CAEL/Core-FSI weights and
the PD scale as seeded — those were read from `Assumptions S` rows 296–334 and
are what the workbook's grades were computed with.

Save, and every tab recomputes live.

### What that gets you

| Block (MF Scenario rows) | Default (corrected) | Sheet mode |
|---|---|---|
| Ratios (290–316) | 383 match / 898 differ | **938 / 343** |
| Grades (334–360) | 1172 / 108 | **1272 / 8** |
| Probabilities of default (375–401) | 1099 / 97 | **1187 / 9** |

In sheet mode, **99.4% of grades and 99.2% of PDs are identical to the
workbook**, cell for cell.

### The small residue, and why it is not a defect

Every remaining difference is preceded by a different *ratio*, never by a
different rating calculation. Two causes, both documented and both deliberate:

- **Peer-group aggregate columns** (`FROM 11 TO 30`, `FROM 31 TO 52`) — five of
  the eight. The platform computes each aggregate as the consistent sum of its
  members; the sheets use hand-maintained lists that do not reconcile
  (`BOT_QUESTIONS` **A7**). This is why the acceptance test excludes aggregate
  columns from its verdict.
- **Three individual banks** — KCBL, MWALIMU and TIBD — whose ratios sit on rows
  the platform corrects: KCBL reads a neighbouring bank's figures in the
  workbook (**B11**), and MWALIMU's core-deposit ratio is built on the
  core-deposit row the platform fixes under **B19** (its row-183 figure is 84.20
  on the platform against 70.52 in the file).

**There are switches for the workbook's conventions but none for its defects.**
B1, B9, B11, B12, B14, B17, B18 and B19 are bugs the platform was asked to
correct, so a 100% cell-for-cell match with the shipped file is not reachable by
settings alone — by design, not by omission.

### To go back to reporting mode

Set the six `sheet_*` switches back to 0, Capital basis back to **1 — Tier 1 &
2**, and Shock 4 synthetic back to **1**.

---

## 6. What to tell the supervisor about differences

The workbook and the platform disagree in two kinds of place, and the
distinction is the whole point of the project:

1. **Decisions the Bank must make** (`BOT_QUESTIONS` Part A, A1–A8). The
   workbook contradicts itself — its own assumption says test against Tier 1 &
   2, its formulas all read Tier 1. The platform takes a provisional position,
   makes it a visible setting, and lists the question. Each one is a one-line
   change to reverse once the Bank rules. **These change published numbers.**
2. **Defects in the workbook** (`BOT_QUESTIONS` Part B, B1–B20) — a formula
   pointing at the wrong cells, four banks' shocks reading the wrong rows, a
   liquidity test running another bank's balance sheet. The platform computes
   the correct value and says so, per cell. Part C lists five data gaps
   (C1–C5) where the file simply has no data.

None of these were guessed at. Each entry says what the workbook does, what the
platform does instead, and what is needed from the Bank.

---

## 7. Limitations to disclose up front

Stating these first is better than being asked:

- **One round is loaded.** The API's default round (2023-03-31) was never
  loaded, so requests must name `?round=2024-03-30`. The UI does this
  automatically.
- **Six legacy endpoints do not work** on the current database:
  `/api/credit-risk-shocks`, `/api/credit-risk-stress-test`, and
  `/api/data/npl-by-sector`, `/api/data/fx-position`,
  `/api/data/largest-exposures`, `/api/data/table-a1-official`. The first two
  read `credit_risk_shock_base`, which is empty; the last four read tables
  (`npl_by_sector`, `fx_net_position`, `largest_exposures_top5`,
  `table_a1_official`) that only the `datapipeline.ipynb` notebook creates and
  that were never built here. Two more — `/api/data/raw` and
  `/api/institutions` — return empty lists for the same reason. These are a
  legacy supervisory-return view, not the model: **every endpoint the dashboard
  uses works.**
- **The production build is not wired up.** `npm run build` succeeds, but the
  built app is served on a port the API's CORS list does not allow, and the API
  address is baked into the bundle as `127.0.0.1:5000`. Only the dev-server flow
  (`serve.cmd`) works today.
- **`serve.cmd` pins an interpreter path that does not exist on this machine**
  (`C:\Users\witty\...`); use `C:\Users\user\anaconda3\python.exe`.
- **The project is not under version control**, and there is no
  `requirements.txt` or schema file, so it cannot be rebuilt from the repository
  alone.
- **Known open engine issues**: the Contagion tab's "Lowest Capital/RWA/CAR"
  block currently reproduces the pre-shock figures instead of applying the
  largest single loss.
- **The verification harness has a reporting quirk**: when it fails, its verdict
  line caps the examples it lists at 12 per sheet, so the stated count
  understates the true number. The pass/fail itself is unaffected.

---

## 8. A five-minute demonstration

1. Open `serve.cmd` (or start the API and `npm run dev`), open
   `http://localhost:5173`.
2. **Overview** — the headline: system capital ratio before and after every
   shock, how many banks fall below the minimum, the capital shortfall.
3. **Credit Risk** — pick a bank, show Shock 1's chain, note the "assumptions
   used" block so every figure is traceable to an assumption.
4. **Assumptions** — show that the switches in §5 are ordinary editable
   settings: *"the model's judgement calls are visible and changeable, not
   buried in formulas."*
5. **Ratings & PDs** — show the CAEL grades and PDs per bank, and the regime
   selector.
6. **Reports** — the presentation tables, live from the same engines.
7. Then run the acceptance test in front of them:

   ```
   python verification/verify_round.py --round 2024-03-30
   ```

   and read the verdict: every difference from the workbook is named and
   attributed to a documented decision.

The strongest thing to say about the system is not that it matches the workbook
— it is that **the platform can tell you, cell by cell, exactly where and why it
does not**, and that the workbook cannot.
