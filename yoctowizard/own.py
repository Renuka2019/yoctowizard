"""Own a Rocket runtime set: close deps, fetch public SRPMs, record github-closure.json.

Poky remains the BitBake engine and *-native toolchain. Target packages listed
here must live on GitHub as spec+SOURCES (CentOS Stream / EPEL / Fedora).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from yoctowizard.closure import PackageClosure, expand_closure, rhel_image_seeds
from yoctowizard.git_packages import discover_packages
from yoctowizard.provenance import LOCAL_PACKAGE_NAMES, recipe_name
from yoctowizard.srpm import fetch_srpms


@dataclass
class OwnResult:
    root: Path
    closure: PackageClosure
    fetched: list[tuple[str, str]]
    closure_path: Path


def own_packages(
    root: Path,
    seeds: tuple[str, ...] | list[str],
    *,
    fetch: bool = True,
) -> OwnResult:
    """Expand seeds, fetch missing src.rpm trees, write github-closure.json."""
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    wanted = tuple(seeds) if seeds else rhel_image_seeds()
    packages = discover_packages(root)
    closure = expand_closure(packages, wanted)
    fetched: list[tuple[str, str]] = []
    if fetch and closure.missing:
        fetched = fetch_srpms(root, list(closure.missing), materialize=False)
        packages = discover_packages(root)
        closure = expand_closure(packages, wanted)
        still = [name for name in closure.missing]
        if still:
            more = fetch_srpms(root, still, materialize=False)
            fetched.extend(more)
            packages = discover_packages(root)
            closure = expand_closure(packages, wanted)
    path = write_closure(root, closure)
    return OwnResult(root=root, closure=closure, fetched=fetched, closure_path=path)


def write_closure(root: Path, closure: PackageClosure) -> Path:
    payload = {
        "policy": (
            "Every rocket_linux package must come from GitHub spec+SOURCES. "
            "Poky recipes-core is not an image provider. *-native and factory "
            "(glibc/systemd/gcc-cross) stay BitBake machinery."
        ),
        "seeds": list(closure.seeds),
        "runtime": list(closure.runtime),
        "build": list(closure.build),
        "missing": list(closure.missing),
        "skipped": list(closure.skipped),
        "present": list(closure.present),
        "image_recipes": [
            recipe_name(name)
            for name in closure.runtime
            if name not in {"linux"}
        ],
        "build_on_git": [name for name in closure.build if name not in LOCAL_PACKAGE_NAMES],
        "notes": closure.notes,
    }
    dest = root / "github-closure.json"
    dest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return dest


def as_report(result: OwnResult) -> dict:
    data = asdict(result.closure)
    data["root"] = str(result.root)
    data["fetched"] = [{"name": n, "result": m} for n, m in result.fetched]
    data["closure_path"] = str(result.closure_path)
    return data
