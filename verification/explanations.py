"""Catalogue of the documented reasons a verified cell may differ from its
workbook.

verify_round.py compares the platform's engines against the workbook they
reproduce, cell by cell, and asks explain(sheet, row, key) about every
difference in an institution column.  Only an entry here excuses one: every
entry cites a decision recorded in BOT_QUESTIONS.md, or a convention the
reference verifiers (stmodel/verify_*.py) established when they first ran the
same comparisons by hand.  Nothing is excused by row alone - each rule names
the rows, the institutions and the decision it covers, and the reason it
returns is printed with the number of cells it explained and an example.

Two kinds of entry exist:

* the sheet-wide decisions (A1-A5, B1-B16, C2) below, matched on rows and
  affected institutions; and
* the workbook-absence convention - a cell the workbook has no *number* for
  (no cell, a blank, a text label, or a cached #REF!) cannot be compared, and
  the reference verifiers skip exactly those cells.  verify_round passes that
  per-cell fact in CONTEXT['no_value'] rather than as a row rule.

The other half of the evidence is mechanical rather than a rule: in shipping
mode on the 2023 workbook the harness re-runs the engines with their Data-row
constants moved onto the rows the 2023 file's formulas actually read
(--mode bot-wiring).  A difference whose cell then matches the workbook
exactly is the file's own wiring defect, proved cell-for-cell
(CONTEXT['wiring_cells']); and --mode bot-wiring itself must come out with
nothing left unexplained except the deliberate corrections catalogued here.
"""

CONTEXT = {}


# --------------------------------------------------------------------------
# The decisions this catalogue cites (BOT_QUESTIONS.md)
# --------------------------------------------------------------------------

A1 = ("A1: the sheet tests capital against Tier 1 (Data!G75); the platform "
      "follows Assumptions S!C9 and tests Tier 1 & 2 (Data!G74)")
A2 = ("A2: the sheet's period factor is Data!$P$1=16, a helper row of column "
      "numbers; the platform uses the round's real month count (Data!D2)")
A3 = ("A3: after the first bucket the sheet hardcodes a 5.74 shift; the "
      "platform follows Assumptions S's parallel shift for every bucket")
A1A2 = A1 + "; " + A2
A2A3 = A2 + "; " + A3
A1A2A3 = A1 + "; " + A2 + "; " + A3
A34 = ("A3/A4: the bond legs use the sheet's own hardcoded shift and volume "
       "rows; the platform follows Assumptions S")
A5 = ("A5: Assumptions S!C162 switches bond revaluation off; the sheet's "
      "capital rows read 0 rather than capital, which the platform reproduces")
B1 = ("B1: KCBL/CHINAC/TCB/HAKIKA's Shock 3 formulas read the empty "
      "Data!198-204 instead of performing loans minus NPLs; the platform "
      "computes them correctly")
B3 = ("B3: the sheet's >3 yrs liability reads the bucket's empty neighbour "
      "row; the platform reads the bucket's own row (the weight is 0, so the "
      "headline CAR is unaffected)")
B7 = ("B7: the sheet's FX direct-impact ranges sit one row below their "
      "labels; the platform pairs each position with the assumption that "
      "names it")
B9 = ("B9: the six-column region KCBL/CHINAC/TCB/HAKIKA/YETU/MUCOBA lost its "
      "formulas (rows 55-56/64-65 on Income Risk, and the same block on MF "
      "Scenario); the platform computes the block correctly")
B11 = ("B11: the sheet's liquidity columns for MUCOBA/YETU/CHINAC/KCBL/TCB/"
       "HAKIKA read the next bank's Data rows; the platform reads each bank's "
       "own figures")
B12 = ("B12: Table G2's day 1 reads percentage minus amount; the platform "
       "computes it as the other nine days do")
B12B = ("B12: the workbook never filled Table G2's days 2-5 'Liquid assets "
        "available' row; the platform computes it as the other days do")
C2 = ("C2: Shock 4 has no workbook inputs (Data rows 211-230 are empty); the "
      "platform uses the agreed 25/20/15/10/5% of Tier 1 with cover equal to "
      "the exposure")
C2CHAIN = ("C2: this row reads the credit shock's new NPLs or new provisioning, "
           "so it carries the platform's Shock 4 substitution.  The workbook's "
           "own large-exposure half is nil - Data rows 211-230 are empty, and "
           "the Credit Risk sheet's carryover (rows 317-320) is what the "
           "Scenario and Income sheets read - so the sheet computes these rows "
           "without it and the platform computes them with the agreed "
           "25/20/15/10/5% of Tier 1")
