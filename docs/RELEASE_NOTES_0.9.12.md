## AP Mod Launcher 0.9.12

This hotfix restores correctly aligned game-animation previews for every supported body.

The local-space motion retargeter introduced in 0.9.10 changed the animation axes of
articulated bones. Forward leg motion became lateral motion, arms inherited incorrect
rotations, and characters appeared to float or dance. Motion previews once again apply the
game's proven per-bone world-space deltas. Clips that are globally sideways on body 01 get
one rigid whole-body orientation correction, which keeps their articulated pose intact.

The headless character validator now checks the animation axes of the hips, head, hands,
and feet for every bundled motion. All fixes from 0.9.10 and 0.9.11 remain included.
