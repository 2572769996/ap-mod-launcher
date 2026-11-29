## AP Mod Launcher 0.9.16

This release makes the Windows updater visibly responsive and substantially faster.

- The update window now identifies the target immediately and explains that the workspace
  will be preserved.
- File-check progress is printed throughout the scan, so a slow disk or antivirus scan no
  longer looks like a frozen command window.
- Two redundant full-install hashing passes were removed. Files already verified in the
  existing installation are retained, while replacement files are verified both before
  and after staging.
- Updates remain transactional: a failed operation restores the prior program files and
  never reads, copies, removes, or modifies anything under `workspace`.
