"""Open a stress-testing model workbook, for reading cached values.

Two workbooks in the project root are the same model in two rounds:

    BOT_ST_Model (1).xlsm   as at 2023-03-31, 3-month period - the Bank's
                            original model, and the platform's default round.
    ST_Model.xlsm           as at 2024-03-30, 6-month period - the verification
                            round: its data and assumptions must reproduce its
                            results through the platform.

Both are first-class now; load_round.py loads either one by path. (The 2023
file's risk-sheet formulas reference Data rows 1-2 below their labelled
targets; the platform implements the intended design and the verification
harness reports the difference as the file's own wiring defect.)

Excel holds an exclusive lock on a file while it is open, and a locked
workbook surfaces as a bare PermissionError from deep inside openpyxl. That is
the single most likely way for a refresh to fail, so it is turned into
something the user can act on.

Pass a path to read a snapshot instead - useful when Excel is open, and what
the verification harness uses.
"""
import os

import openpyxl

MODEL_FILE = "ST_Model.xlsm"

DATA_SHEET = "Data"
ASSUMPTIONS_SHEET = "Assumptions S"


class ModelFileLocked(RuntimeError):
    """ST_Model.xlsm is open in Excel, which locks it against readers."""


def open_model(path=None, data_only=True):
    """The model workbook, for reading cached values only.

    Pass `data_only=False` to read the formulas instead of the cached values -
    the ratings seeder needs the formula layer to infer each ratio's rating
    direction (the `<=` vs `>=` chain lives only in the sheet's formulas).
    """
    path = path or MODEL_FILE
    if not os.path.exists(path):
        raise SystemExit(f"{path} not found - run this from the project root.")
    try:
        return openpyxl.load_workbook(path, data_only=data_only)
    except PermissionError:
        raise ModelFileLocked(
            f"{path} is locked by another program - close it in Excel and "
            f"run this again. (Reading cached values needs the file closed; "
            f"Excel does not share it while it is open.)")


def reporting_date(sheet, default=None):
    """The 'As at DD-MM-YYYY' date out of a sheet's banner cell.

    The model's Data sheet carries it at B2. Parsed rather
    than hardcoded so a refreshed workbook carries its own period through.
    """
    import re
    from datetime import datetime
    value = sheet.cell(2, 2).value
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    match = re.search(r"(\d{1,2})-(\d{1,2})-(\d{4})", str(value or ""))
    if not match:
        if default:
            return default
        raise SystemExit(f"Could not read a reporting date from B2 (got {value!r})")
    day, month, year = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"
