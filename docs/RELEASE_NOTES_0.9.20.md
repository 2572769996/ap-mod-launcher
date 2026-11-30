## AP Mod Launcher 0.9.20

This release makes physics settings show up in the editor's test animation right away.

- **The test animation follows your physics settings while it plays.** Before, a changed
  setting only showed after pressing Play again, so the sliders seemed to do nothing. Now a
  changed physics setting, jiggle zone, motion or speed updates the playing animation after
  a moment, and it keeps playing from the same frame.
- **The physics panel shows how far the selected part moves** in the playing animation, for
  example "In Run: moves up to 0.9 mm".
- At the game's own settings the chest barely moves (about 1 mm when running), because it
  feels only 10% of the body's movement. Lowering Strength or raising Firmness makes little
  visible difference there: raise **Sway** to make the chest move, then tune the rest.

All changes from 0.9.17 to 0.9.19 remain included.