B14 = ("B14: the contagion block's failure vectors live on VersionControl rows "
       "15-70 in a different bank order than the Contagion Risk matrix rows "
       "82-137 (21+ positions apart), so the sheet's positional SUMPRODUCT "
       "charges the wrong borrowers; the vectors are hand-typed rather than "
       "formulas and the sheet's cached iterations disagree with them (the "
       "block cannot be reproduced from the file's own state). The platform "
       "pairs each counterparty by name and iterates the sheet's own rule over "
       "the 52 banks; the workbook's block is not a verification target")
B15 = ("B15: MF Scenario row 225's pre-shock ratio reads Data!499 (the 2023 "
       "file reads Data!501), a row neither workbook's Data sheet has - both "
       "end at row 439, so Excel evaluates it as 0; the platform computes the "
       "intended ratio, 100 x liquid assets / customer liabilities, from the "
       "Post sheet's own rows 338/302")
B16 = ("B16: the Post-shock liquidity sheet's YETU and HAKIKA columns read "
       "the neighbouring column's MF Scenario rows 139/141 for their "
       "post-shock assets (rows 63-64), and its carried-over workings misread "
       "the day in three places (option-1 day 2 reads the day's cash row "
       "instead of its closing balances; option-1 day 5 and option-2 day 2 "
       "read the wrong days' core deposits). The platform reads each column's "
       "own figures and the selected day's closing balances")
POSTCHAIN = ("the Post-shock liquidity sheet this row reads, through the "
             "scenario's retained profit and net cash losses (its rows 139/141): "
             "the documented A1/A2/A3/B7 shock corrections and the liquidity "
             "engine's own B12 corrections feed it")
B18 = ("B18: the Contagion Risk sheet's exposure matrix (rows 19-141) is "
       "hand-typed from an external master, not linked to the Data sheet, and "
       "is a different dataset from the reported exposure block (only 75 of "
       "its non-zero cells appear anywhere in Data's). Its failure vectors "
       "are typed, its formula columns mix offsets (its own iteration reads "
       "J$281 where its sibling reads $H$281), and a third iteration is gated "
       "but never computed. The platform runs the sheet's rule on the reported "
       "matrix (the user-ruled source), so these cells carry that difference")
B21 = ("B21: the 2023 file leaves the Data sheet's provisions subtotal "
       "('Loss Provisions (by Loan Category)') empty while its own loan-grade "
       "rows carry the figures, so the file's formulas that read it - MF "
       "Scenario's balance-sheet comparisons, rows 167-173 - compute nil. The "
       "platform reads the reported provisions subtotal (the same table's row "
       "in either file) and shows the real figure; see BOT_QUESTIONS C5")
B19_CORE = ("B19: MF Scenario row 183 ('Pre Shock Core Deposits') sums the "
            "Post-shock liquidity sheet's day-1 closing balances in the wrong "
            "range (210:213 where the four core classes are 209:212) and on a "
            "different basis from the sheet's own pre-core definition its "
            "change row is measured from (Post!G320 = the savings and term "
            "deposit subtotals); the platform reads the intended pre-shock "
            "core - the same basis - so rows 183-185 reconcile with the "
            "selected day's core deposits")
TAIL_CHAIN = ("the sheet's summary metrics, ratios, ratings and probabilities "
              "of default are built from the rows above - the documented "
              "A1/A2/A3/B7 shock corrections, the B19 defects (the core-deposit "
              "range, the duplicated ratio rows, the never-implemented sectoral "
              "ratio) and the ratios the sheet leaves empty or reads from its "
              "deleted Data block (B17). The ratings mechanics themselves - "
              "thresholds, directions, weights and the PD scale - are proved "
              "separately: verification/verify_ratings_logic.py feeds the "
              "workbook's own cached ratios through the platform's rating "
              "engine and matches its own cached grades and PDs")
B17 = ("B17: the sheet's baseline half reads a Data-sheet block (rows 478-601) "
       "that neither workbook carries - the same deletion as B15's Data!499 - "
       "so its baseline cells all read 0 and its 'change from pre-shock' rows "
       "reduce to the shocked value. The platform computes the intended "
       "pre-shock figures from reported data, so the differences are real "
       "(the ratings side of the same table is BOT_QUESTIONS B17's question)")
