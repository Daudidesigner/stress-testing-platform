# Questions for BoT — stress testing model

Prepared while rebuilding the model's Stress Testing workbook (`ST_Model.xlsm`)
as the web platform. Everything below was found by reading the workbook's own
formulas and comparing them against what it computes.

Each item says **what the workbook does**, **what the platform does instead**
(where they differ), and **what we need from the Bank**.

---

## Part A — Decisions the Bank needs to make

These change published numbers. The platform has taken a provisional position
on each so work could continue; every one is a one-line change to reverse.

### A1. Should the capital ratio be tested against Tier 1, or Tier 1 & 2?

**The workbook contradicts itself.**
- The Interest Rate Risk sheet (`row 48`), the Credit Risk sheet (`row 57`),
  the FX Risk sheet (`row 27`) and the Income Risk sheet (`row 22`) all read
  `Data!G75`, which is **"Tier 1 (Core capital)"**.
- But `Assumptions S!C9` is set to **"Tier 1&2"**, and its own label reads
  "Run Tests against Tier 1 or Tier 1&2 Capital".

So the assumption says test against Tier 1 & 2, and the sheets test against
Tier 1 only.

**Platform:** makes the switch real. The basis is its own per-round assumption
(`capital_basis_tier1_and_2`, seeded from this very cell, C9, and editable on
the Assumptions tab): set to **Tier 1 & 2** the platform follows the
assumption; set to **Tier 1** it reads `Data!G75` exactly as the sheet's
formulas do — verified cell-for-cell (NMB's "Capital post Minimum Prov calc",
Shock 1: sheet 2,781.0171, platform Tier 1 2,781.0171, Tier 1 & 2 2,791.6029).
**Effect:** changes every CAR in both tests. For NMB, baseline CAR is 23.18%
under Tier 1&2 against 23.09% under Tier 1; the gap is larger for some banks.

> **Q1: Which basis should apply?** If Tier 1 & 2, all four sheets need their
> capital reference changed from row 75 to row 74. Either ruling can be
> applied on the platform today; the sheet is the side that has to change.

### A2. The period factor in the interest rate formulas

Every direct-impact row is written as:

```
gap × shift% × bucket weight × Data!$P$1 / 12
```

`Data!$P$1` is **16** — but it is not a period. Data sheet row 1 is a helper row
of column numbers (G1 = 7, H1 = 8 … P1 = 16). The Data sheet's actual reporting
period is in **`Data!D2` = 6**, labelled `C2 = "Month count is"`.

The clearest evidence of what was intended is a neighbouring cell. The bucket
weights are:

```
L18 = IF(Data!P1 <= 6, 0, 4/12)
```

— a test that only makes sense if that cell holds the month count. With 16 it
always fails; with 6 it correctly zeroes the 6–12 month bucket in a six-month
period.

**Affects three sheets:** Interest Rate Risk (624 cells), Income Risk (365),
MF Scenario (313).

**Effect:** the direct net interest income impact is overstated by a factor of
about **2.7×** (16/12 instead of 6/12).

**Platform:** uses the round's real month count by default, and makes the
sheet's own factor a per-round setting (`sheet_period_factor`): set to 1 the
platform multiplies by 16 exactly as the sheet does, which — with the other
settings below — reproduces the Interest Rate Risk sheet cell for cell.

> **Q2: Was `Data!$P$1` meant to be the reporting period?** If so, the three
> sheets should read `Data!$D$2` and the workbook recalculated.

### A3. Is the "parallel shift" meant to be parallel?

- `Assumptions S` rows 155–160 set the parallel shift to **14.33 for every
  bucket** (each row is `=E155`), which is what makes a shift parallel.
- The Interest Rate Risk sheet instead links only the first bucket
  (`F16 = 'Assumptions S'!E155`) and **hardcodes 5.74 for the other five**.

**Platform:** follows the assumptions sheet — 14.33 across all buckets by
default. The sheet's own five literals are read at load time into
`ir_sheet_shift_*`, and the per-round setting `sheet_parallel_shift` switches
the engine onto them — so the sheet's exact wiring (one linked bucket, five
hardcoded) can be reproduced on demand.
**Effect:** materially changes the direct impact for every bucket except <3m.

