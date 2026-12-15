"""
Money log parser.

    MM/DD/YY:                                      date header (must end with a colon)
    <amount>(<description> //<non-money log for this row>// - <to whom / with> - <type>)

    -15(fare camp 8 to town)                       tag worked out from the description -> Fare
    -2309(pig out korean grill dine-in - abee)     -> Food (Dine-in), with Abee, Cash
    -320(red green peppers takeout - XXX - card)   XXX = leave this part empty -> Food (Take-out), Card
    -30(fare camp 8 to village - ")                "  = same To whom / with as the last entry on this date
    +250(received //item was claimed on March 28//)   //...// = non-money log for this row
    *did not receive change*                       non-money log for the day (must start and end with *)

<amount>: "-" is money out; "+" or no sign is money in. Type: card / cash / online, empty = Cash.
The transaction tag is never written: it's worked out from the description (fallback: Misc).
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field

TYPES = ["Card", "Cash", "Online"]
TAGS = ["Deposit", "Fare", "Food (Dine-in)", "Food (General)", "Food (Take-out)", "Grocery",
        "Health & Welfare", "House Bills", "Misc", "Purchases", "Rent", "Revenue", "Withdraw"]
DEFAULT_TYPE = "Cash"
EMPTY_MARK = "xxx"


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9&]+", " ", str(s).lower()).strip()


# Spelling variants accepted for a tag (compared after norm()). The tag's own name always works.
TAG_ALIASES = {
    "Food (Dine-in)": ["dine in", "dinein", "food dinein"],
    "Food (General)": ["food"],
    "Food (Take-out)": ["take out", "takeout", "food takeout"],
    "Grocery": ["groceries"],
    "Health & Welfare": ["health and welfare"],
    "House Bills": ["house bill", "bills"],
    "Misc": ["miscellaneous"],
    "Purchases": ["purchase"],
    "Withdraw": ["withdrawal"],
}
_TYPE_LOOKUP = {norm(t): t for t in TYPES} | {
    "gcash": "Online", "g cash": "Online", "maya": "Online", "paymaya": "Online", "bank transfer": "Online",
    "instapay": "Online", "credit": "Card", "debit": "Card", "credit card": "Card", "debit card": "Card"}

DATE_RE = re.compile(r"^\s*(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{2}|\d{4})\s*:\s*$")
AMOUNT_RE = re.compile(r"^([+\-−–]?)\s*(?:₱|php\s*)?(\d[\d,]*(?:\.\d+)?)\s*(.*)$", re.I)
DITTO_RE = re.compile(r"^[\"“”〃״]+$")
WHOM_PREFIX_RE = re.compile(r"^(?:with|to)\s+", re.I)
SEGMENT_SPLIT_RE = re.compile(r"\s+[-–—]\s+")
INLINE_NOTE_RE = re.compile(r"//(.*?)//", re.S)
LITERAL_RE = re.compile(r"\\\\(.*?)\\\\", re.S)  # \\text\\ = keep as written
# Dashes inside \\...\\ are swapped for private-use chars (never typed) while a line is parsed.
_DASH_STAND_INS = {"-": "", "–": "", "—": ""}
_HIDE_DASHES = str.maketrans(_DASH_STAND_INS)
_SHOW_DASHES = str.maketrans({v: k for k, v in _DASH_STAND_INS.items()})


@dataclass
class Entry:
    line: int
    amount: float
    type: str
    tag: str
    description: str
    whom: str
    ditto_filled: bool = False
    issues: list[str] = field(default_factory=list)
    tag_auto: bool = False
    note: str = ""  # this row's own non-money log, written inline as //...//


@dataclass
class Note:
    line: int
    text: str


@dataclass
class Day:
    iso: str
    year: int
    month: int
    day: int
    label: str
    entries: list[Entry] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)


@dataclass
class Problem:
    line: int
    message: str
    error: bool = True


@dataclass
class ParseResult:
    days: list[Day]
    errors: list[Problem]
    warnings: list[Problem]

    @property
    def entries(self) -> list[Entry]:
        return [e for d in self.days for e in d.entries]


def proper_name(s: str) -> str:
    """'sir jAmEs' -> 'Sir James', "anne-marie o'neil" -> "Anne-Marie O'neil", '64TH st' -> '64th St'."""
    def cap(word: str) -> str:
        for i, ch in enumerate(word):
            if ch.isalnum():  # a word starting with a digit stays lowercase: "64th", not "64Th"
                return word[:i] + ch.upper() + word[i + 1:].lower()
        return word
    return re.sub(r"[^\s\-]+", lambda m: cap(m.group(0)), re.sub(r"\s+", " ", s.strip()))


# Keyword rules for working out a tag from the description. First match wins, so order matters:
# explicit dine-in / take-out words beat restaurant names, and restaurant names beat store names.
def _kw(*words: str) -> re.Pattern:
    return re.compile(r"(?<![a-z])(?:" + "|".join(words) + r")(?![a-z])", re.I)


TAG_RULES: list[tuple[str, re.Pattern, bool]] = [  # (tag, pattern, money-in only)
    ("Food (Dine-in)", _kw(r"dine[\s-]?in", "dined in", "dining"), False),
    ("Food (Take-out)", _kw(r"take[\s-]?out", r"to[\s-]?go", "food ?panda", "grab ?food", "delivery", "delivered"), False),
    ("Withdraw", _kw("withdraw(?:al|n)?", "withdrew", "atm"), False),
    ("Deposit", _kw("deposit(?:ed)?", r"cash[\s-]?in"), False),
    ("Rent", _kw("rent", "rental"), False),
    ("House Bills", _kw("bills?", "electric(?:ity)?", "meralco", "beneco", "water bill", "internet", "wi-?fi",
                        "pldt", "converge", "globe at home", "lpg", "association dues"), False),
    ("Health & Welfare", _kw("medicines?", "meds", "pharmacy", "drugstore", "mercury drug", "hospital", "clinic",
                             "doctor", "check-?up", "dental", "dentist", "vitamins?", "laboratory", "x-?ray",
                             "consultation", "haircut", "barber"), False),
    ("Fare", _kw("fare", "taxi", "cab", "jeep(?:ney)?", "tricycle", "trike", "bus", "grab", "angkas", "joyride",
                 "move ?it", "uv express", "van", "train", "lrt", "mrt", "ferry", "toll", "transpo(?:rtation)?"), False),
    ("Revenue", _kw("salary", "sweldo", "allowance", "income", "revenue", "commission", "sold", "refund(?:ed)?",
                    "payment for", "paid me", "bonus"), True),
    ("Food (General)", _kw("food", "snacks?", "meals?", "lunch", "dinner", "breakfast", "merienda", "brunch",
                           "coffee", "cafe", "starbucks", "milk ?tea", "bread", "bakery", "pastry", "cake",
                           "ice cream", "drinks?", "soda", "juice", "grill", "restaurant", "kitchen", "eatery",
                           "carinderia", "jollibee", "mcdo", "mcdonald'?s", "chowking", "kfc", "mang inasal",
                           "greenwich", "pizza", "burger", "siopao", "chicken", "samgyup", "ramen", "barbe?cue",
                           "bbq", "pig out"), False),
    ("Grocery", _kw(r"grocer(?:y|ies)", "supermarket", "savemore", "puregold", "hypermarket", "palengke",
                    "market", "rice", "eggs?", "detergent", "toiletries"), False),
    ("Purchases", _kw("bought", "buy", "purchased?", "shopee", "lazada", "tiktok shop", "order(?:ed)?",
                      "shoes", "clothes", "shirt", "load", "gadget", "charger"), False),
]


@dataclass
class TagDef:
    name: str
    keywords: list[str] = field(default_factory=list)  # your own words for working out this tag
    strip: bool = False  # remove this tag's keywords from the description


# Keywords the built-in tags start with (editable in Manage -> Transaction Tags); these are
# also removed from the description, so "red peppers takeout" -> "Red peppers".
DEFAULT_KEYWORDS = {"Fare": ["fare"], "Food (Dine-in)": ["dine-in", "dine in"],
                    "Food (Take-out)": ["takeout", "take-out", "take out"], "Withdraw": ["withdraw", "withdrawal"]}


def default_tag_defs() -> list[TagDef]:
    return [TagDef(t, list(DEFAULT_KEYWORDS.get(t, [])), t in DEFAULT_KEYWORDS) for t in TAGS]


FALLBACK_TAG = "Misc"


class TagBook:
    """The transaction tags in use: the built-in ones plus any added in the app, with their keywords.

    Tags are always worked out from the description: your own keywords are checked first,
    then the built-in rules, then the tag names themselves, and anything left over is Misc.
    """

    def __init__(self, defs: list[TagDef] | None = None):
        defs = defs if defs is not None else default_tag_defs()
        seen, self.defs = set(), []
        for d in defs:
            if d.name.strip() and norm(d.name) not in seen:
                seen.add(norm(d.name))
                self.defs.append(TagDef(d.name.strip(), [k.strip() for k in d.keywords if k.strip()], bool(d.strip)))
        if FALLBACK_TAG.lower() not in seen:
            self.defs.append(TagDef(FALLBACK_TAG))
        self.names = sorted((d.name for d in self.defs), key=str.lower)
        self._lookup = {norm(d.name): d.name for d in self.defs}
        for tag, aliases in TAG_ALIASES.items():  # spelling variants of built-in tags still in use
            if norm(tag) in self._lookup:
                for a in aliases:
                    self._lookup.setdefault(a, self._lookup[norm(tag)])
        self._user_rules = [(d.name, _kw(*(re.escape(k) for k in d.keywords))) for d in self.defs if d.keywords]
        self._strip_rx = {d.name: _kw(*(re.escape(k) for k in d.keywords)) for d in self.defs if d.strip and d.keywords}
        self._builtin_rules = [(self._lookup[norm(t)], rx, mi) for t, rx, mi in TAG_RULES if norm(t) in self._lookup]
        # A tag's own name in the description also counts: "... subscriptions" -> Subscriptions
        self._name_rules = [(d.name, _kw(r"\s*".join(re.escape(w) for w in re.findall(r"[A-Za-z0-9&]+", d.name))))
                            for d in self.defs if norm(d.name) != norm(FALLBACK_TAG)]

    def match(self, text: str) -> str | None:
        return self._lookup.get(norm(text))

    def guess(self, text: str, amount: float = -1) -> str:
        for tag, rx in self._user_rules:
            if rx.search(text):
                return tag
        for tag, rx, money_in_only in self._builtin_rules:
            if money_in_only and amount <= 0:
                continue
            if rx.search(text):
                return tag
        for tag, rx in self._name_rules:
            if rx.search(text):
                return tag
        return self._lookup[FALLBACK_TAG.lower()]

    def strip(self, tag: str, text: str) -> str:
        """Removes `tag`'s keywords from the description if that tag is set to strip them.
        "fare (camp 8 to town)" -> "Camp 8 to Town". If nothing would be left, the text is kept as is."""
        rx = self._strip_rx.get(tag)
        if not rx:
            return text
        out = re.sub(r"\s{2,}", " ", rx.sub(" ", text)).strip(" -–—,")
        if out.startswith("(") and out.endswith(")") and "(" not in out[1:-1] and ")" not in out[1:-1]:
            out = out[1:-1].strip()
        return out[:1].upper() + out[1:] if out else text


DEFAULT_TAGBOOK = TagBook()


# ---------- proper names (places, people) ----------
CAPITALIZE = "capitalize"
CUSTOM = "custom"
UPPER = "upper"
BUILTIN_NAMES = ["Camp 8", "Town"]


@dataclass
class NameDef:
    string: str             # what to look for (any capitalization)
    mode: str = CAPITALIZE  # CAPITALIZE: every word capitalized; UPPER: all caps; CUSTOM: use `custom` exactly
    custom: str = ""

    @property
    def final(self) -> str:
        if self.mode == UPPER:
            return " ".join(self.string.split()).upper()
        return self.custom if self.mode == CUSTOM and self.custom.strip() else proper_name(self.string)


class NameBook:
    """Rewrites known proper names wherever they appear: "cAmP 8" -> "Camp 8".

    Matching ignores case and only matches whole words ("town" matches in "to town", not in "downtown").
    Longer names win, so "Camp 8" is matched before a shorter "Camp".
    """

    def __init__(self, defs: list[NameDef] | None = None):
        defs = defs if defs is not None else [NameDef(n) for n in BUILTIN_NAMES]
        seen, self.defs = set(), []
        for d in defs:
            key = " ".join(d.string.split()).lower()
            if key and key not in seen:
                seen.add(key)
                self.defs.append(NameDef(" ".join(d.string.split()), d.mode if d.mode in (CAPITALIZE, UPPER, CUSTOM) else CAPITALIZE,
                                         d.custom.strip()))
        self._final = {" ".join(d.string.split()).lower(): d.final for d in self.defs}
        if self.defs:
            alts = sorted(self._final, key=len, reverse=True)
            # whitespace inside a name matches any run of spaces: "camp   8" still matches "Camp 8"
            body = "|".join(r"\s+".join(re.escape(w) for w in a.split()) for a in alts)
            self._rx = re.compile(r"(?<![\w])(?:" + body + r")(?![\w])", re.I)
        else:
            self._rx = None

    def apply(self, text: str) -> str:
        if not self._rx or not text:
            return text
        return self._rx.sub(lambda m: self._final[" ".join(m.group(0).split()).lower()], text)


DEFAULT_NAMEBOOK = NameBook()


def guess_tag(text: str, amount: float = -1) -> str:
    """Works out a tag with the built-in tags only. Anything it can't place is Misc."""
    return DEFAULT_TAGBOOK.guess(text, amount)