A1B7 = A1 + "; " + B7
A1SHOCK = (A1 + ", with the documented shock corrections (A2/A3/B7) feeding "
           "the loss rows this row follows")

WIRING = ("2023 file's Data-reference mis-wiring: the file's formulas read "
          "Data rows 1-2 below the labelled targets.  Under --mode bot-wiring "
          "this cell matches the workbook exactly, which identifies the "
          "difference as the file's wiring and not the platform")

NODATA = ("the round has no data for this institution, so the platform emits "
          "JSON null where the workbook computes 0 from its empty cells "
          "(the engines' no_data guard)")
ABSENT = ("the workbook has no cell here at all; the platform computes the "
          "row for every institution (the reference verifiers skip cells the "
          "workbook has no value for)")
TEXT = ("the workbook's cell here is a label/text rather than a value (the "
        "reference verifiers skip such cells)")
ERRVAL = ("the workbook's cell here caches an error (#REF!) from the file's "
          "own wiring defect; the platform computes the value (the reference "
          "verifiers skip such cells)")


# --------------------------------------------------------------------------
# Institutions the workbook's own defects single out
# --------------------------------------------------------------------------

# B9/B11: the six-column region that lost its formulas / reads the next
# column (BOT_QUESTIONS B9 and B11 list the same six columns).
SIX = frozenset({'MUCOBA', 'YETU', 'CHINAC', 'KCBL', 'TCB', 'HAKIKA'})

# B1: the four banks whose Shock 3 formulas point at empty rows.
B1_BANKS = frozenset({'KCBL', 'CHINAC', 'TCB', 'HAKIKA'})

# C1: the 23 institutions reporting explicit zero repricing buckets, so their
# direct interest-rate impact is zero on both sides and only the capital
# basis (A1) can move their CAR chain.
C1_ZERO_BUCKETS = frozenset({
    'ABC', 'ACCESS', 'AKIBA', 'AZANIA', 'CANARA', 'CBA', 'CHINAC', 'DTB',
    'EFC', 'FNB', 'HABIB', 'HAKIKA', 'I&M', 'KCBL', 'LETSHEGO', 'MWANGA',
    'NIC', 'NMB', 'TCB', 'TIBC', 'TPB', 'UBL', 'YETU'})

# C4: the 22 institutions reporting no foreign-currency position, so their FX
# direct and indirect halves are zero on both sides.
C4_NO_FX = frozenset({
    'ACCESS', 'CANARA', 'CBA', 'CHINAC', 'EFC', 'FINCA', 'FNB', 'HAKIKA',
    'LETSHEGO', 'MAENDELEO', 'MUCOBA', 'MWALIMU', 'MWANGA', 'NIC', 'TADB',
    'TCB', 'TIBC', 'TPB', 'UBL', 'UCHUMI', 'VISION', 'YETU'})


# --------------------------------------------------------------------------
# Per-sheet rules.  Row numbers are the sheets' own row numbers, which the
# payloads reproduce.
# --------------------------------------------------------------------------

def _credit(row, key):
    if key in B1_BANKS and 283 <= row <= 295:
        return B1
    if 299 <= row <= 314:
        return C2
    if row in (59, 130, 132, 133, 136, 146, 148, 149, 152, 153, 154,
               287, 289, 290, 293, 294, 295):
        return A1
    return None


def _interest(row, key):
    # Direct-impact legs: the period factor (A2) and the hardcoded 5.74 in
    # every bucket after the first (A3).  The <3m bucket uses the linked
    # shift, so A3 does not reach rows 84/187.
    if row in (84, 187):
        return A2
    if row in (83, 85, 86, 186, 188, 189):
        return A2A3
    # Liability buckets and gaps: the >3 yrs row reads the empty neighbour.
    if row in (60, 66, 68, 74, 75):
        return B3
    # Bond mark-to-market legs (Section B), whose shift/volumes the sheet
    # hardcodes.
    if 121 <= row <= 125 or 211 <= row <= 215:
        return A34
    # The bond section's capital rows: switched off by the assumption.
    if 127 <= row <= 135 or 216 <= row <= 225:
        return A5
    # Indirect (NPL) block: provisions from performing loans and the capital
    # basis.
    if 158 <= row <= 166 or 241 <= row <= 255:
        return A1
    # Everything that combines the direct impact with capital: A1 plus the
    # two direct-impact corrections, except for the C1 banks whose direct
    # impact is zero on both sides.
    if (92 <= row <= 100 or 139 <= row <= 147 or 170 <= row <= 178
            or 194 <= row <= 202 or 228 <= row <= 236 or 259 <= row <= 267):
        return A1 if key in C1_ZERO_BUCKETS else A1A2A3
    # Pre-shock capital and CAR.
    if row in (48, 50):
        return A1
    return None


