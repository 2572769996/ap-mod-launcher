## AP Mod Launcher 0.9.11

This hotfix makes skirt-length adjustments visible in the game for every supported
character and outfit.

The previous builder changed both a skirt bone’s rest position and its inverse bind pose.
Those operations cancelled during skinning, leaving the rendered skirt at its original
length. The builder now keeps the original bind poses while moving the skirt chain and its
cloth-physics rest data. Builder cache version 5 forces existing staged selections to be
rebuilt with the corrected behavior.

All rig, translation, sorting, alternate-art, and workspace-preserving update fixes from
0.9.10 remain included.
