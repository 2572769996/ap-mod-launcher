## AP Mod Launcher 0.9.21

This release fixes the shape problems a tester found across many characters and adds a
second English translation: kowa-lski's Azur EN Patch.

### English: choose your translation

- Under **English translation** you now choose **Launcher translation** (the community
  translation by acedus and phist_, patched into the game files as before) or
  **Azur EN Patch by kowa-lski** (<https://gitlab.com/kowa-lski/azur-en-patch>), a more
  complete translation with better names and terms. All credit for that translation goes
  to kowa-lski.
- The Azur EN Patch runs inside the game. When you press Start, the launcher starts the game
  and loads the patch's DLL into it (DLL injection, the way XXMI mods are loaded). The game
  files stay original. **F9** switches between English and Japanese while you play. The
  patch checks that it fits the game version and leaves the game in Japanese if it does
  not.
- The newest release of the patch comes with the launcher, unmodified, with its licence and
  source code. When you choose the patch, the launcher also looks for a newer release
  (Settings > Azur EN Patch > Check for update). Every release is checked against
  kowa-lski's signature before it is used.
- **Warning:** the game's anti-cheat (ACE) could detect a DLL loaded into the game. The
  launcher asks before you use the patch the first time. Use it at your own risk. With the
  launcher translation, or with English switched off, nothing is loaded into the game.

### Body

- **Chest Size now goes down to 0 (flat).** Below the game's size the breast now flattens
  towards the chest under it instead of shrinking from below, so the rib cage no longer
  caves in (Luruka below 0.6, Mitty just below 1). Clothes stay on top of the skin down to
  0. One limit: where a dress falls straight down from a large bust (Lan Xiangzi), the
  dress below the bust stays out at the lowest sizes.
- **Hair, ears and tails no longer change with the sliders**, for example Luruka's hair
  ornaments with Chest Size or Terara's tail with Butt Size.
- **Small ornaments keep their shape.** The female player character's neck talisman,
  Anais's bell and similar pieces move as one with the body instead of stretching.
  Ornaments in the middle of the chest, such as a ribbon or a bell, stay in the middle.
- **Clothes hanging behind the body follow it** when Butt Size changes (Anais, the female
  player character, Luruka). Where the body grows into hanging pieces, they are pushed out.
- **Butt Size fills out the back of the thighs less at large sizes**, so the legs no longer
  look swollen.
- **Thighs change evenly.** Raising or lowering Thighs a lot no longer leaves a dent or step
  in the inner thigh (the female player character, Luruka, Mitty, Han Youyou, Anais).
- **Mitty's top no longer folds into itself** with a high Height and Lift and a low
  Softness.
- Chest Softness, Lift, Fullness, Spread, Spacing and Height can be typed up to twice their
  slider range. The slider range itself is unchanged.

### Clothes

- **Skirt length now goes down to 0.1.** A skirt whose bones start at the waist, like
  Terara's, now shortens from below instead of moving up into the torso, and a bell hanging
  on the skirt (Anais's) stays where it is. The game's skirt physics bones are shortened the
  same way.
- **Remove single pieces of an outfit** in the editor's Accessories panel. When one mesh
  holds several pieces, each can be removed on its own: removing Luruka's cloak now keeps
  her ears.
- The editor now hides sliders that cannot change the opened outfit: Skirt length on a
  skirt without length bones (Katal's), and the belly Roll on a flat belly (Peipei's).

Edits you saved before this version keep their old shape in the game. To get these fixes,
open the edit with its pencil in the launcher and press Save.

All changes from 0.9.17 to 0.9.20 remain included.
