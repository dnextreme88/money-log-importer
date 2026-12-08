# CI tests on pull requests + README image links

**Executed:** 2026-12-08
**Branch:** `chore/20261208-ci-and-readme-links`

## Context
- The README's three screenshots pointed to `docs/*.png`, but the images live in `docs/assets/`, so they showed as broken images on GitHub.
- The unit tests (`tests/`) only ran by hand. Pull requests to `main` should be tested automatically and blocked from merging until the tests pass.

## Changes
- [README.md](../../README.md): changed the image paths from `docs/` to `docs/assets/`:
  - `screenshot-main.png`
  - `screenshot-tags.png`
  - `screenshot-proper-names.png`
- [.github/workflows/tests.yml](../../.github/workflows/tests.yml): a GitHub Actions workflow that runs `python -m unittest discover -s tests -t .` on Windows with Python 3.14 (the version the build uses). It runs on every pull request to `main` and every push to `main`. The tests use only the standard library, so nothing needs installing.
- Added this plan and the [plans index](README.md).

## Repo setting (done by the owner in GitHub, not in code)
A workflow only reports pass/fail. Merges are blocked by a branch protection rule on `main` (Settings → Rules → Rulesets, or Settings → Branches):
- Require a pull request before merging.
- Require status checks to pass, and add the `tests` check. It only appears in the list after the workflow has run once, i.e. after this PR is opened.
- Optionally block force pushes and deletions of `main`.

Owner approval: GitHub doesn't let a PR author approve their own PR. PRs opened from the owner's account (including ones Claude opens through `gh`) can't get the owner's approval. So "require 1 approval" would block every such PR unless the owner is allowed to bypass the rule. Requiring a PR plus passing checks, merged by the owner, is enough to keep untested code out of `main`.

## Out of scope
- `docs/assets/about.png` and `docs/assets/proper-names-window.png` aren't referenced in the README and are left as is.

## Verification
- Tests pass locally with the same command the workflow uses.
- On the PR, the `Tests` workflow runs and passes, and the README images render in the PR's file view.
