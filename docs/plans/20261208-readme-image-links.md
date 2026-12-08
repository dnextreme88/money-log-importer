# Fix README image links

**Executed:** 2026-12-08
**Branch:** `fix/20261208-readme-image-links`

## Context
The README's three screenshots pointed to `docs/*.png`, but the images live in `docs/assets/`, so they showed as broken images on GitHub.

## Changes
- [README.md](../../README.md): changed the image paths from `docs/` to `docs/assets/`:
  - `screenshot-main.png`
  - `screenshot-tags.png`
  - `screenshot-proper-names.png`
- Added this plan and the [plans index](README.md).

## Out of scope
- `docs/assets/about.png` and `docs/assets/proper-names-window.png` aren't referenced in the README and are left as is.

## Verification
- All three referenced files exist in `docs/assets/`.
- After the push, the images render in the README on GitHub (the PR's file view).
