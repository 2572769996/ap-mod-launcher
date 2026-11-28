## AP Mod Launcher 0.9.10

This release fixes the body01/body02/body03 editor rigs and restores reliable English
translation updates.

- Pengpeng, Peipei, and Nono now open upright in rest pose. Motion previews are retargeted
  to each body’s rest axes and unsafe poses are rejected instead of being saved.
- Chest sliders now work on bodies without breast bones, including Abby, Luruka, and
  Mitty. The geometry fallback moves outfit surfaces without pulling head or hair meshes.
- Controls are capability-aware. Luruka no longer displays a nonfunctional skirt slider,
  while Mitty retains her skirt controls; unsupported native chest physics is identified.
- Minamoto Chiyo (alt) follows regular Chiyo’s background art.
- “Edit a character” is sorted alphabetically.
- English data is included in both source and release downloads. The packaged `english`
  folder is preferred, with automatic fallback to an existing `workspace/english`.
- A transactional in-place updater replaces only changed program files and preserves the
  complete workspace, including prepared characters, edits, mods, presets and settings.
- Character Transparency remains one global switch for every character.

Updating launcher code does not rebuild the character library. A game scan is only
required when the installed game files themselves changed.