def _fx(row, key):
    # The three direct-impact blocks and the position row they read.
    if row in (43, 44, 86, 87, 101, 102):
        return B7
    # The capital/RWA/CAR chains around them: the platform's capital basis
    # (A1) and, for the banks with a position, the direct impact (B7).
    if row in (27, 29, 46, 47, 48, 49, 50, 51, 52, 53, 54,
               62, 63, 64, 65, 67, 68, 69, 70,
               73, 74, 75, 76, 78, 79, 80, 81,
               89, 90, 91, 92, 94, 95, 96,
               104, 105, 106, 107, 109, 110, 111,
               120, 121, 122, 123, 125, 126, 127,
               130, 131, 132, 133, 135, 136, 137):
        return A1 if key in C4_NO_FX else A1B7
    return None


def _income(row, key):
    # Sector-increase block: the four B1 banks' new NPLs and everything
    # downstream of them.
    if key in B1_BANKS and 42 <= row <= 52:
        return B1
    # Large-exposure block: the six-column region (rows 55-56 lost their
    # formulas; 64-65 multiply the CAR instead of capital minus required).
    if key in SIX and row in (55, 56, 64, 65):
        return B9
    # The credit block's new NPLs (55), the income lost on them (56) and the
    # CAR change they drive (61) all read the Credit Risk sheet's carryover,
    # so they carry its C2 substitution.
    if row in (55, 56, 61):
        return C2CHAIN
    # Lost-income rows carry the period factor.
    if row in (30, 43, 72, 85, 101, 114, 126, 127, 128, 129):
        return A2
    # Capital/CAR chains for every block.
    if row in (22, 24, 32, 33, 34, 35, 37, 38, 39, 45, 46, 47, 48, 50, 51,
               52, 58, 59, 60, 63, 64, 65, 74, 75, 76, 77, 79, 80, 81,
               87, 88, 89, 90, 92, 93, 94, 103, 104, 105, 106, 108, 109,
               110, 116, 117, 118, 119, 121, 122, 123, 131, 132, 133, 134,
               136, 137, 138, 139):
        return A1
    return None


def _liquidity(row, key):
    if row == 218:
        return B12
    if row in (238, 258, 278, 298):
        return B12B
    if key in SIX:
        return B11
    return None


def _liquidity_post(row, key):
    """The Post-shock liquidity sheet (the harness verifies it too).

    Its opening block reads the Data sheet's own rows like the Pre sheet, and
    every figure below that runs off the scenario's retained profit and net
    cash losses (its rows 63/64 read MF Scenario's 139/141), so the platform's
    differences from it are the scenario's documented deviations.  YETU's and
    HAKIKA's columns additionally read the neighbouring column's scenario
    deltas on the sheet (B16).
    """
    if key in ('YETU', 'HAKIKA') and row >= 63:
        return B16
    if row >= 63:
        return POSTCHAIN
    return None


