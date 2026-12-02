## AP Mod Launcher 0.9.23

This release fixes the Azur EN Patch, which did not translate the game when started from
the launcher.

On 0.9.22, press **Update** in the banner at the top of the launcher. On 0.9.21 or older,
download `AP-Mod-Launcher-0.9.23.zip` and drag your launcher folder onto
`Update existing install.bat` in it.

### Fixed: the Azur EN Patch did not load

- With the Azur EN Patch chosen, the game stayed Japanese and the launcher said "The game
  closed before the English patch confirmed its text hooks."
- The cause: the game needs administrator rights. Started without them, it closes and
  starts itself again as administrator. The launcher had already loaded the patch into the
  process that closed. The official launcher and kowa-lski's own launcher start the game
  as administrator, which is why the patch works there.
- The launcher now also starts the game as administrator when you use the Azur EN Patch.
  Windows asks whether AP Mod Launcher may make changes: choose **Yes**. The game asked
  for the same rights before.
- If you choose **No**, the game starts in Japanese without the patch.
- The launcher also no longer mistakes the anti-cheat's protection of the game for the
  game closing.

With the launcher translation, or with English switched off, nothing changes.

The release includes the Azur EN Patch's newest signed release (25).

All changes from 0.9.17 to 0.9.22 remain included.