def _is_empty(s: str) -> bool:
    return not s.strip() or s.strip().lower() == EMPTY_MARK


def _parse_entry(line_no: int, sign: str, number: str, rest: str, day: Day, fill_ditto: bool,
                 tags: TagBook, names: NameBook) -> Entry:
    issues: list[str] = []
    amount = (-1 if sign and sign != "+" else 1) * float(number.replace(",", ""))

    rest = rest.strip()
    inner = ""
    if not rest.startswith("("):
        issues.append("Put the details in ( ) right after the amount, e.g. -15(fare - camp 8 to town)")
        inner = rest
    elif not rest.endswith(")"):
        issues.append("Missing closing “)” at the end of the line" if ")" not in rest
                      else "Text after the closing “)”: everything belongs inside the ( )")
        inner = rest[1:rest.rfind(")")] if ")" in rest else rest[1:]
    else:
        inner = rest[1:-1]
    # \\text\\ is kept as written: its dashes never split the line or get trimmed. Put back at the end.
    inner = LITERAL_RE.sub(lambda m: m.group(1).translate(_HIDE_DASHES), inner)
    if "\\\\" in inner:
        issues.append("A \\\\ is missing its closing \\\\")
        inner = inner.replace("\\\\", "")

    # Inline non-money log for this row: //...//. Taken out first, so its text can't be mistaken for parts.
    notes = []
    for m in INLINE_NOTE_RE.finditer(inner):
        t = " ".join(m.group(1).split())
        if t:
            notes.append(t)
        else:
            issues.append("Empty // // non-money log")
    inner = INLINE_NOTE_RE.sub(" ", inner)
    if "//" in inner:
        issues.append("A // non-money log is missing its closing //")
        inner = inner.replace("//", " ")
    inner = re.sub(r"[ \t]{2,}", " ", inner)
    note = names.apply(" ".join(notes))
    note = note[:1].upper() + note[1:]

    segs = [s.strip() for s in SEGMENT_SPLIT_RE.split(inner.strip())] if inner.strip() else []
    if len(segs) > 3:
        issues.append(f"Too many “ - ” parts ({len(segs)}). Use at most 3: description - to whom/with - type")
    segs += [""] * (3 - len(segs))
    desc, whom, typ_txt = segs[0], segs[1], " - ".join(segs[2:]).strip(" -")
    # "-320(red peppers - card)": a type word in the To whom slot, with no type after it, is the type.
    if _is_empty(typ_txt) and whom.strip() and norm(whom) in _TYPE_LOOKUP:
        whom, typ_txt = "", whom

    # Description (required). Proper names are fixed, then only the first letter is capitalized.
    if _is_empty(desc):
        desc = ""
        issues.append("Description is empty")
    desc = names.apply(desc)
    desc = desc[:1].upper() + desc[1:]

    # Transaction tag: always worked out from the description (falls back to Misc)
    tag = tags.guess(desc, amount)
    desc = tags.strip(tag, desc)

    # To whom / with (optional; " copies the last one on this date). Always a proper name: "sir jAmEs" -> "Sir James"
    ditto = False
    if _is_empty(whom):
        whom = ""
    elif DITTO_RE.match(whom):
        prev = next((e.whom for e in reversed(day.entries) if e.whom and not DITTO_RE.match(e.whom)), "")
        if not fill_ditto:
            pass
        elif prev:
            whom, ditto = prev, True
        else:
            issues.append(f'Nothing for " to copy: no entry before this one on {day.label} has a To whom / with')
    else:
        whom = names.apply(proper_name(WHOM_PREFIX_RE.sub("", whom).strip()))

    # Transaction type (optional, defaults to Cash)
    if _is_empty(typ_txt) or len(segs) > 3:
        typ = DEFAULT_TYPE
    else:
        typ = _TYPE_LOOKUP.get(norm(typ_txt), "")
        if not typ:
            issues.append(f"“{typ_txt}” is not a transaction type. Use card, cash, online, or XXX to leave it empty")

    tag_auto = True
    entry_note = note
    desc, whom, entry_note = (s.translate(_SHOW_DASHES) for s in (desc, whom, entry_note))
    return Entry(line_no, amount, typ, tag, desc, whom, ditto, issues, tag_auto, entry_note)


