# Money Log Importer

**Turn messy, months-old money notes into clean spreadsheet rows in seconds.**

Money Log Importer is a small desktop app for anyone who writes down spending as they go: a quick note on a phone, a line in a text file, a scribble after every jeep ride. You paste those notes into the app and get back neat, validated rows that drop straight into your monthly Excel sheets. You don't need to re-type anything or rebuild the day from memory.

![Money Log Importer: paste your log on the left, check the preview on the right, copy into Excel](docs/assets/screenshot-main.png)

---

## Why this exists

Writing down every expense is easy. Turning weeks of those notes into a proper ledger is not. It usually means:

- re-typing every amount, place and person by hand
- working out which category each line belongs to
- fixing inconsistent spelling: *camp 8*, *Camp 8*, *CAMP 8*
- remembering who "with the same person" referred to three lines ago
- catching typos before they quietly break your totals

Money Log Importer handles all of that. You keep writing logs in a fast shorthand, and the app turns them into exactly the rows your workbook expects. It checks every line along the way and points out anything that needs your attention. A backlog that would take an evening to enter by hand takes a few minutes.

## Features

- **Paste and preview.** Paste a whole backlog, or open a `.txt` file, and see every row as it will appear in Excel, updated as you type.
- **Copy straight into Excel.** One click copies a month of rows in your sheet's exact column layout. On Windows, the non-money logs column pastes already **bolded**.
- **Automatic transaction tags.** You never type a tag. `pig out korean grill dine-in` becomes *Food (Dine-in)*, `red green peppers takeout` becomes *Food (Take-out)*, `fare camp 8 to town` becomes *Fare*, and `bpi atm withdrawal` becomes *Withdraw*. The tag word is then removed from the description (`Pig out korean grill`, `Camp 8 to Town`, `BPI ATM`), so you don't have to delete it in the sheet. If the app can't place a line, it falls back to *Misc*.
- **Word wrapping.** Long log lines wrap in the paste box (on by default). Turn it off with the **Word wrapping** checkbox above the preview.
- **Easy-to-read preview.** Money in is green, and spending of ₱1,000 or more is red. Tick **Show decimals (.00)** to write every amount with two decimals (`-95.00`, `100.00`), in the preview and in what you copy.
- **Safe Clear.** The **Clear** button asks before it empties the Input box.
- **Your own tags and keywords.** Add tags like *Subscriptions* and teach the app that `netflix` and `spotify` belong to it.
- **Consistent proper names.** Define places and names once (*Camp 8*, *Town*, *GCash*), and they're written the same way everywhere, however they were typed.
- **Built-in checks.** A missing description, an invalid type, a stray `)`, a `"` with nobody to copy, a line outside any date: each one appears in a Problems list. Click a problem to jump to its line. Copying stays locked until everything checks out.
- **Shortcuts for fast logging.** Write `XXX` to leave a part blank, and `"` to reuse the last person you were with that day.
- **Remembers your work.** Your draft, tags, proper names and settings are saved automatically between sessions.

## Getting started

### Windows (recommended)