> **Q3: Is the parallel shift 14.33 for all buckets, or 14.33 and 5.74?**
> The two sheets disagree.

### A4. When a risk sheet and `Assumptions S` disagree, which governs?

This is the general version of Q2 and Q3, and it also settles the 3% question
at A6. If the Bank can state the rule, several of these close at once.

> **Q4: Which source is authoritative — the assumptions sheet, or the
> formulas on the individual risk sheets?**

### A5. Should the bond revaluation be included?

`Assumptions S!C162` — "Include revaluation of bonds in total impacts?" — is set
to **"No"**. Every row of Section B tests it, so the whole mark-to-market
section evaluates to zero and the "capital after repricing" rows read **0**
rather than capital.

The bond volumes *are* reported (32 of 61 columns have them), so this looks like
a deliberate switch rather than missing data.

**Platform:** reproduces as-is (section off), with a note on screen saying so.

> **Q5: Is the bond section meant to be off?** Turning it on is a single
> assumption change on the Assumptions tab.

### A6. Pass-loan provisioning — 3% or blank?

A ruling was recorded that pass-loan provisioning is **3%**, because
`CREDIT_RISK.xlsx` row 11 carried 3% where `ASSUMPTIONS.xlsx` row 102 was blank.

`ST_Model.xlsm` leaves that cell **blank in both places**, so the ruling has no
remaining basis.

**Platform:** follows the workbook — blank, which Excel treats as 0%.
**Reversal:** one entry in `seed_assumptions.py`.

> **Q6: Does the 3% still stand, or should the blank (0%) govern?**

### A7. The aggregate columns

The Credit Risk and Interest Rate Risk sheets build `DOMESTIC`, `FOREIGN`,
`EAC`, `GOV` and `ALL` by summing member banks with **member lists that change
from row to row**. For example, on the Credit Risk sheet `DOMESTIC` includes
EXIM at row 57 but omits it from row 58 downwards, and `FOREIGN` omits FINCA
altogether.

The Data sheet's own aggregate columns are exact, consistent sums of the
members the sheet's own classification row assigns.

**Platform:** uses the Data sheet's aggregates (consistent sums).

> **Q7: Is it acceptable for the platform to compute aggregates consistently,
> rather than reproduce the row-by-row lists?** Reproducing them would mean
> copying three known omissions into the platform.

Two smaller inconsistencies are recorded with this one: on MF Scenario the
TMRC column carries no group tag, so it falls outside the sheet's own `ALL`
column (the platform's member sums include it); and the "No. of banks ranked"
rows count `G:BN` — including GOV and the two columns marked "do not use" —
while the rated range on those same rows is only the bank columns. Both are
aggregate-only, so the platform's figures (consistent sums over the tagged
columns, counts over the bank columns) never decide a comparison; see
BOT_QUESTIONS B19/B20 for where they surface.

### A8. Which figure is "the" result for each shock?

Each Interest Rate Risk shock has five candidate CAR rows — Section A (direct),
Section B (bonds), Section C (combined direct), Part 2 (indirect), and Part 3
(direct + indirect).

**Platform:** treats **Part 3** as the headline (row 172 for Shock 1, row 261
for Shock 2), and shows the rest as supporting lines.

> **Q8: Is Part 3 the headline the Bank reports?**

---

## Part B — Defects in the workbook

These are internally inconsistent — the sheet disagrees with itself or with the
Data sheet. They need fixing in Excel; the platform does not reproduce them,
except where an entry says otherwise.

### B1. Four banks' Shock 3 formulas point at the wrong cells

On the Credit Risk sheet, rows 181–187 of **KCBL, CHINAC, TCB and HAKIKA**
reference `Data!XX198`–`204` — cells that are empty — instead of the
performing-loan subtraction `=XX168-XX194` used by all 59 other columns.

**Effect:** Shock 3 understates these four. For KCBL the sheet reports new NPLs
of **39.18**; the correct figure is **55.35**.
**Platform:** computes them correctly.

### B2. "FROM 31 TO 52" counts MAENDELEO twice

That peer group's SUM lists `AW` (MAENDELEO) twice, on **89 rows** of the Credit
Risk sheet. The group is overstated by MAENDELEO's value.

### B3. The ">3 yrs" liability bucket reads an empty row

