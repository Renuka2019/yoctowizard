"""Map RPM package names to Kirkstone Yocto recipes / IMAGE_INSTALL names."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from importlib.resources import files

from yoctowizard.xml_parser import ManifestPackage

# No RPROVIDES in kirkstone poky + meta-openembedded (default kas layers).
KIRKSTONE_UNAVAILABLE = {
    "dracut": "no recipe in kirkstone; Yocto uses initramfs-framework",
    "os-prober": "no recipe in kirkstone poky+meta-oe",
    "plymouth": "not in default kirkstone layers",
    "policycoreutils": "needs meta-selinux",
    "refpolicy": "needs meta-selinux",
    "audit": "needs meta-selinux",
    "tpm2-tools": "needs meta-security",
    "tpm2-tss": "needs meta-security",
    "grub-efi": "EFI grub not used for qemux86-64 vanilla",
    "hwdata": "no recipe in kirkstone poky+meta-oe",
    "ipcalc": "no recipe in kirkstone poky+meta-oe",
    "rasdaemon": "not in default kirkstone layers",
    "rdma-core": "not in default kirkstone layers",
}

KERNEL_NAMES = {
    "kernel",
    "kernel-core",
    "kernel-modules",
    "kernel-modules-core",
    "kernel-modules-extra",
    "kernel-srpm-macros",
}

# RPM subpackage suffixes that are usually covered by the parent recipe.
_DROP_SUFFIXES = (
    "-debuginfo",
    "-debugsource",
    "-devel",
    "-static",
    "-doc",
    "-docs",
    "-langpacks",
    "-wheel",
    "-srpm-macros",
    "-rpm-macros",
    "-rpm-config",
    "-license",
    "-filesystem",
    "-common",
    "-libs",
    "-base",
    "-syntax",
    "-m4",
)


@dataclass
class MapResult:
    image_packages: list[str]
    kernel_requested: bool
    skipped: list[tuple[str, str]] = field(default_factory=list)
    mapped_from: dict[str, str] = field(default_factory=dict)


def map_packages(packages: list[ManifestPackage]) -> MapResult:
    explicit, skip = _load_tables()
    image: list[str] = []
    seen: set[str] = set()
    skipped: list[tuple[str, str]] = []
    mapped_from: dict[str, str] = {}
    kernel_requested = False

    for pkg in packages:
        name = pkg.name.strip()
        if name in KERNEL_NAMES:
            kernel_requested = True
            skipped.append((name, "handled by linux-vanilla-5.14 recipe"))
            continue
        if name in skip:
            skipped.append((name, skip[name]))
            continue
        if name.startswith("perl-"):
            _add(image, seen, mapped_from, name, "perl")
            continue

        mapped = explicit.get(name)
        if mapped:
            _add(image, seen, mapped_from, name, mapped)
            continue

        collapsed = _collapse(name)
        if collapsed in skip:
            skipped.append((name, skip[collapsed]))
            continue
        if collapsed in explicit:
            _add(image, seen, mapped_from, name, explicit[collapsed])
            continue
        if collapsed != name:
            # Conservative: only auto-keep well-known collapsed names if explicit.
            skipped.append((name, f"collapsed to '{collapsed}' but no Kirkstone recipe mapping"))
            continue

        skipped.append((name, "no vanilla Kirkstone mapping"))

    kept: list[str] = []
    seen_kept: set[str] = set()
    for recipe in image:
        if recipe == "vim-tiny":
            recipe = "vim"
        reason = KIRKSTONE_UNAVAILABLE.get(recipe)
        if reason:
            skipped.append((recipe, reason))
            continue
        if recipe not in seen_kept:
            seen_kept.add(recipe)
            kept.append(recipe)

    return MapResult(
        image_packages=sorted(kept),
        kernel_requested=kernel_requested,
        skipped=skipped,
        mapped_from=mapped_from,
    )


def _add(
    image: list[str],
    seen: set[str],
    mapped_from: dict[str, str],
    rpm_name: str,
    recipe: str,
) -> None:
    if recipe not in seen:
        seen.add(recipe)
        image.append(recipe)
    mapped_from[rpm_name] = recipe


def _collapse(name: str) -> str:
    current = name
    for suffix in _DROP_SUFFIXES:
        if current.endswith(suffix) and current != suffix[1:]:
            current = current[: -len(suffix)]
            break
    return current


def _load_tables() -> tuple[dict[str, str], dict[str, str]]:
    data = files("yoctowizard.data")
    explicit = json.loads(data.joinpath("rpm_to_recipe.json").read_text(encoding="utf-8"))
    skip = json.loads(data.joinpath("skip_packages.json").read_text(encoding="utf-8"))
    return explicit, skip
