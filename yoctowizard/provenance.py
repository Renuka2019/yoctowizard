"""Runtime provenance policy for Rocket Linux images.

Poky/OpenEmbedded may provide BitBake, classes, cross tools and ``*-native``
recipes.  Target packages selected here are migrated independently to recipes
whose source archives are present in the package git tree.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from yoctowizard.closure import load_closure
from yoctowizard.git_packages import GitPackage
from yoctowizard.recipe import GeneratedRecipe, VALIDATED_RUNTIME_ADAPTERS


RUNTIME_PHASES = (
    "bootstrap",
    "libraries",
    "core",
    "system",
    "network",
    "package-management",
    "complete",
)

# Cumulative migration groups.  A package is only selected after the requested
# phase and every earlier phase have passed source/adapter validation.
PHASE_PACKAGES: dict[str, tuple[str, ...]] = {
    "libraries": ("zlib", "bzip2", "xz", "attr", "acl", "ncurses", "readline", "openssl"),
    "core": ("bash", "coreutils", "findutils", "grep", "sed", "gawk", "tar", "gzip", "which", "less"),
    "system": ("util-linux", "procps-ng", "psmisc", "e2fsprogs", "kmod", "shadow", "pam", "tzdata", "sudo"),
    "network": ("iproute2", "iputils", "wget", "curl", "ca-certificates", "openssh"),
    # These are explicit blockers until they have source catalog entries and
    # dedicated adapters.  package-management in IMAGE_FEATURES is not enough
    # to establish Rocket-owned provenance.
    "package-management": ("rpm", "dnf"),
    # libc/init and the small identity packages form the final bootstrap
    # boundary.  They cannot safely use the generic SPEC translator.
    "complete": ("base-files", "base-passwd", "os-release", "glibc", "systemd", "psplash"),
}

# These adapters have reached the point where their generated target RPMs may
# be selected into an image.  Add a package only after it compiles and its
# package split/runtime dependencies have been checked on the VM.
STOCK_PACKAGE_NAMES = {
    "procps-ng": "procps",
    "pam": "libpam",
}

LOCAL_PACKAGE_NAMES = frozenset()
INDIRECT_BOOTSTRAP_PACKAGES = ("psplash", "rpm", "dnf")

BASE_RUNTIME_PACKAGES = (
    "base-files",
    "base-passwd",
    "os-release",
    "glibc",
    "${VIRTUAL-RUNTIME_init_manager}",
    "${VIRTUAL-RUNTIME_dev_manager}",
    "${VIRTUAL-RUNTIME_login_manager}",
    "shadow",
    "libpam",
    "bash",
    "coreutils",
    "findutils",
    "grep",
    "sed",
    "gawk",
    "tar",
    "gzip",
    "xz",
    "bzip2",
    "which",
    "less",
    "util-linux",
    "procps",
    "psmisc",
    "e2fsprogs",
    "kmod",
    "iproute2",
    "iputils",
    "wget",
    "curl",
    "openssl",
    "ca-certificates",
    "openssh",
    "tzdata",
    "sudo",
    "ncurses",
    "readline",
    "zlib",
    "rpm",
    "dnf",
    "git-attr",
    "git-acl",
    "${MACHINE_ESSENTIAL_EXTRA_RDEPENDS}",
)

OWNED_DEPENDENCIES = {
    "acl": {"attr"},
}


@dataclass(frozen=True)
class ProvenanceResult:
    phase: str
    requested: tuple[str, ...]
    owned: tuple[str, ...]
    blockers: tuple[str, ...]
    runtime_packages: tuple[str, ...]
    manifest: dict


def selected_packages(phase: str, requested: Iterable[str] = ()) -> set[str]:
    if phase not in RUNTIME_PHASES:
        raise ValueError(f"unknown runtime phase: {phase}")
    selected = set(requested)
    if phase != "bootstrap":
        stop = RUNTIME_PHASES.index(phase)
        for name in RUNTIME_PHASES[1 : stop + 1]:
            selected.update(PHASE_PACKAGES[name])
    changed = True
    while changed:
        changed = False
        for name in tuple(selected):
            for dependency in OWNED_DEPENDENCIES.get(name, ()):
                if dependency not in selected:
                    selected.add(dependency)
                    changed = True
    return selected


def recipe_name(source_name: str) -> str:
    return source_name if source_name in LOCAL_PACKAGE_NAMES else f"git-{source_name}"


def stock_package_name(source_name: str) -> str:
    return STOCK_PACKAGE_NAMES.get(source_name, source_name)


def _source_hashes(pkg: GitPackage | None) -> dict[str, str]:
    if pkg is None:
        return {}
    return {
        source.name: hashlib.sha256(source.read_bytes()).hexdigest()
        for source in pkg.source_files
        if source.is_file()
    }


def runtime_package_list(owned: Iterable[str]) -> tuple[str, ...]:
    replacements = {
        stock_package_name(name): recipe_name(name)
        for name in owned
        if name not in {"systemd", "psplash"}
    }
    return tuple(replacements.get(package, package) for package in BASE_RUNTIME_PACKAGES)


def github_runtime_list(
    generated: Iterable[GeneratedRecipe],
    *,
    source_git: str | None = None,
) -> tuple[str, ...]:
    """Image package names: git-* when a GitHub recipe exists, else bootstrap PN."""
    replacements: dict[str, str] = {}
    available: set[str] = set()
    for rec in generated:
        if rec.skip or rec.missing_sources or not rec.recipe_filename:
            continue
        available.add(rec.name)
        if rec.source_name in LOCAL_PACKAGE_NAMES:
            replacements[rec.name] = rec.name
            continue
        if rec.name.startswith("git-"):
            replacements[stock_package_name(rec.source_name)] = rec.name
    packages: list[str] = []
    for package in BASE_RUNTIME_PACKAGES:
        mapped = replacements.get(package, package)
        if mapped.startswith("git-") and mapped not in available:
            mapped = package[4:] if package.startswith("git-") else package
        if mapped.startswith("git-") and mapped not in available:
            continue
        packages.append(mapped)
    extra = ["rpm", "dnf"]
    closure = load_closure(Path(source_git) if source_git else None)
    if closure:
        extra.extend(closure.get("runtime") or [])
    for name in extra:
        install = replacements.get(stock_package_name(name), recipe_name(name) if name not in LOCAL_PACKAGE_NAMES else name)
        if install in available and install not in packages:
            packages.append(install)
    return tuple(dict.fromkeys(packages))


def github_provider_list(generated: Iterable[GeneratedRecipe]) -> list[dict[str, str]]:
    seen: set[str] = set()
    prefs: list[dict[str, str]] = []
    for rec in generated:
        if rec.skip or rec.missing_sources or not rec.name.startswith("git-"):
            continue
        provider = stock_package_name(rec.source_name)
        if provider in seen:
            continue
        seen.add(provider)
        prefs.append({"provider": provider, "recipe": rec.name})
    return prefs


def evaluate_provenance(
    git_packages: list[GitPackage],
    generated: list[GeneratedRecipe],
    *,
    phase: str,
    requested: Iterable[str] = (),
    kernel_tarball: str | None,
) -> ProvenanceResult:
    selected = selected_packages(phase, requested)
    package_by_source = {
        (pkg.catalog.name if pkg.catalog else pkg.name): pkg for pkg in git_packages
    }
    recipe_by_source = {
        rec.source_name: rec
        for rec in generated
        if rec.source_name
    }

    blockers: list[str] = []
    owned: list[str] = []
    rows: list[dict] = []

    for name in sorted(selected):
        pkg = package_by_source.get(name)
        rec = recipe_by_source.get(name)
        problems: list[str] = []
        if name not in VALIDATED_RUNTIME_ADAPTERS:
            problems.append("no validated package adapter")
        if pkg is None:
            problems.append("no spec package in source tree")
        if rec is None:
            problems.append("no generated target recipe")
        elif rec.missing_sources:
            problems.append("missing SOURCES: " + ", ".join(rec.missing_sources))
        elif rec.skip:
            problems.append("target recipe was skipped")
        if problems:
            blockers.append(f"{name}: {'; '.join(problems)}")
            status = "blocked"
        else:
            owned.append(name)
            status = "owned"
        rows.append(
            {
                "source_name": name,
                "install_name": recipe_name(name),
                "stock_package": stock_package_name(name),
                "adapter": rec.adapter if rec else None,
                "status": status,
                "problems": problems,
                "source_sha256": _source_hashes(pkg),
            }
        )

    if not kernel_tarball:
        blockers.append("linux: missing linux-5.14 source archive in git SOURCES")

    owned_set = set(owned)
    runtime_packages = runtime_package_list(owned_set)
    bootstrap = [
        package
        for package in runtime_packages
        if not package.startswith("git-") and package not in LOCAL_PACKAGE_NAMES
    ]
    for package in INDIRECT_BOOTSTRAP_PACKAGES:
        if package not in owned_set and package not in bootstrap:
            bootstrap.append(package)
    manifest = {
        "policy": "Rocket target packages must use git-pinned sources; Poky is build machinery only.",
        "phase": phase,
        "requested_owned_packages": sorted(selected),
        "owned_runtime_sources": sorted(owned_set | set(LOCAL_PACKAGE_NAMES)),
        "allowed_bootstrap_packages": bootstrap,
        "kernel": {
            "recipe": "linux-rocket",
            "source": kernel_tarball,
            "status": "owned" if kernel_tarball else "blocked",
            "source_sha256": _source_hashes(package_by_source.get("linux")),
        },
        "packages": rows,
        "blockers": blockers,
        "offline_ready": not blockers,
    }
    return ProvenanceResult(
        phase=phase,
        requested=tuple(sorted(selected)),
        owned=tuple(sorted(owned_set)),
        blockers=tuple(blockers),
        runtime_packages=runtime_packages,
        manifest=manifest,
    )
