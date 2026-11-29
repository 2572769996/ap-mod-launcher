## AP Mod Launcher 0.9.17

This release reworks the body editor: clothes and accessories now stay on the body as it
changes, the chest, belly and butt have new shape controls, several sliders go further and
the chest can get an impact jiggle of its own.

- **Clothes and accessories follow the body.** Skin, clothes, trims, frills and jewellery
  lying on each other now move together on every body slider. This fixes:
  - the gap between the cups at larger chest sizes, where the bra trim cracked away and
    skin showed between the cups;
  - jewellery, frames and frills being swallowed by a growing chest (for example Metsa's
    gold frame);
  - skin bulging over the edge of an outfit's cups.
- **Accessories ride on the belly and hips.** Belts, ropes, bags and buckles move with the
  surface they lie on and follow its curve, so a growing belly or hip no longer passes
  through them. A belt under a hanging belly goes with the skin into the fold beneath it.
- **Chest:**
  - Size works as before, from 0.6 to 2.2. The new **Larger** toggle beside it lets the
    slider go to 4 (type up to 6); there the breast keeps its round, hanging shape and grows
    as a whole.
  - **Softness**: how heavily the breasts hang. Firm breasts stay high and round; soft ones
    droop lower with a fuller lower part. 0.5 is the shape of earlier versions.
  - **Depth** (was Shape): how far the breasts project, from round and wide to deep.
  - **Roundness**: from conical (growth at the tip) to full and round, also at the sides.
  - **Fullness**: from a teardrop (fuller below) to round (fuller above).
  - **Spread**: the tips point towards each other or outward.
  - Large breasts hang slightly apart at the bottom; the cleavage stays closed.
- **Belly:**
  - A new belly shape: the belly's mass sits low. The upper belly runs back to the underbust
    along the body, and the lower belly forms a round flap that hangs over the fold and
    meets the body at a clear angle. More skin grows below the navel than above it.
  - Size now goes up to 4, and you can type up to 6.
  - **Softness**: soft bellies sit lower and hang further over the fold, at the same volume.
  - **Apron**: a flap of fat below the navel that sticks out and hangs over the fold, from
    none to a long apron; the upper belly stays where it is.
  - **Crease**: how sharply the apron folds against the body, from open and rounded to a
    tight fold with the apron lying flat on the body below it.
  - **Navel**: moves the navel up or down; the belly keeps its shape.
  - **Height**: where the belly is fullest, lower or higher.
  - **Fold height** now moves the fold the belly hangs over. The crease across the belly
    that was called Fat fold is now **Roll** (with **Roll height**); it works as before.
- **Butt:**
  - Size now fills the whole buttock, up to 3 (type up to 4), and the back of the upper
    thigh fills out with it, so the butt blends into the thigh. The butt jiggle zone covers
    the whole buttock too.
  - **Upper**: where the volume sits, from low and heavy to full up top. It also works at
    the game's size.
  - **Thighs** no longer grows the buttock, so Thighs and Butt size don't overlap.
- **Jiggle: Bust.** A new jiggle zone for the chest, on top of the game's own chest physics,
  with its own settings and **Impact reach** (a short, strong shake when a foot lands or
  the body stops). It is off until you switch it on, like the other zones.
- **Higher limits:** Hip width and Thighs up to 2 (type up to 2.5), Waist 0.6 to 1.6 (0.5
  to 2), Belly width up to 2 (2.5).

Notes:
- Saved edits and presets open with their values (Larger turns on by itself for a chest
  above 2.2). An edit keeps its saved shape until you move a slider; then the new shapes
  apply. Belly and butt sizes other than 1 look different from 0.9.16. A butt jiggle zone
  added before keeps its old place until you change its Amount or switch it off and on
  again.
- Large settings update in about 0.1 s, up to 0.2 s on the most detailed models.

All fixes from 0.9.13 through 0.9.16 remain included.