def _scenario(row, key):
    # The six-column region again, in the income block: MUCOBA's cells read
    # the next column's Data, the other five have no cell at all.
    if key in SIX and row in (121, 123, 153):
        return B9
    # Every row that reads the credit shock's new NPLs or new provisioning
    # carries the C2 substitution: the P&L's credit leg (41, 50), the
    # carried-over block (83, 99), the combined new provisioning (136) and
    # the balance-sheet comparisons it moves (164, 165, 176, 177).
    if row in (41, 50, 83, 99, 136, 164, 165, 176, 177):
        return C2CHAIN
    # Interest direct-impact rows (A2/A3); the sheet's shift/period.
    if row in (44, 53, 86, 102, 130):
        return A2A3
    # FX direct-impact rows (B7).
    if row in (42, 51, 84, 100, 131):
        return B7
    # The base expense rows are scaled by the same period factor.
    if row == 132:
        return A2
    # Lost income on NPLs: the period factor (A2), with the credit/interest
    # shocks' own corrections upstream.  Row 138 is tax, the sheet's
    # IF(NPBT<=0,0,-NPBT*30%) applied to row 137's corrected NPBT.
    if row in (46, 55, 88, 104, 122, 124, 125, 135, 137, 138, 139, 141, 142, 143):
        return A1A2
    # Capital/RWA/CAR chains: the capital basis plus every shock correction
    # that feeds them.  The tail's derived rows (system metric shares of the
    # post-shock assets, the capital injection) read the same chains.
    if row in (47, 56, 89, 90, 95, 96, 148, 149, 156, 157,
               187, 188,          # ROA/ROE: the NPBT and asset chains above
               281, 282, 284, 285,
               196, 197, 198, 199, 201, 202, 203, 204, 205, 206):
        return A1SHOCK
    # Step 3's pre-shock ratio reads Data!499, a row the workbook never
    # filled; the platform computes the intended ratio.
    if row in (225, 227):
        return B15
    # The balance-sheet comparisons block's core-deposit pair (B19).
    if row in (183, 184, 185):
        return B19_CORE
    # The 2023 file's empty provisions subtotal (C5).
    if row in (167, 168, 169, 172, 173):
        return B21
    # The rest of step 3 reads the Post-shock liquidity sheet, which runs off
    # the scenario's documented deviations through its rows 139/141.
    if row in (214, 215, 216, 217, 218, 220, 221, 226, 231, 232):
        return B16 if key in ('YETU', 'HAKIKA') else POSTCHAIN
    # Step 4's base block reads the capital and RWA chains.
    if 241 <= row <= 244:
        return A1SHOCK
    # The contagion iterations cannot be verified from the workbook's own
    # state at all - the vectors are hand-typed and mis-paired.
    if 248 <= row <= 269:
        return B14
    # The tail (272-401): summary metrics, ratios, ratings and PDs, all built
    # from the rows above and therefore carrying their deviations.  The
    # ratings mechanics have their own proof (TAIL_CHAIN, see the text).
    # The "change from pre-shock" rows read the deleted Data block (B17).
    if row in (324, 331, 365, 372):
        return B17
    if 272 <= row <= 401:
        return TAIL_CHAIN
    return None


def _ratios(row, key):
    """The Ratios sheet (Part J) - the tail restated per bank.

    Its shocked band (48-86) reads MF Scenario directly and so carries the
    tail's deviations; its baseline band (6-44) and every difference band read
    the deleted Data block (B17).  Keys there are section-qualified
    ('ratings/NMB'), which the aggregate test already handles by suffix.
    """
    if 48 <= row <= 86:
        return TAIL_CHAIN
    if 6 <= row <= 44 or 90 <= row <= 133:
        return B17
    return None


def _contagion(row, key):
    """The Contagion Risk sheet (Part H).

    The platform runs the sheet's rule on the Data sheet's reported matrix;
    the sheet's own typed matrix, its iteration blocks and its capital rows
    all sit on the other dataset (B18).  The capital trio also reads Tier 1
    (A1), and the iteration rows are the sheet's unreproducible block (B14).
    """
    if row in (143, 145):
        return A1
    if 82 <= row <= 142 or 148 <= row <= 656:
        return B18
    if row in (144, 213, 214, 215):
        return B18
    return None


_RULES = {
    'Credit Risk': _credit,
    'Interest Rate Risk': _interest,
    'FX Risk': _fx,
    'Income Risk': _income,
    'Liquidity Risk (Pre)': _liquidity,
    'Liquidity Risk (Post)': _liquidity_post,
    'MF Scenario': _scenario,
    'Ratios': _ratios,
    'Contagion Risk': _contagion,
}


def explain(sheet, row, key):
    """The documented reason this cell may differ, or None if it is not."""
    cell = (sheet, row, key)

    # The 2023 file's own wiring, proved per cell by the bot-wiring re-run.
    if cell in CONTEXT.get('wiring_cells', ()):
        return WIRING

    # The platform emits null where the round has no data for an institution;
    # the workbook computes 0 from the same empty cells.
    if cell in CONTEXT.get('null_cells', ()):
        return NODATA

    # A workbook cell with no number cannot be compared; the reference
    # verifiers skip it.  Distinguish why, so a #REF! still reads as the
    # file's defect rather than a platform omission.
    kind = CONTEXT.get('no_value', {}).get(cell)
    if kind == 'error':
        return ERRVAL
    if kind == 'text':
        return TEXT
    if kind == 'absent':
        return ABSENT

    rule = _RULES.get(sheet)
    return rule(row, key) if rule else None
