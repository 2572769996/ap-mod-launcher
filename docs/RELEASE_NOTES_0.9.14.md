## AP Mod Launcher 0.9.14

This release fixes `Decompression failed: corrupt input or insufficient space in
destination buffer` after game updates.

The asset catalog previously treated a pack as unchanged when its filename still
existed. The game can replace the contents and bundle offsets of a pack without changing
that name. Reading an old offset from the replaced pack then presented unrelated bytes to
the LZ4 decoder, causing the reported error in English UI text, transparency, or model
paths.

- Catalog validity now uses the current manifest's pack size and CRC, not filenames alone.
- The index records each pack's manifest identity, so future same-name replacements are
  detected reliably.
- Existing indexes are migrated in place. Their bundle layouts are compared with the
  current manifest, unchanged packs are kept, and only changed or newly added packs are
  scanned again.
- Retired pack records are removed during migration instead of accumulating indefinitely.
- Catalog checks use the original manifest while a mod is installed, so temporary patched
  sizes never look like a game update.

On the production-sized legacy index used for validation, 9,347 unchanged packs were
preserved and one changed pack was rescanned. The full 402,779-bundle catalog was repaired
without rebuilding the character library.
