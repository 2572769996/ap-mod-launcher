## AP Mod Launcher 0.9.15

This release fixes the Windows drag-and-drop updater.

The update batch file passed its own directory with a quoted trailing backslash. Windows
treated that backslash as escaping the closing quote, merged the two paths, and started
the updater without its required target argument. It then printed:

`update_install.py: error: the following arguments are required: target`

- Dragging an existing launcher folder onto `Update existing install.bat` now passes both
  paths correctly, including paths containing spaces.
- The updater continues to replace only launcher program files and preserve the target's
  entire `workspace`, including character edits and presets.
- A regression test now guards the Windows command-line quoting rule.
