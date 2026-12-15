# Preview tweaks: big-spend red, Clear confirm, "64Th" fix, decimals toggle, renames

## Context
A batch of small requests for the Tkinter app: highlight big outgoing amounts in red, confirm before Clear, stop "64th" becoming "64Th", a checkbox to always show 2 decimals, rename the three panel titles, add a "Capitalize all" proper-name criteria, and order the Help menu alphabetically.

**Bug root cause:** `proper_name()` in `moneylog/parser.py` capitalized the first *letter* of every word, so `64th` → `64Th`. It hit **To whom / with** and Proper Names in "Capitalize every word" mode. Descriptions were never affected (they only upper-case the first character).

## Changes
1. **Red rows for ₱1,000+ out** (`app.py`): rows with `amount <= -1000` get a `bigout` tag with red text. The hint under the preview now says "Red background = problem to fix. Red text = ₱1,000 or more spent."
2. **Clear asks first** (`App._clear`): a yes/no dialog; nothing is asked when the box is already empty.
3. **"64Th" fix** (`proper_name`): the first *letter or digit* of a word is the one capitalized, so a word starting with a digit stays `64th`; `(john` still becomes `(John`.
4. **Show decimals (.00) checkbox** next to the other preview checkboxes: `fmt_amount(a, decimals)` threaded through `day_rows()` / `build_months()` (default off). Saved as `decimals` in the settings file. Copied rows match the preview. Filler rows stay `0`.
5. **Panel renames**: `1  Input`, `2  Sheet Preview`, `3  Copy Rows`.
6. **Capitalize all** match criteria in Manage → Proper Names (`UPPER = "upper"` in `parser.py`): the final string is the string in all caps, filled in automatically like *Capitalize every word*.
7. **Help menu**: Transaction Tags before Transaction Types.

## Verification
- `python -m unittest discover tests`: new tests for the digit-word fix, Capitalize all and two-decimal amounts.
- Run `python main.py` and check each item by hand.