def parse(text: str, fill_ditto: bool = True, tags: TagBook | None = None,
          names: NameBook | None = None) -> ParseResult:
    tags = tags or DEFAULT_TAGBOOK
    names = names if names is not None else DEFAULT_NAMEBOOK
    days: list[Day] = []
    errors: list[Problem] = []
    warnings: list[Problem] = []
    day: Day | None = None

    for i, raw in enumerate(str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")):
        line_no = i + 1
        line = raw.strip()
        if not line:
            continue

        dm = DATE_RE.match(line)
        if dm:
            m, d = int(dm.group(1)), int(dm.group(2))
            y = 2000 + int(dm.group(3)) if len(dm.group(3)) == 2 else int(dm.group(3))
            if not (1 <= m <= 12) or not (1 <= d <= calendar.monthrange(y, m)[1]):
                errors.append(Problem(line_no, "Not a real date (expected MM/DD/YY:)"))
                day = None
                continue
            iso = f"{y:04d}-{m:02d}-{d:02d}"
            day = next((x for x in days if x.iso == iso), None)
            if day:
                warnings.append(Problem(line_no, f"{day.label} appears more than once; its lines were merged", False))
            else:
                day = Day(iso, y, m, d, f"{m:02d}/{d:02d}/{str(y)[-2:]}")
                days.append(day)
            continue

        if day is None:
            errors.append(Problem(line_no, "Line comes before any date (MM/DD/YY:)"))
            continue

        if len(line) > 1 and line.startswith("*") and line.endswith("*"):
            text_ = line[1:-1].strip()
            text_ = names.apply(text_)
            text_ = text_[:1].upper() + text_[1:]  # first letter only, like descriptions
            if text_:
                day.notes.append(Note(line_no, text_))
            else:
                errors.append(Problem(line_no, "Empty non-money log"))
            continue

        am = AMOUNT_RE.match(line)
        if not am:
            hint = " (add a * at the end too)" if line.startswith("*") else \
                   " (add a * at the start too)" if line.endswith("*") else ""
            errors.append(Problem(line_no, "Not a money entry, a date, or a *non-money log*" + hint))
            continue

        entry = _parse_entry(line_no, am.group(1), am.group(2), am.group(3), day, fill_ditto, tags, names)
        errors.extend(Problem(line_no, msg) for msg in entry.issues)
        day.entries.append(entry)

    return ParseResult(days, errors, warnings)
