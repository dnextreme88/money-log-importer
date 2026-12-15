# Auto releases on merge + Help → Check for Updates

## Context
The app ships as a single PyInstaller `.exe` (`build-exe.bat`) that each user builds locally. There are **no GitHub Releases yet**, so there is nothing for the app to download. Goal:
1. Every PR merged into `main` automatically builds the `.exe` and publishes a GitHub Release tagged `V<major>.<minor>`.
2. `Help → Check for Updates…` asks GitHub for the latest release and, if it is newer, downloads it, replaces the `.exe` and restarts.

No new dependencies: `urllib.request` + `json` from the stdlib (the repo is public, so no token is needed).

## Working mode
Do all of the work under the `/ponytail:ponytail` skill (full level): stdlib only, the smallest complete change, a test for the new version and update logic, and `shortcut:` comments for known limits.

## Branch
Pull `main`, branch `feature/20261215-check-for-updates`. Save this plan as `docs/plans/20261215-check-for-updates.md` + an entry in `docs/plans/README.md`.

## Versioning rules (the release tag is the source of truth)
- Tag and release title: `V1.0`, `V2.0`, `V2.1`, …
- Default: **major** release → `V{major+1}.0`.
- PR description contains `minor release` (case-insensitive) → **minor** release → `V{major}.{minor+1}`.
- No release yet → the first one is `V1.0`.
- Release notes = the PR's commits, one per line: `<commit title> (<short hash>)`, using git's default short hash (`%h`, usually 7 characters). Merge commits are left out.

## Changes

### 1. `.github/workflows/release.yml` (new)
- `on: pull_request: types: [closed], branches: [main]`, job `if: github.event.pull_request.merged == true`, `runs-on: windows-latest`, `permissions: contents: write`, `concurrency: release` (two quick merges can't both claim the same tag).
- `actions/checkout@v4` at the merge commit with `fetch-depth: 0` (needs the tags and history).
- Work out the next version (bash step): latest tag from `git tag -l "V*" --sort=-v:refname | head -1`, then the rules above, reading the PR body from `github.event.pull_request.body` (passed through `env`, not inlined, so the text in a PR body can't inject shell commands).
- Notes: `git log --no-merges --format="%s (%h)" <merge_commit_sha>^1..<merge_commit_sha>` → `notes.md` (exactly this PR's commits, merge or squash).
- Stamp the version into the build only: write `__version__ = "V2.0"` to `moneylog/__init__.py` in the CI checkout (not committed).
- Build with the same PyInstaller command as `build-exe.bat`.
- `gh release create V2.0 "dist/Money Log Importer.exe" --title V2.0 --notes-file notes.md --target <merge_commit_sha>`.

### 2. `moneylog/__init__.py`
`__version__ = "dev"`. Releases stamp the real number; local `build-exe.bat` builds show "dev", and any release counts as newer than them.

### 3. `moneylog/updater.py` (new, ~50 lines, no Tk)
- `parse_version("V2.1") -> (2, 1)`; anything else (e.g. `"dev"`) → `(0, 0)`. `is_newer(latest, current)`.
- `latest_release() -> (tag, exe_url, html_url)` from `https://api.github.com/repos/dnextreme88/money-log-importer/releases/latest` (10 s timeout, `User-Agent: money-log-importer`), picking the asset that ends in `.exe`.
- `install(exe_url, progress) -> Path` (only when `sys.frozen`): download in 64 KB chunks, calling `progress(bytes_done, bytes_total)` (from `Content-Length`) after each, to `<exe>.new` next to the running exe, rename the running exe → `<exe>.old` (Windows allows renaming a running exe), rename `.new` → the original name. On any failure, put the `.old` back and delete `.new`, so you are never left without a working exe.
- `cleanup_old()`: delete a leftover `<exe>.old` at startup (errors ignored).

### 4. `moneylog/app.py`
- `_build_menu`: add `Check for Updates…` to Help, directly below About (the last item in the menu).
- `_check_updates()`: the network call runs in a `threading.Thread`, and the result comes back through `root.after`, so the window never freezes. Then:
  - offline / GitHub unreachable → `showerror("Couldn't reach GitHub. Check your internet connection and try again.")`. Nothing else changes.
  - up to date → `showinfo("You're on the latest version (V2.0).")`.
  - newer, running as `.exe` → `askyesno("V2.1 is available (you have V2.0). Download it now?")` → `install()` in a thread.
  - while downloading: a small modal *Downloading V2.0… / Please wait while the update downloads.* window; the progress bar's block fills left to right with the bytes downloaded (a 100 ms `after` loop reads the thread's progress, so Tk is only touched on its own thread). The window can't be closed mid-download.
  - download finished: the window says *V2.0 has been downloaded. Restart the app to finish updating.* and waits for a **Restart Now** click; nothing restarts on its own. Restart Now (or the window's X, since the old exe is already swapped out) closes this window, launches the new exe and calls `_close()` (which saves settings).
  - download failed → *The update couldn't be installed, so nothing was changed.*
  - after restart: the new exe is launched with `--updated` and `PYINSTALLER_RESET_ENVIRONMENT=1` (so the onefile bootloader treats it as a fresh app), and `main()` shows *Updated to V2.0*.
  - no release published yet (HTTP 404) → *No release has been published yet.*
  - newer, running from source (`python main.py`) → offer to open the release page in the browser (`webbrowser.open`); no self-replace.
- `main()`: call `updater.cleanup_old()` before `App(root)`.

### 5. `README.md`
- **Releases** section: every merged PR is a release; major by default; write `minor release` in the PR description for a minor one; examples (`V1.0 → V2.0`, `V2.0 → V2.1` with "minor release").
- **Updating** note: Help → Check for Updates (needs internet), or download the `.exe` from the Releases page.
- Add `moneylog/updater.py` and `release.yml` to the file list.

### 6. `tests/test_updater.py` (new)
`parse_version` / `is_newer` (`V1.10 > V1.9`, `V2.0 > V1.9`, equal, `dev`), and asset picking from a canned API JSON dict, and `install()` with a fake download: the new exe is swapped in and progress reaches `(total, total)`; a failed download leaves the old exe untouched.

## Verification
- `python -m unittest discover -s tests -t . -v`.
- `python main.py` → Help → Check for Updates: with no release yet, a clean message, not a crash; with Wi-Fi off, the "couldn't reach GitHub" message.
- Demo run (real app, pretend V2.0 release and 6-second fake download): reviewed the question, the filling bar, the Restart Now step and the *Updated to V2.0* message.
- Merging this PR creates `V1.0` with the `.exe` attached and the commit list as notes.
- End to end: open the V1.0 exe after a second (test) release exists → it downloads, restarts, About shows the new version, and the `.old` file is gone on the next start.

## Not doing
Automatic check on startup, code signing (SmartScreen may still warn on the new exe), cancelling a download, an MB/percent label under the bar, checksum checks beyond HTTPS from github.com.
