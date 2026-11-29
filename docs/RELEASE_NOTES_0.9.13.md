## AP Mod Launcher 0.9.13

This release makes repeated launches substantially faster and fixes two client-version
compatibility problems reported by players.

- Model edits now have independent, content-addressed build caches. Changing one skin
  rebuilds that skin only; unchanged skins reuse their already encrypted bundles. Every
  cache entry is checked against both the edit files and the original game bundles before
  use. Edits that happen to share a Unity bundle are detected and combined safely.
- The global Character Transparency change now preserves opaque bytes appended to UnityFS
  bundles by some client installations. Those bundles no longer fail with
  `trailing bytes after blocks`.
- Dialogue translations tolerate client updates that split a translated paragraph into
  separate strings or change its whitespace and line breaks. Ambiguous split-line aliases
  are deliberately left untranslated rather than guessed.
- The cached English text-pack location is now verified against a stable fingerprint of
  the actual pack, preventing an old `.text-pack.json` from selecting replaced game data.

All body-rig, animation, skirt-length, translation packaging, and update-preservation fixes
from 0.9.10 through 0.9.12 remain included.