The Interest Rate Risk sheet reads `Data!G265` for the ">3 yrs" liability
bucket. The bucket is at `Data!G264`; 265 is empty, so that bucket is always
zero.

**Effect:** misstates "Total Interest Sensitive Tz Liabilities" and the >3yr
gap. It does *not* affect the headline CAR, because that bucket's weight is 0.
**Platform:** reads row 264 by default; the per-round setting
`sheet_last_liability_row` switches it to the sheet's empty neighbour row so
the sheet's own figures can be reproduced.

### B4. The bond volume cross-check does not reconcile

Interest Rate Risk row 115 is labelled **"Check (should equal 0)"** and computes
`bond volumes − Data!G8` (Government Bonds). For NMB it returns **−2,449.32**,
because NMB's bond volumes are zero while its Government Bonds line is 2,449.32.

This is visible in the workbook today.
**Platform:** reproduces the check so the discrepancy is visible.

> **Q9: Is `Data!G8` the right comparator for that check?**

### B5. The top-up rows under the bond section are meaningless zeros

Because the capital and RWA rows read 0 when bonds are off (A5), the four
minimum-capital rows beneath them compute `0 × 10% = 0` and report a top-up of
zero — which reads like "no top-up needed" rather than "not applicable".

**Platform:** reproduces the zeros but labels the section as switched off.

> **Q10: Should those rows show a dash instead of 0?**

### B6. The shape curve interpolates two different ways

The three anchor points agree (15, 10.01, 4.12), but the 2–3 year bucket comes
out as **5.87** on the Interest Rate Risk sheet and **6.08** on
`Assumptions S` — the two use different interpolation formulas.

**Platform:** follows the risk sheet (5.87), since that is the sheet being
reproduced.

### B7. The FX direct-impact formula reads the wrong position rows

Every direct-impact formula on the FX Risk sheet is written as

```
-SUMPRODUCT(<four positions>, <four assumptions>) / 100
```

but the two ranges are one row apart. On row 44 the positions are
`G33:G36` — the **Euro, GBP, ZAR and CHF** rows — while the assumptions are
`D10:D13`, labelled **Net US$ / Net Euro / Net GBP / other curr.** So the net
US$ position is never shocked at all, and each of the other positions is
shocked at the rate belonging to the currency above it. Rows 87 and 102
do the same. Row 43 carries the same shift: it is labelled "Net open foreign
exchange position" but reads the Net US$ row.

The effect is large and runs in both directions, so it is not a uniform scaling:

| Institution | Sheet's pairing | Label-aligned | 
|---|---|---|
| NMB | −0.31 | −3.32 |
| CRDB | −3.29 | −0.30 |
| NBC | −0.14 | −6.13 |
| StanChart | +0.04 | −0.12 |

*(Shock 1 direct impact, TZS billions.)*

**Platform:** pairs each position with the assumption that names it by default,
and groups ZAR, CHF and "other currencies" into the "other curr." bucket, as
the labels on both ranges say. The sheet's own pairing — its ranges one row
below their labels — is a per-round setting (`sheet_fx_pairing`), so the
Bank's ruling can be applied either way: with it on, the platform reproduces
the sheet exactly (CRDB's Shock 1 direct impact −3.2919 against −0.2996 by
label, matching this table).

> **Q15: Should the direct-impact ranges be shifted up one row — US$ against
> the US$ assumption, and so on — with ZAR/CHF falling into "other currencies"?**
> The correction is a one-line change in `model_fx.py` if the Bank prefers the
> sheet as it stands.

### B8. Shock 2 subtracts its P&L from RWA where the other shocks add it

On the FX sheet, Shock 1 computes `RWA post = RWA pre + P&L` (row 47) and Shock
3 does the same (row 105), but Shock 2 computes `RWA post = RWA pre − P&L`
(row 90). Since the P&L is usually a loss, this makes an appreciation *raise*
risk-weighted assets while a depreciation lowers them.

**Platform:** reproduces the sheet exactly, since it is a formula rather than a
mislabelled cell and the intent is not clear enough to correct.

> **Q16: Should Shock 2's RWA also add the P&L, like Shocks 1 and 3?**

### B9. Six institutions' Shock 4 rows compute the wrong thing

In the Income Risk sheet's "Default of large exposures" block (`rows 54–65`),
six columns have lost their formulas:

