"""Expand a package list into runtime + build-time source packages.

The spec on git is the source of Requires / BuildRequires. Host toolchain
stays Poky *-native. Factory (glibc/systemd/gcc) stays OE BitBake recipes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from yoctowizard.catalog import BASIC_PACKAGES
from yoctowizard.git_packages import GitPackage
from yoctowizard.rpm_map import is_factory_runtime, rpm_tokens, source_package

_LOCAL = frozenset()

# RHEL-like rocket_linux seed: GNU userland + networking + RPM/DNF.
# libc/init/cross-gcc are factory and are not seeds.
RHEL_IMAGE_SEEDS: tuple[str, ...] = (
    "zlib",
    "bzip2",
    "xz",
    "attr",
    "acl",
    "ncurses",
    "readline",
    "openssl",
    "bash",
    "coreutils",
    "findutils",
    "grep",
    "sed",
    "gawk",
    "tar",
    "gzip",
    "which",
    "less",
    "util-linux",
    "procps-ng",
    "psmisc",
    "e2fsprogs",
    "kmod",
    "shadow",
    "pam",
    "tzdata",
    "sudo",
    "iproute2",
    "iputils",
    "wget",
    "curl",
    "ca-certificates",
    "openssh",
    "rpm",
    "dnf",
)


@dataclass
class PackageClosure:
    seeds: tuple[str, ...]
    runtime: tuple[str, ...]
    build: tuple[str, ...]
    missing: tuple[str, ...]
    skipped: tuple[str, ...]
    present: tuple[str, ...]
    notes: list[str] = field(default_factory=list)

    @property
    def fetch_names(self) -> tuple[str, ...]:
        return tuple(name for name in (*self.runtime, *self.build) if name not in _LOCAL)


def expand_closure(
    packages: list[GitPackage],
    seeds: tuple[str, ...] | list[str],
    *,
    max_rounds: int = 8,
) -> PackageClosure:
    by_source = _index(packages)
    wanted = [str(s) for s in seeds if str(s)]
    runtime: set[str] = set()
    build: set[str] = set()
    skipped: set[str] = set()
    notes: list[str] = []

    for seed in wanted:
        if seed in _LOCAL:
            runtime.add(seed)
            continue
        src = source_package(seed) or seed
        if is_factory_runtime(src):
            skipped.add(src)
            notes.append(f"{src}: factory (OE still compiles libc/init)")
            continue
        runtime.add(src)

    seeds_to_expand = set(runtime)

    def remember_unmapped(token: str) -> None:
        stem = token.strip().split()[0].lower() if token.strip() else ""
        if not stem or "/" in stem or stem.startswith(("%", "$", "{")):
            return
        skipped.add(stem)

    # Only walk Requires/BuildRequires of the packages the user asked for.
    # Expanding every Stream spec on git (file, which, …) freezes the studio.
    for name in sorted(seeds_to_expand):
        pkg = by_source.get(name)
        if pkg is None:
            continue
        for token in _requires(pkg):
            mapped = source_package(token)
            if mapped is None:
                remember_unmapped(token)
                continue
            if mapped == name:
                continue
            if is_factory_runtime(mapped):
                skipped.add(mapped)
                continue
            runtime.add(mapped)
        for token in _build_requires(pkg):
            mapped = source_package(token)
            if mapped is None:
                remember_unmapped(token)
                continue
            if mapped == name or mapped in runtime:
                continue
            if is_factory_runtime(mapped):
                skipped.add(mapped)
                continue
            build.add(mapped)

    present = tuple(sorted(name for name in (runtime | build) if name in by_source))
    missing = tuple(sorted(name for name in (runtime | build) if name not in by_source))
    return PackageClosure(
        seeds=tuple(wanted),
        runtime=tuple(sorted(runtime)),
        build=tuple(sorted(build)),
        missing=missing,
        skipped=tuple(sorted(skipped)),
        present=present,
        notes=notes,
    )


def outline_dependencies(
    packages: list[GitPackage],
    seeds: tuple[str, ...] | list[str],
) -> dict:
    """Hierarchical runtime vs build-time view for the studio UI.

    Runtime children come from spec Requires (including subpackages).
    Build-time children come from that same spec's BuildRequires, grouped
    under the package being compiled. Host toolchain / factory stay skipped.
    """
    closure = expand_closure(packages, seeds)
    by = _index(packages)

    def info(name: str) -> dict:
        pkg = by.get(name)
        return {
            "name": name,
            "version": pkg.spec.version if pkg else "",
            "on_git": pkg is not None,
            "has_sources": bool(pkg and pkg.has_sources),
        }

    def skipped_node(name: str, relation: str) -> dict:
        return {
            "name": name,
            "version": "",
            "on_git": name in by,
            "has_sources": False,
            "need": "skipped",
            "relation": relation,
            "children": [],
        }

    def runtime_children(name: str, visiting: set[str]) -> list[dict]:
        if name in visiting:
            return []
        pkg = by.get(name)
        if pkg is None:
            return []
        nested = visiting | {name}
        children: list[dict] = []
        seen: set[str] = set()
        for token in _requires(pkg):
            mapped = source_package(token)
            if mapped is None:
                continue
            if mapped == name or mapped in seen:
                continue
            seen.add(mapped)
            if is_factory_runtime(mapped) or mapped in closure.skipped:
                continue
            if mapped not in closure.runtime:
                continue
            children.append(
                {
                    **info(mapped),
                    "need": "runtime",
                    "relation": f"Requires ({token})",
                    "children": runtime_children(mapped, nested),
                }
            )
        return children

    def build_children(name: str) -> list[dict]:
        pkg = by.get(name)
        if pkg is None:
            return []
        children: list[dict] = []
        seen: set[str] = set()
        for token in _build_requires(pkg):
            mapped = source_package(token)
            key = mapped or token
            if key == name or key in seen:
                continue
            seen.add(key)
            if mapped is None:
                children.append(
                    skipped_node(token, f"BuildRequires ({token}) — host toolchain (OE *-native)")
                )
                continue
            if is_factory_runtime(mapped):
                children.append(
                    skipped_node(mapped, f"BuildRequires ({token}) — OE factory")
                )
                continue
            if mapped in closure.runtime:
                continue
            children.append(
                {
                    **info(mapped),
                    "need": "build",
                    "relation": f"BuildRequires ({token})",
                    "children": [],
                }
            )
        return children

    runtime_nodes: list[dict] = []
    in_runtime_tree: set[str] = set()
    for seed in closure.seeds:
        src = source_package(seed) or seed
        if src in closure.skipped or is_factory_runtime(src):
            continue
        kids = runtime_children(src, set())
        if by.get(src) is None:
            kids = [
                {
                    "name": "(no spec on git yet)",
                    "version": "",
                    "on_git": False,
                    "has_sources": False,
                    "need": "missing",
                    "relation": "click 3. Fetch missing, then Show dependencies again",
                    "children": [],
                }
            ]
        runtime_nodes.append(
            {
                **info(src),
                "need": "runtime",
                "relation": "seed (on the image)",
                "children": kids,
            }
        )

        def walk(nodes: list[dict]) -> None:
            for node in nodes:
                in_runtime_tree.add(node["name"])
                walk(node.get("children") or [])

        in_runtime_tree.add(src)
        walk(kids)
    for name in closure.runtime:
        if name not in in_runtime_tree:
            runtime_nodes.append(
                {
                    **info(name),
                    "need": "runtime",
                    "relation": "runtime closure",
                    "children": runtime_children(name, set()),
                }
            )

    build_nodes: list[dict] = []
    seen_build_parent: set[str] = set()
    ordered = []
    for seed in closure.seeds:
        ordered.append(source_package(seed) or seed)
    for name in ordered:
        if name in seen_build_parent or is_factory_runtime(name):
            continue
        seen_build_parent.add(name)
        kids = build_children(name)
        if not kids and by.get(name) is None:
            kids = [
                {
                    "name": "(no spec on git yet)",
                    "version": "",
                    "on_git": False,
                    "has_sources": False,
                    "need": "missing",
                    "relation": "click 3. Fetch missing, then Show dependencies again",
                    "children": [],
                }
            ]
        if not kids:
            continue
        build_nodes.append(
            {
                **info(name),
                "need": "build",
                "relation": "compiling this spec",
                "children": kids,
            }
        )

    skipped_nodes = [
        skipped_node(name, "factory or host toolchain (OE)")
        for name in closure.skipped
    ]
    return {
        "runtime": runtime_nodes,
        "build": build_nodes,
        "skipped": skipped_nodes,
        "closure": closure,
    }


def rhel_image_seeds() -> tuple[str, ...]:
    catalog = {p.name for p in BASIC_PACKAGES}
    return tuple(name for name in RHEL_IMAGE_SEEDS if name in catalog or name in _LOCAL)


def load_closure(root: Path | None) -> dict | None:
    if root is None:
        return None
    path = Path(root) / "github-closure.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _index(packages: list[GitPackage]) -> dict[str, GitPackage]:
    out: dict[str, GitPackage] = {}
    for pkg in packages:
        out[pkg.name] = pkg
        out[pkg.spec.name] = pkg
        out[pkg.spec.recipe_name] = pkg
        if pkg.catalog:
            out[pkg.catalog.name] = pkg
        out[pkg.path.name] = pkg
    return out


def _requires(pkg: GitPackage) -> list[str]:
    tokens: list[str] = []
    for raw in pkg.spec.requires:
        tokens.extend(rpm_tokens(raw))
    for sp in pkg.spec.subpackages:
        for raw in sp.requires:
            tokens.extend(rpm_tokens(raw))
    return tokens


def _build_requires(pkg: GitPackage) -> list[str]:
    tokens: list[str] = []
    for raw in pkg.spec.build_requires:
        tokens.extend(rpm_tokens(raw))
    return tokens
