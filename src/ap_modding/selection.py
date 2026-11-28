"""Build one installable set from any combination of model mods plus the English layer."""

from __future__ import annotations

import shutil
from pathlib import Path

from ap_modding.assets import AssetLoader
from ap_modding.catalog import current_manifest
from ap_modding.english import PROGRAM_DATA, apply_english, resolve
from ap_modding.installation import GameInstall
from ap_modding.modbuild import ModBuilder
from ap_modding.patchset import PatchSet, rebuild_bundles

WORKSPACE = Path("workspace")
DEFAULT_CATALOG = WORKSPACE / "catalog.sqlite"
DEFAULT_MODS = WORKSPACE / "mods"
# The translation ships with the program (not in the workspace, which people copy from
# an older version when they update).
DEFAULT_ENGLISH = PROGRAM_DATA
DEFAULT_STAGING = WORKSPACE / "staging" / "current"
# Stored with every build: a build made by an older version of these tools is never reused
# (raise it whenever the files the builder writes change).
BUILDER = 5


def list_mods(mods_dir: Path = DEFAULT_MODS) -> list[Path]:
    """Every edit (mod folder); not the editor's half-swapped <name>.saving / <name>.old."""
    return sorted(
        p
        for p in Path(mods_dir).glob("*")
        if (p / "mod.json").exists() and p.suffix not in (".saving", ".old")
    )


def edited_parts(mod: dict) -> set[str]:
    """Parts a mod changes (not merely shows): edits, jiggle bones and skirt go to the outfit."""
    parts = {e["part"] for e in mod.get("edits", [])}
    if mod.get("jiggle") or mod.get("skirt_length"):
        parts |= {p for p in mod.get("parts", []) if "_cloth_" in p}
    return parts


def share_parts(builder, owners: dict, log=print) -> None:
    """Two mods may not change the same outfit. Face and hair parts are shared by a
    character's skins: the first mod that changes one keeps it, later ones leave it."""
    mod = builder.mod
    for part in sorted(edited_parts(mod) & set(owners)):
        if "_cloth_" in part:
            raise ValueError(f"{builder.dir.name} and {owners[part]} both change {part}")
        mod["edits"] = [e for e in mod["edits"] if e["part"] != part]
        mod.get("present_meshes", {}).pop(part, None)
        name = part.rsplit("/", 1)[-1].replace("_lod0.asset", "")
        log(f"  {name} is shared with {owners[part]}: using that mod's version")


def build_selection(
    install: GameInstall,
    mod_dirs: list[Path],
    english: bool,
    staging: Path = DEFAULT_STAGING,
    catalog: Path = DEFAULT_CATALOG,
    english_dir: Path | None = None,
    log=print,
    remove: tuple = (),
) -> dict:
    """remove: "skirt" and/or "tail" to take them off every mod in this selection, "fade"
    to keep every character visible when the camera looks up from below."""
    loader = AssetLoader(install, catalog)
    patch = PatchSet(install)
    builders, parts_owner = [], {}
    for mod_dir in mod_dirs:
        log(f"Building {mod_dir.name} ...")
        builder = ModBuilder(loader, mod_dir)
        # Character Transparency is the launcher's one switch (below), never set per edit
        builder.mod.pop("remove_fade", None)
        for keyword in remove:
            if keyword != "fade":
                builder.mod[f"remove_{keyword}"] = True
        share_parts(builder, parts_owner, log)
        builder.build()
        for part in edited_parts(builder.mod):
            parts_owner.setdefault(part, mod_dir.name)
        builders.append(builder)
        for note in builder.report.meshes:
            flags = ", ".join(
                k if isinstance(note[k], bool) else f"{k} {note[k]}"
                for k in ("moved", "skinned", "removed")
                if k in note
            )
            log(f"  {note['part']}: {note['mesh']} ({flags})")
        for note in builder.report.notes:
            log(f"  {note}")
    if "fade" in remove:  # One global switch, independent of editable body types.
        log("Character Transparency off for all characters ...")
        everyone = ModBuilder(
            loader,
            None,
            {"name": "no transparency", "parts": [], "edits": [], "remove_fade": True},
        )
        everyone.build()
        for note in everyone.report.notes:
            log(f"  {note}")
        builders.append(everyone)
    if builders:
        refs = set()
        for builder in builders:
            refs |= builder.save_trees()
        log(f"Re-encrypting {len(refs)} bundles ...")
        new_bundles = rebuild_bundles(loader, refs)
        packs: dict = {}
        for ref, data in new_bundles.items():
            packs.setdefault(ref.file(install), {})[ref.offset] = data
        for target, replacements in packs.items():
            patch.splice(current_manifest(install), target, replacements, owner="model mods")
    if english:
        if english_dir is None:
            status = resolve(install)
            if not status.enabled or status.path is None:
                raise RuntimeError(status.reason)
            english_dir = status.path
        log("Applying the English patch ...")
        apply_english(install, english_dir, patch, log=log, loader=loader)
    if staging.exists():
        shutil.rmtree(staging)
    selection = {
        "mods": [d.name for d in mod_dirs],
        "english": english,
        "remove": list(remove),
        "builder": BUILDER,
    }
    plan = patch.stage(staging, selection)
    log(f"Staged {len(plan['files'])} files.")
    return plan