| Column | Rows 55–56 (new NPLs, lost income) | Rows 64–65 |
|---|---|---|
| **KCBL, CHINAC, TCB, HAKIKA, YETU** | blank — no formula at all | `=CAR × 10%` and `=CAR change × 10%` |
| **MUCOBA** | present | `=CAR × 10%` and `=CAR change × 10%` |

Every other column computes `64 = capital − required` and
`65 = IF(64>0, 0, −64)`. Those six instead multiply the institution's *capital
ratio* by the minimum capital percentage, so "Capital held in excess of
minimum" shows a meaningless number (for KCBL, **2.29** where the excess is
**20.62**) and the top-up row shows a fraction of a percentage point instead of
an amount in TZS billions.

The five blank rows mean those institutions also record **no lost income** for
the large-exposure shock at all.

**Platform:** computes all six correctly. Effect: KCBL's Shock 4 top-up and
MUCOBA's, YETU's, CHINAC's, TCB's and HAKIKA's excess/top-up figures differ
from the workbook.

> **Q19: Should rows 64–65 be restored to `capital − required` for those six,
> and the missing new-NPL formulas filled in?**

### B10. The Income Risk aggregate columns sum each other

Most of the sheet builds its aggregate columns by summing hand-maintained
member lists, as the other sheets do. The interest and FX blocks are worse:
their formulas mix the aggregates into each other *and* reach into the two
columns the header row marks "Do not use this column" (`BL`, `BM`):

```
D71 (DOMESTIC) = SUM(E71, F71, G71, BL71)
E71 (FOREIGN)  = SUM(F71, G71, H71, BM71)
```

so DOMESTIC comes out as FOREIGN + EAC + one bank + an unused column. Those
aggregate columns carry no meaning on the sheet at all.

**Platform:** computes every aggregate as a consistent sum of its member banks,
as in the other risk tabs.

> **Q20: Should the aggregate columns in rows 71–123 be rebuilt as member
> sums, like the rest of the sheet?**

### B11. Six institutions' liquidity test runs on another bank's balance sheet

On `Liquidity Risk (Pre)`, six columns read the *next* bank's Data rows for
their customer deposits (49–54) and their assets (65–66):

| Column | Reads | Should read |
|---|---|---|
| MUCOBA (`BE`) | YETU | MUCOBA |
| YETU (`BF`) | CHINAC | YETU |
| CHINAC (`BG`) | KCBL | CHINAC |
| KCBL (`BH`) | TCB | KCBL |
| TCB (`BI`) | HAKIKA | TCB |
| HAKIKA (`BJ`) | GOV | HAKIKA |

So the whole five-day test for those six banks is run against a different
bank's deposits and assets — and HAKIKA's against the government column, which
holds nothing. MUCOBA's "Total Customer Liabilities" reads **0.00** where its
own deposits are **11.42**; HAKIKA's reads **2,115.02** where its own is
**0.00**.

This is the same block of six columns that the Income Risk sheet has broken in
B9, which suggests a row was inserted or deleted across that region at some
point without the formulas being repaired.

The shift is **not uniform** — the sheet's own patching is inconsistent. Read
from the formulas themselves (identical in both workbooks): the five
customer-deposit lines (Data rows 234/235/237/238/240) and total assets (row
19) read the next bank's column; "Time deposits (foreign)" (row 241) reads its
own in every column, as does the liquid-assets row (332) in three of the six —
and within HAKIKA's column, row 65 reads its own liquid assets while row 66
reads the next column's (`Data!BK19-Data!BK332`).

