"""Snapshot a workbook held open by Excel, for readers that need a file path.

Excel holds an exclusive lock on the workbooks while they are open, so the
loaders (openpyxl) and the harness (zipfile) cannot read them.  Rather than
ask the user to close the file, this takes a read-only SaveCopyAs of the open
workbook through the running Excel instance and returns the snapshot's path.

It never modifies or saves the user's document; SaveCopyAs writes a new file
and leaves the open one untouched, unsaved state included.  If Excel is not
running, the original path is returned unchanged.

Usage (as a module):
    from snapshot import snapshot_if_locked
    path = snapshot_if_locked("BOT_ST_Model (1).xlsm")

Usage (CLI, for scripting):
    python verification/snapshot.py "BOT_ST_Model (1).xlsm" [dest]
"""
import argparse
import os
import shutil
import sys
import tempfile


def _locked(path):
    try:
        with open(path, 'rb'):
            return False
    except PermissionError:
        return True


def snapshot_if_locked(path, dest=None):
    """`path`, or a SaveCopyAs snapshot of it when Excel holds the file."""
    if not _locked(path):
        return path
    try:
        import win32com.client
    except ImportError:
        raise SystemExit(
            f"{path} is locked by another program and pywin32 is unavailable "
            f"- close it in Excel and run this again.")
    dest = dest or os.path.join(
        tempfile.gettempdir(), 'stmodel',
        f"snapshot_{os.path.basename(path)}")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    excel = win32com.client.GetActiveObject('Excel.Application')
    # Match by file name: a workbook opened from OneDrive reports a web URL as
    # its FullName, so a path comparison would never line up.
    target_name = os.path.basename(path).lower()
    for book in excel.Workbooks:
        if os.path.basename(str(book.FullName).replace('/', '\\')).lower() == target_name:
            book.SaveCopyAs(dest)
            return dest
    # Excel is running but does not hold this workbook: fall back to a plain
    # copy (the lock is someone else's, and a copy usually still reads).
    shutil.copyfile(path, dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('workbook')
    parser.add_argument('dest', nargs='?')
    args = parser.parse_args()
    out = snapshot_if_locked(args.workbook, args.dest)
    print(out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
