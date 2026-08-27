"""Rocket Linux dependency inventory: runtime, build-only and bootstrap."""

from __future__ import annotations

from yoctowizard.catalog import BASIC_PACKAGES, CatalogEntry, package_in_image


def git_recipe(name: str, local: bool = False) -> str:
    return name if local else f"git-{name}"


def runtime_entries() -> list[CatalogEntry]:
    return [p for p in BASIC_PACKAGES if p.need == "runtime"]


def build_entries() -> list[CatalogEntry]:
    return [p for p in BASIC_PACKAGES if p.need == "build"]


def factory_entries() -> list[CatalogEntry]:
    return [p for p in BASIC_PACKAGES if p.need == "factory"]


def inventory() -> dict:
    """JSON-serializable map for GitHub + mapping-report."""
    def row(p: CatalogEntry) -> dict:
        provenance_class = {
            "build": "build-only",
            "factory": "bootstrap",
        }.get(p.need, "runtime")
        return {
            "name": p.name,
            "git_recipe": None if p.need == "factory" or p.build == "kernel" or p.build == "busybox" else git_recipe(p.name, p.local),
            "version": p.version,
            "need": p.need,
            "provenance_class": provenance_class,
            "role": p.role,
            "url": p.url,
            "tarball": p.tarball,
            "in_image": package_in_image(p),
            "note": _note(p),
        }

    return {
        "policy": (
            "Poky/OpenEmbedded is build machinery. Runtime migration is fail-closed: "
            "only validated git-<name> recipes may replace target providers. "
            "runtime-provenance.json records temporary bootstrap exceptions."
        ),
        "runtime": [row(p) for p in runtime_entries()],
        "build": [row(p) for p in build_entries()],
        "factory": [row(p) for p in factory_entries()],
    }


def _note(p: CatalogEntry) -> str:
    if p.need == "factory":
        return "Bootstrap boundary: requires a dedicated Rocket adapter before replacement."
    if p.need == "build":
        return "On git as spec+SOURCES. Cross recipes use OE *-native (host tools)."
    if p.local:
        return "Built from git and installed on rocket_linux."
    if p.build == "busybox":
        return "On git as spec+SOURCES. Not installed (GNU userland, not busybox)."
    return "Built as git-<name>; selected into the image only after adapter validation."