**Platform:** reads each bank's own figures by default; the per-round setting
`sheet_liquidity_columns` reproduces the systematic part of the shift (the six
columns reading the next bank's figures, with the two row-level exceptions),
which resolves 318 of the 524 differing cells. The remaining 206 follow from
the inconsistencies above — cell-level breakage the platform documents rather
than encodes (the same principle as B9).

> **Q21: Should rows 49–54 and 65–66 in columns BE–BJ be repointed at their own
> columns?** The platform's switch shows what each answer would look like.

### B12. Table G2's first day subtracts an amount from a percentage

On the same sheet, the "Liquid Assets Available" row for Table G2's Day 1
(`row 218`) reads `=G198-G216`. G198 is the *"other assets available in a
day"* percentage and G216 is an amount of liquid assets not yet available, so
the row returns **−489.04** for NMB instead of a stock of liquid assets. All
five days of Table G1 and the other four days of G2 read
`<liquid assets> − <liquid assets not yet available>`, which gives **1,960.15**
for the same cell. On `Liquidity Risk (Post)` the equivalent row (`217`) is
blank altogether.

**Platform:** computes it the way the other nine days do.

> **Q22: Should rows 218 of the Pre sheet (and 217 of the Post sheet) be
> restored to `liquid assets − liquid assets not yet available`?**

### B13. `BOT_ST_Model (1).xlsm` — the 2023 round's Data references sit 1–2 rows low

This one is in the Bank's original file (the 2023 round), not in `ST_Model.xlsm`,
which carries the corrected wiring. Across every sheet that reads the Data
sheet, the formulas point 1–2 rows **below** the labelled row they name — about
14,000 cells (Credit Risk 3,469, Ratios 4,146, MF Scenario 1,691, Interest Rate
Risk 1,144, Liquidity ≈1,700, FX 825, the rest across Income, Contagion and
Reports).

Examples, read from the file's own formulas and cached values:

| Cell | Reads | What that row is | Should read |
|---|---|---|---|
| `FX Risk!G27` "Capital pre shock" | `Data!G77` | Retained Earnings | `Data!G75` — Tier 1 |
| `FX Risk!G28` "RWA pre shock" | `Data!G88` | the "Credit risk data" heading, value 0 | `Data!G86` — RWA |
| `Interest Rate Risk!Y48` "Capital pre shock" | `Data!Y77` | Retained Earnings | `Data!Y75` — Tier 1 |

**Effect:** the 2023 file, as it stands, computes zero or meaningless capital
ratios in several sheets — FX's CAR caches as **0** (against 23.09% in
`ST_Model.xlsm`), and MF Scenario's ratio rows cache **0** and **−102.6%**
(against 23.18% and −24.67%). The Liquidity Risk sheet additionally has 831
cells caching `#REF!`.

**Platform:** implements the intended design — every reference points at the
labelled row, exactly as `ST_Model.xlsm`'s corrected wiring does.
`verification/verify_round.py --round 2023-03-31 --mode bot-wiring` reproduces
the file's own mis-wiring cell-for-cell, which is how the platform proves that
its differences from the file are precisely this defect and nothing else.

> **Q23: Was the 2023 file's row shift known?** If a corrected version exists it
> should replace this file, so that the round loaded as the Bank's baseline
> carries the Bank's own numbers.

### B14. The contagion test's failure lists do not line up with its matrix

MF Scenario's step 4 (rows 241–269) iterates the interbank contagion four
times: each counterparty that fails writes off the net amounts it owes each
lender, and the sheet records who fails next. Three things in the file make the
block unreproducible as stored:

- The failure vectors live on `VersionControl` rows 15–70, in a bank order that
  differs from the Contagion Risk matrix's rows 82–137 in **21+ positions**, so
  the sheet's positional `SUMPRODUCT` charges each failure to the wrong
  counterparty row. The vector headers and the read-back formulas are
  mis-mapped too (e.g. EXIM's flag is read from DTB's cell).
- The vectors are **hand-typed values**, not formulas, and the workbook's cached
  iteration results disagree with the current vectors — the cached change of
  the ALL column is **+109.98** where the stored vector computes **−1.02** — so
  the stored result cannot be recomputed from the file's own state at all.
- The "new failures" count rows (251/257/263) sum only columns G:Q — 11 of the
  52 banks.

**Platform:** iterates the sheet's evident rule itself — pair each counterparty
by name, apply only the negative (owes) cells, four iterations over the 52
banks — and treats the workbook's contagion block as not a verification target.

> **Q24: Can the Bank confirm the intended contagion rule and check the
> counterparty lists (`VersionControl` rows 15–70 against the matrix's rows
> 82–137)?** As stored, the two lists disagree and the cached results match
> neither.

### B15. MF Scenario's pre-shock liquidity ratio reads a row that does not exist

