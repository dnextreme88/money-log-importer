"""
Turns parsed days into rows for the month sheets:

    DAY | AMOUNT | TRANSACTION TYPE | TRANSACTION TAG | DESCRIPTION | NON-MONEY LOGS FOR THIS DAY | TO WHOM / WITH

The DAY number shows on a day's first row only. A money entry's own //...// log goes on its row;
the day's *...* logs fill the other rows in order, and any left over get rows of their own.
Non-money logs are written in bold. Rows are grouped by month, because each month is its
own sheet.

The clipboard gets two versions of the rows:
  * HTML (Windows): Excel pastes it with the non-money logs column in bold.
  * Tab-separated text: used everywhere else.
"""
from __future__ import annotations

import calendar
import html
import sys
import time
from dataclasses import dataclass

from .parser import Day, Entry, Note

HEADERS = ["DAY", "AMOUNT", "TRANSACTION TYPE", "TRANSACTION TAG", "DESCRIPTION",
           "NON-MONEY LOGS FOR THIS DAY (in bold)", "TO WHOM / WITH"]
NOTES_COL = 5
TEXT_COLS = {2, 3, 4, 5, 6}


@dataclass
class MonthRows:
    year: int
    month: int
    rows: list[list]  # each row has 7 cells

    @property
    def label(self) -> str:
        return f"{calendar.month_name[self.month]} {self.year}"


def fmt_amount(a: float, decimals: bool = False) -> str:
    """-45313 -> '-45,313', 1250.5 -> '1,250.5' (decimals: '-45,313.00', '1,250.50').
    Excel reads these as numbers when pasted."""
    s = f"{a:,.2f}"
    if decimals:
        return "0.00" if s == "-0.00" else s
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# Filler for rows that only carry a non-money log (more logs than money entries that day).
FILLER_AMOUNT = "0"
FILLER_TYPE = "0"


def day_rows(d: Day, include_notes: bool = True, decimals: bool = False) -> list[tuple[list, "Entry | None", "Note | None"]]:
    """One row per money entry, plus a row for each non-money log that doesn't fit next to one.

    An entry with its own //...// log always gets that log. The day's *...* logs then fill the
    other entries in order; any left over get rows of their own with FILLER_AMOUNT / FILLER_TYPE.
    DAY is only on the first row.
    """
    free = list(d.notes) if include_notes else []
    rows: list[tuple[Entry | None, Note | None, str]] = []
    for e in d.entries:
        if include_notes and e.note:
            rows.append((e, None, e.note))
        elif free:
            n = free.pop(0)
            rows.append((e, n, n.text))
        else:
            rows.append((e, None, ""))
    rows += [(None, n, n.text) for n in free]

    out = []
    for i, (e, n, note) in enumerate(rows):
        out.append(([
            d.day if i == 0 else "",
            fmt_amount(e.amount, decimals) if e else FILLER_AMOUNT,
            e.type if e else FILLER_TYPE,
            e.tag if e else "",
            e.description if e else "",
            note,
            e.whom if e else "",
        ], e, n))
    return out


def build_months(days: list[Day], include_notes: bool = True, decimals: bool = False) -> list[MonthRows]:
    months: dict[tuple[int, int], MonthRows] = {}
    for d in sorted(days, key=lambda x: x.iso):
        rows = day_rows(d, include_notes, decimals)
        if rows:
            months.setdefault((d.year, d.month), MonthRows(d.year, d.month, [])).rows.extend(r for r, _, _ in rows)
    return list(months.values())


def _tsv_cell(v) -> str:
    s = str(v)
    if any(c in s for c in '\t\n\r"'):
        return '"' + s.replace('"', '""') + '"'
    return s


def to_tsv(rows: list[list], header: bool = False) -> str:
    lines = ([HEADERS] if header else []) + rows
    return "\r\n".join("\t".join(_tsv_cell(c) for c in r) for r in lines)


def to_html(rows: list[list], header: bool = False) -> str:
    def td(v, col, head=False):
        style = []
        if head or col == NOTES_COL:
            style.append("font-weight:bold")
        if col in TEXT_COLS and not head:
            style.append("mso-number-format:'\\@'")
        style.append("vertical-align:top")
        body = html.escape(str(v)).replace("\n", '<br style="mso-data-placement:same-cell">')
        return f'<td style="{";".join(style)}">{body}</td>'

    out = ["<table>"]
    if header:
        out.append("<tr>" + "".join(td(h, i, True) for i, h in enumerate(HEADERS)) + "</tr>")
    for r in rows:
        out.append("<tr>" + "".join(td(c, i) for i, c in enumerate(r)) + "</tr>")
    out.append("</table>")
    return "".join(out)


def cf_html(fragment: str) -> bytes:
    """Wrap an HTML fragment in the Windows "HTML Format" clipboard header."""
    head = "Version:0.9\r\nStartHTML:{:010d}\r\nEndHTML:{:010d}\r\nStartFragment:{:010d}\r\nEndFragment:{:010d}\r\n"
    pre = '<html><head><meta charset="utf-8"></head><body><!--StartFragment-->'
    post = "<!--EndFragment--></body></html>"
    start_html = len(head.format(0, 0, 0, 0).encode())
    start_frag = start_html + len(pre.encode())
    end_frag = start_frag + len(fragment.encode())
    end_html = end_frag + len(post.encode())
    return (head.format(start_html, end_html, start_frag, end_frag) + pre + fragment + post).encode("utf-8") + b"\0"


def copy_to_clipboard(tk_root, rows: list[list], header: bool = False) -> str:
    """Copy rows. Returns 'rich' if HTML (bold notes) went on the clipboard, else 'text'."""
    text = to_tsv(rows, header)
    if sys.platform == "win32":
        try:
            _win_set_clipboard(text, cf_html(to_html(rows, header)))
            return "rich"
        except Exception:
            pass
    tk_root.clipboard_clear()
    tk_root.clipboard_append(text)
    tk_root.update()  # keep the clipboard after the window loses focus
    return "text"


def _win_set_clipboard(text: str, html_bytes: bytes) -> None:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterClipboardFormatW.restype = wintypes.UINT
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]

    CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x0002
    cf_html_fmt = user32.RegisterClipboardFormatW("HTML Format")

    def put(fmt: int, data: bytes) -> None:
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h:
            raise ctypes.WinError(ctypes.get_last_error())
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        if not user32.SetClipboardData(fmt, h):
            raise ctypes.WinError(ctypes.get_last_error())

    for _ in range(20):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        user32.EmptyClipboard()
        put(CF_UNICODETEXT, (text + "\0").encode("utf-16-le"))
        put(cf_html_fmt, html_bytes)
    finally:
        user32.CloseClipboard()
