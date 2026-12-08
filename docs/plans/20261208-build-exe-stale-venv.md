# Fix build-exe.bat "Fatal error in launcher"

## Context
`.build-venv` was created while the project lived in another folder and was then moved. pip's `.exe` launchers (`pyinstaller.exe`, `pip.exe`) hard-code the absolute path of the Python that created them, so `pyinstaller.exe` pointed at a folder that no longer existed. `python -m venv .build-venv` does not rebuild an existing venv, so the stale launcher survived every run.

## Fix
In `build-exe.bat`, stop using the activate script and the launcher exes. Call the venv's `python.exe` by relative path and run `-m pip` / `-m PyInstaller`, so a moved venv keeps working.

## Verification
Run `build-exe.bat` with the moved `.build-venv`; all 3 steps pass and `dist\Money Log Importer.exe` is produced and copied to the Desktop.