MF Scenario row 225 ("pre-shock" liquid-assets ratio, step 3) reads `Data!499`
in `ST_Model.xlsm` — and `Data!501` in `BOT_ST_Model (1).xlsm`. Both workbooks'
Data sheets end at row 439, so Excel evaluates the reference as 0 and the ratio
reads 0%.

**Platform:** computes the intended ratio — 100 × liquid assets ÷ customer
liabilities — from the Post-shock liquidity sheet's own rows 338/302.

> **Q25: Should row 225 be repointed at the liquid-assets and
> customer-liability rows it was meant to read?**

### B16. The Post-shock liquidity sheet misreads some of its own cells

On `Liquidity Risk (Post)`:

- The **YETU and HAKIKA columns** read the *neighbouring* column's MF Scenario
  rows 139/141 for their post-shock total and liquid assets (rows 63–64), so
  those two banks' post-shock balance sheets are built from another bank's
  deltas.
- The **carried-over workings** (rows 305–353) misread the day in three places:
  option-1/day-2's customer-liability working reads the day's *cash* row
  instead of its closing balances (`G307 = G92` where the closing balance is at
  `G98`), and option-1/day-5 and option-2/day-2 read the wrong days' core
  deposits (`G328 = SUM(G142:G145)` — day 4's lines — where day 5's are
  `G161:G164`). The workbook's own selected combination (shock 2, day 3) reads
  correct cells, so this only bites a round that flips the selection.
- Table G2's "Liquid Assets Available" rows (217/237/257/277/297) are **blank
  altogether**, where the Pre sheet computes four of its five days.

**Platform:** reads each column's own figures and the selected day's closing
balances, and computes the liquid-assets rows as the other days do.

> **Q26: Should the Post sheet's YETU and HAKIKA columns be repointed at their
> own deltas, and the carried-over workings at the correct days?**

### B17. The pre-shock baseline tables were deleted from the Data sheet

The workbook's entire baseline half — the `Ratios` sheet's baseline band
(rows 6–44), its difference rows, and MF Scenario's "change from pre-shock"
rows (324/331/365/372) — reads a Data-sheet block at rows 478–601, the
*tables appearing at the end of the Data sheet*: the selected ratios, the
CAEL / Core-FSI ratings and the probabilities of default as at the reporting
date. Both workbooks' Data sheets end at row 439, so every one of those cells
reads 0 and each "change" row collapses to its shocked value. This is the same
deletion behind B15's `Data!499`.

**Platform:** computes the intended pre-shock ratios from reported figures
(the sheet's own pre/post row pairs), grades them with the same policy and
derives the same PDs — so every "change from pre-shock" row is a real number.
The ratings mechanics are proved against the workbook's own cached grades
(`verification/verify_ratings_logic.py`).

> **Q27: Where do the published baseline ratios, ratings and PDs come from,
> and can the deleted tables be restored (or supplied as a file)?** Until
> then the platform's computed baseline stands in.

### B18. The Contagion sheet's exposure matrix is a different dataset from the reported one

On `Contagion Risk`, Table F1's matrix (rows 19–141) is hand-typed — pasted
from an external master, not linked to the Data sheet — and it is **not** a
permutation of the reported block: only 75 of its 656 non-zero cells appear
anywhere in Data's interbank exposures (rows 379–438). The sheet's failure
vectors are typed and mis-ordered (B14), its own iteration mixes offsets (the
`G` column's iteration reads `J$281` where its sibling in the same row reads
`$H$281` — three columns out), its "new failures" count rows sum only 11 of
the banks, and a third iteration is gated but never computed.

**Platform:** runs the sheet's rule on the **reported** matrix — the same
source the Scenario tab's step 4 uses — so the two contagion views agree.
Counterparties are paired by name, and the cascade stops when nothing new
fails.

> **Q28: Which matrix is authoritative — the reported exposures (used by the
> platform) or the typed copy on the Contagion sheet?** If the typed copy is
> the intended one, it should be loaded as the round's data.

### B19. MF Scenario's rating block: duplicate rows, a missing ratio and broken ranges

On MF Scenario, in the block the ratings chain reads:

- Row 291 repeats row 290 (both read the same CAR) and row 297 repeats row 292
  — the "Core Reg Capital" and second NPL ratio their labels promise are never
  computed.
- The "Sectoral Distribution of Loans" row (296) has no formula at all, so its
  grade (row 340) is blank while its Core-FSI weights still count (as zeros)
  in the overall score.
- Row 183's "Pre Shock Core Deposits" sums the Post-shock liquidity sheet's
  day-1 closing balances in the wrong range (210:213 where the four core
  classes are 209:212), and on a different basis from the sheet's own pre-core
  definition that its change row is measured from (Post!G320 = the savings and
  term deposit subtotals).
- Row 319's rating thresholds (15, 15, 10, 5) leave grades 4–2 unreachable.
- The ROE row (188) omits the ×100 its ROA row (187) carries, so it reads as a
  fraction.
- Row 285 ("Allocation of Required Capital Injection") caches `#NULL!` in the
  2023 file (0÷0 down the column).

**Platform:** reproduces the blanks rather than inventing grades, reads the
intended core-deposit basis (so rows 183–185 reconcile with the selected day's
core deposits), and computes each cell exactly as the sheet's own formula does
— the deviations are documented, not silently corrected.

> **Q29: Should rows 291/297 be repointed at the formulas their labels name,
> row 296 implemented, row 319's thresholds repaired and row 188's ×100
> restored?**

### B20. The Ratios sheet covers 45 of the 53 institutions and ends on the "do not use" columns

`Ratios` sections 1–3 (selected ratios, ratings, PDs) each map the grid up to
the 45th institution and then one or two of the sheet's own "do not use"
columns: the remaining banks (UCHUMI through HAKIKA) and GOV/BOT have no
baseline / shocked / difference cells at all. The ratings half additionally
carries 92 `#REF!` cells in the 2024 file's shocked rating rows (49–56), and
the 2023 file's same rows inherit the Post-shock liquidity sheet's `#REF!`
columns.

**Platform:** publishes the 49 mapped columns, computes every institution it
has data for, and treats the `#REF!` cells as the file's own error (the
convention every verifier applies).