1. Install **Python 3.9+** from [python.org](https://www.python.org/downloads/). On the installer's first screen, tick **"Add python.exe to PATH"**.
2. Clone or download this repository.
3. Double-click **`build-exe.bat`**. It builds `Money Log Importer.exe` and puts a copy on your Desktop.

From then on, double-click the .exe to open the app; Python isn't needed to run it. The first time you open it, Windows SmartScreen may warn about an unsigned app. Click **More info → Run anyway**.

### Updating

**Help → Check for Updates…** asks GitHub for the latest release. If there's a newer one, it asks first, then shows a small *Downloading…* window whose bar fills as the new `.exe` downloads. When it's done, click **Restart Now**; the app reopens as the new version and tells you *Updated to V2.0*. Your tags, names and settings are kept. This needs an internet connection; when you're offline it just tells you it couldn't reach GitHub and nothing changes. You can also download the `.exe` yourself from the [Releases page](https://github.com/dnextreme88/money-log-importer/releases).

### Run from source (any OS)

```bash
python main.py
```

The app only uses the Python standard library (tkinter), so there's nothing to `pip install`. On Linux, you may need `sudo apt install python3-tk`.

## Writing your log

```
10/24/26:
*did not receive change*
-15(fare camp 8 to town)
-15(fare town to camp 8 - abee)
-2309(pig out korean grill house dine-in - ")
-320(red green peppers takeout - XXX - card)
200(received from buyer //item was claimed on March 28// - abee)
```

Each day starts with its date (`MM/DD/YY:`). Every line after it is either a **money entry** or a **non-money log**.

**Money entries** use this format:

```
<amount>(<description> //<non-money log for this row>// - <to whom / with> - <transaction type>)
```

| Part | Required? | What it does |
|---|---|---|
| `amount` | Yes | `-` is money out. `+` or no sign is money in. Shown with thousands separators (`-45,313`). |
| `description` | Yes | What the money was for. Proper names are fixed (see below), then only the first letter is capitalized; the rest stays as you wrote it. |
| `//non-money log//` | No | A note that belongs to this exact row, e.g. `+280(received //item was claimed on March 28//)`. It goes in that row's *Non-Money Logs* cell. |
| `to whom / with` | No | Always written as a proper name (`sir jAmEs` → `Sir James`). `"` copies the last one from the same date. |
| `transaction type` | No | `card`, `cash` or `online` (`gcash` and `maya` also mean online). Empty or `XXX` means **Cash**. |

`XXX` means "leave this blank" in any position. For example, `-320(red peppers - XXX - card)` sets the type without naming anyone. As a shortcut, `-320(red peppers - card)` works too.

A spaced ` - ` always separates the parts. To keep a dash as text, wrap it in `\\`, the same way `//` wraps a non-money log. Anything between two `\\` is kept as written, so you can wrap just the dash or a whole phrase:

- `-447(Grabfood Macsbox delivery (paid via GCash \\-\\ 250th delivery))`
- `-447(Grabfood Macsbox delivery (\\paid via GCash - 250th delivery\\))`

Both give the description *Grabfood Macsbox delivery (paid via GCash - 250th delivery)*. A dash without spaces (`t-shirt`, `camp 8-town`) needs no wrapping.

**The transaction tag is worked out for you** from the description. The words in the first four rows are also **removed from the description** when previewed or copied, so `-500(BPI ATM withdrawal)` becomes *Withdraw* with description `BPI ATM`. (If nothing would be left, as in `-15(fare)`, the description is kept as is.) These are ordinary keywords you can change in **Manage → Transaction Tags**.

| If the description contains… | Tag | Word removed? |
|---|---|---|
| `dine-in` / `dine in` | Food (Dine-in) | Yes |
| `takeout` / `take-out` / `take out` | Food (Take-out) | Yes |
| `fare` | Fare | Yes |
| `withdraw` / `withdrawal` | Withdraw | Yes |
| …other built-in rules (rent, bills, atm, grocery, medicine, salary and more), your own keywords, or a tag's name | that tag | Only if that tag has **Remove keywords from description** on |
| anything else | **Misc** | No |

**Non-money logs** go in the *Non-Money Logs* column, and come in two kinds:

- `//text//` inside a money entry belongs to **that row**, and always wins.
- `*text*` on its own line belongs to **the day**. These fill the day's other money rows in order, skipping rows that already have a `//text//`. Any left over get rows of their own with `0` in AMOUNT and TYPE.

```
10/27/26:                                       AMOUNT  DESCRIPTION            NON-MONEY LOGS
*non-input 1*                                   280     Received               Received from Buyer of …
*non-input 2*                                   -15     Camp 8 to Town         Non-input 1
+280(received //Received from Buyer of …//)  →  1,080   Received               Non-input 2
*non-input 3*                                   0                              Non-input 3
-15(fare (camp 8 to town))
+1080(received - Abee)
```

The full reference is in the app under **Help → Log Format**, and a short version is always visible above the Problems list.

## Managing transaction tags

![Manage → Transaction Tags](docs/assets/screenshot-tags.png)

The app comes with 13 tags: Deposit, Fare, Food (Dine-in), Food (General), Food (Take-out), Grocery, Health & Welfare, House Bills, Misc, Purchases, Rent, Revenue and Withdraw.

Open **Manage → Transaction Tags** to:

- **Add a tag.** Type a name (e.g. *Subscriptions*) and click **Add new tag**. Any description that contains the tag's name now gets that tag.
- **Teach the app keywords.** Give any tag comma-separated keywords, such as `netflix, spotify` → *Subscriptions* or `tiong san` → *Grocery*. A description containing one of your keywords gets that tag. Your keywords are checked before the built-in rules. Fare, Food (Dine-in), Food (Take-out) and Withdraw start with their keywords already filled in.
- **Remove keywords from the description.** Tick **Remove keywords from description** on a tag, and its keywords are taken out of matching descriptions (`netflix premium` → `Premium`). It's on for Fare, Food (Dine-in), Food (Take-out) and Withdraw, and off for everything else. The list shows `(removed)` next to those keywords, and the **STATUS** column says whether a tag is built-in, added or the default.
- **Edit or remove tags.** Tags you added can be renamed or removed. Built-in tags can't be renamed, but they can be removed. *Misc* always stays, because it's the fallback.
- **Start over.** **Restore the original tags** brings back the defaults.

Changes are saved immediately, and **Help → Transaction Tags** always shows the current list.

## Managing proper names

![Manage → Proper Names](docs/assets/screenshot-proper-names.png)

Place names and people's names tend to get typed a dozen different ways. **Manage → Proper Names** fixes them wherever they appear in descriptions, non-money logs and the *To whom / with* column. Matching ignores capitalization and only matches whole words.

| Column | Meaning |
|---|---|
| **String** | What to look for, in any capitalization (`camp 8`, `cAmP 8`, `CAMP   8`). |
| **Match criteria** | **Capitalize every word** (`tiong san` → `Tiong San`), **Capitalize all** for acronyms (`bpi` → `BPI`), or **Custom** for anything else (`gcash` → `GCash`, `This is A Location` → `This is a location`). |
| **Final string** | What appears in the preview and in Excel. It's filled in automatically for *Capitalize every word* and *Capitalize all*, and you can edit it for *Custom*. |
| **Status** | *built-in* (Camp 8 and Town) or *added*. |

## Copying into Excel

The copied rows match this column layout:

| DAY | AMOUNT | TRANSACTION TYPE | TRANSACTION TAG | DESCRIPTION | NON-MONEY LOGS FOR THIS DAY (in bold) | TO WHOM / WITH |
|---|---|---|---|---|---|---|

1. Pick the month in **Copy Rows**. Each month is copied separately, because each month is its own sheet.
2. Click **Copy rows**.
3. In that month's sheet, click the first empty **DAY** cell and press **Ctrl+V**.

The preview is the source of truth: what you see is exactly what gets pasted. DAY appears only on each day's first row. A row's own `//text//` log stays on that row. Leftover `*text*` logs get extra rows with `0` in AMOUNT and TYPE. The same copy also pastes into Google Sheets.

## Where your data is saved

Everything (your current draft, tags, keywords, proper names and settings) is saved to one file:

```
C:\Users\<you>\.money-log-importer.json      (Windows)
~/.money-log-importer.json                   (macOS / Linux)
```

**Help → About** shows the exact location on your machine, along with the app version. Copy this file to move your setup to another computer. Delete it to start fresh.

## Project structure

```
main.py                 entry point
moneylog/parser.py      log format, validation, tag detection, proper names
moneylog/output.py      builds the Excel rows and the clipboard (tab-separated text + HTML with bold)
moneylog/app.py         the desktop app (tkinter)
moneylog/updater.py     Help → Check for Updates (GitHub Releases)
tests/                  unit tests
build-exe.bat           one-click Windows build (PyInstaller)
.github/workflows/      tests on PRs; release.yml publishes a release on every merge
app.ico                 app icon
docs/                   screenshots
```

## Releases

Every pull request merged into `main` is released automatically ([release.yml](.github/workflows/release.yml)): GitHub builds the `.exe` and publishes it as a release, with one bullet per PR commit as the notes:

```
* fix: handle empty log file ([abc1234](…/commit/abc1234…)) by dnextreme88 in #12
```

The hash links to the commit, and GitHub links `#12` to the PR.

| PR description | Release | Example |
|----------------|---------|---------|
| anything (default) | **major**: next whole number | `V1.0` → `V2.0` |
| contains `minor release` | **minor**: same major, next minor | `V2.0` → `V2.1` |

The first release is `V1.0`. Use a **major** release for new features or changes in how the app behaves; write `minor release` in the PR description for small fixes, tweaks and docs. Local `build-exe.bat` builds show version `dev`.

## Running the tests

```bash
python -m unittest discover -s tests -t .
```