> **Q30: Should all institutions appear in Part J, and should the `#REF!`
> cells be repaired?**

---

## Part C — Data gaps

### C1. Twenty-three institutions report zero repricing buckets — including NMB

This is the most significant issue for the interest rate test.

You cannot run an interest rate stress test on a bank whose interest-sensitive
assets and liabilities are blank. For these 23 institutions the direct impact is
**zero** and their post-shock CAR equals their baseline exactly:

```
ABC, ACCESS, AKIBA, AZANIA, CANARA, CBA, CHINAC, DTB, EFC, FNB, HABIB,
HAKIKA, I&M, KCBL, LETSHEGO, MWANGA, NIC, NMB, TCB, TIBC, TPB, UBL, YETU
```

The values are stored as explicit **zeros**, not blanks — so this reads as
"reported zero" rather than "not collected". For NMB, the largest bank in the
system, that is not plausible.

A further **26 institutions** report no foreign-currency buckets.

**Platform:** shows their direct impact as 0 (as the sheet does) and puts a
banner on screen naming the affected institutions, so a zero cannot be mistaken
for a real result. The indirect (NPL) impact still applies to them.

> **Q11: Is this data genuinely missing, or do these banks report repricing
> buckets in a different return?** Without it the interest rate test is not
> meaningful for nearly half the system, including its largest bank.

### C2. Credit Risk Shock 4 has no inputs at all

Credit Risk rows 299–300 (largest exposures and security cover) are empty, and
the Data sheet's rows 211–230 carry no figures for any institution.

**Platform:** makes it a visible per-round setting. With "assume largest
exposures" on (the current default, per the earlier instruction) it uses
25/20/15/10/5% of Tier 1 capital with security cover equal to the exposure and
says so plainly on screen; with it off, Shock 4 computes from the reported —
empty — rows exactly as the sheet does. Real figures replace the assumption
automatically either way.

> **Q12: Can the Bank provide the largest-exposure and security-cover figures
> (Data rows 211–230)?** Until then Shock 4 rests on an agreed assumption.

### C3. Bond volumes are missing for 29 of 61 columns

Only relevant if the bond section is switched on (A5).

### C4. Twenty-two institutions report no foreign exchange position

On the FX Risk sheet the direct impact is driven by the Data sheet's exchange
rate rows (346–353). **17 institutions** report a zero net open position and
**22** report no foreign-currency loans — so for those, both the direct and the
indirect halves of the FX test come out at zero:

```
ACCESS, CANARA, CBA, CHINAC, EFC, FINCA, FNB, HAKIKA, LETSHEGO, MAENDELEO,
MUCOBA, MWALIMU, MWANGA, NIC, TADB, TCB, TIBC, TPB, UBL, UCHUMI, VISION, YETU
```

Unlike the interest rate buckets (C1), this is more plausible — a small
institution may genuinely hold no foreign currency. But the two lists overlap
heavily, so it may be the same reporting gap.

**Platform:** shows the zero, with a banner naming the affected institutions.

> **Q17: Do these institutions genuinely hold no foreign exchange position, or
> do they report it in a different return?**

### C5. The 2023 file's provisions subtotal is empty

In `BOT_ST_Model (1).xlsm` the Data sheet's "Loss Provisions (by Loan
Category)" subtotal row carries **no value** while its own loan-grade rows
(Pass / Special mention / Substandard / Doubtful / Loss) do — so the file's
formulas that read the subtotal (MF Scenario's balance-sheet comparisons,
rows 167–173) compute nil, and the 2023 round's "Pre Shock Provisions" reads
as zero. The 2024 file fills the equivalent row.

**Platform:** reads the reported provisions subtotal (the same table's row in
either file) and shows the real figure — the difference is documented, not
hidden.

> **Q31: Should the 2023 file's provisions subtotal be filled in from its own
> loan-grade rows?**

---

## Part D — Things I want to confirm I have read correctly

### D1. The reporting period

`Data!D2` says **6** months. The previous version of the file said **3**.
The loader now reads it from the workbook per round — `load_round.py` takes the
banner date and the month count (3 vs 6) from `Data!D2` when a round is
registered, so each round carries its own period rather than a constant.

> **Q13: Does the reporting period change between runs?** The platform now
> reads it from the workbook either way, so this only asks whether any
> published round was run on a period other than the one `Data!D2` records.

### D2. One interest rate shock or two?

`Assumptions S!C268` selects **one** shock (currently 1) to feed the Scenario
sheet. The platform presents both, side by side.

> **Q14: Is presenting both correct, or is only the selected one reported?**

### D3. The FX shock selector

`Assumptions S!C270` selects **one** of the three FX shocks (currently 1,
depreciation) to feed the Scenario sheet, and the FX sheet's rows 140–147 carry
that shock's figures across. The platform presents all three side by side and
shows the carried-over block for the selected one. The Scenario sheet itself
has since been rebuilt (PART I, `model_scenario.py`) and now consumes the
selected shock from every risk sheet, including steps 3–4 — the post-shock
liquidity test and the interbank contagion test (B14/B15/B16); only its summary
metrics and bank ratings remain unbuilt.

> **Q18: Is presenting all three FX shocks correct?** (The Scenario sheet's
> rebuild is no longer pending, so this now only covers how the FX tab presents
> them.)

---

## Summary — the questions that matter most

| # | Question | Why |
|---|---|---|
| **Q11** | Are the repricing buckets genuinely zero for 23 banks, including NMB? | Without it the interest rate test is not meaningful for nearly half the system |
| **Q15** | Should the FX direct-impact ranges be shifted up one row? | Every FX direct impact is computed against the wrong currency today |
| **Q1** | Tier 1, or Tier 1 & 2? | Changes every capital ratio in all four tests |
| **Q2** | Is `Data!$P$1` meant to be the period? | Lost income and direct impacts overstated ~2.7× across three sheets |
| **Q4** | Which governs — the assumptions sheet or the risk sheets? | Settles Q2, Q3 and Q6 at once |
| **Q12** | Can the largest-exposure figures be provided? | Shock 4 currently rests on an assumption |
| **Q19** | Should the six broken Shock 4 rows in Income Risk be restored? | Two rows per bank show a meaningless number, and five banks record no lost income at all |
| **Q21** | Should the six shifted liquidity columns be repointed? | Six banks' entire liquidity test is run on another bank's balance sheet |
| **Q23** | Was the 2023 file's row shift known (`BOT_ST_Model (1).xlsm`, B13)? | The baseline round's own file computes CAR = 0 in places; without a corrected copy the platform's 2023 round cannot match the Bank's published figures |
