"""Discover CVS-style packages (spec + SOURCES) and fetch public tarballs into git."""

from __future__ import annotations

import json
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from yoctowizard.catalog import BASIC_PACKAGES, CatalogEntry, DROPPED_PACKAGES, by_name
from yoctowizard.spec_parser import Spec, parse_spec

_SPEC_DIRS = ("", "SPECS", "specs")
_SOURCE_DIRS = ("SOURCES", "sources", "Source")


@dataclass
class GitPackage:
    name: str
    path: Path
    spec_path: Path
    spec: Spec
    source_dir: Path
    source_files: list[Path]
    catalog: CatalogEntry | None = None

    @property
    def has_sources(self) -> bool:
        return bool(self.source_files)


def fetch_git(url_or_path: str, dest: Path) -> Path:
    """Clone a git URL or copy a local tree into dest."""
    src = Path(url_or_path)
    dest = dest.resolve()
    if src.exists():
        if dest.exists() and dest.samefile(src):
            return dest
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        subprocess.run(["git", "-C", str(dest), "pull", "--ff-only"], check=True)
        return dest
    subprocess.run(["git", "clone", "--depth", "1", url_or_path, str(dest)], check=True)
    return dest


def discover_packages(root: Path) -> list[GitPackage]:
    root = root.resolve()
    found: list[GitPackage] = []
    catalog = by_name()
    if not root.is_dir():
        return found
    for child in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        if child.name in DROPPED_PACKAGES:
            continue
        spec_path = _find_spec(child)
        if spec_path is None:
            continue
        spec = parse_spec(spec_path)
        source_dir = _find_source_dir(child)
        source_files = sorted(
            p for p in source_dir.iterdir() if p.is_file() and p.name not in {".gitkeep", "README"}
        )
        found.append(
            GitPackage(
                name=spec.recipe_name,
                path=child,
                spec_path=spec_path,
                spec=spec,
                source_dir=source_dir,
                source_files=source_files,
                catalog=catalog.get(spec.recipe_name)
                or catalog.get(spec.name)
                or catalog.get(child.name),
            )
        )
    return found


def materialize_tree(root: Path) -> Path:
    """Create missing package dirs. Never overwrite an existing .spec (MCP rule)."""
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    for entry in BASIC_PACKAGES:
        pkg = root / entry.name
        pkg.mkdir(parents=True, exist_ok=True)
        sources = pkg / "SOURCES"
        sources.mkdir(exist_ok=True)
        (sources / ".gitkeep").write_text("", encoding="utf-8")
        spec_path = pkg / f"{entry.name}.spec"
        if not spec_path.exists():
            spec_path.write_text(_spec_text(entry), encoding="utf-8", newline="\n")
        meta = {
            "name": entry.name,
            "version": entry.version,
            "origin": entry.origin,
            "role": entry.role,
            "url": entry.url,
            "tarball": entry.tarball,
            "local": entry.local,
            "need": entry.need,
        }
        (pkg / "source.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    readme = root / "README.md"
    if not readme.exists():
        readme.write_text(_tree_readme(), encoding="utf-8", newline="\n")
    return root


def fetch_sources(root: Path, names: list[str] | None = None) -> list[tuple[str, str]]:
    """Download public tarballs into each package SOURCES/ directory."""
    root = materialize_tree(root)
    catalog = by_name()
    wanted = set(names) if names else None
    results: list[tuple[str, str]] = []
    for entry in BASIC_PACKAGES:
        if wanted and entry.name not in wanted:
            continue
        if entry.local or not entry.url or not entry.tarball:
            results.append((entry.name, "local / no download"))
            continue
        dest = root / entry.name / "SOURCES" / entry.tarball
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and dest.stat().st_size > 0:
            results.append((entry.name, f"already present ({dest.name})"))
            continue
        try:
            _download(entry.url, dest)
            results.append((entry.name, f"downloaded {dest.name} ({dest.stat().st_size} bytes)"))
        except Exception as exc:  # noqa: BLE001 — report per-package, keep going
            results.append((entry.name, f"FAILED: {exc}"))
        _ = catalog
    return results


def _download(url: str, dest: Path) -> None:
    """Download url to dest. Prefer curl (Windows Python often fails SSL)."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if curl:
        subprocess.check_call(
            [curl, "-fL", "--retry", "3", "--connect-timeout", "30", "-o", str(tmp), url],
            timeout=600,
        )
        tmp.replace(dest)
        return
    req = urllib.request.Request(url, headers={"User-Agent": "yoctowizard/0.2"})
    # Kernel tarball is ~115MB; stream to disk instead of loading into RAM.
    with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310 — explicit catalog URLs
        with tmp.open("wb") as out:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
    tmp.replace(dest)


def _find_spec(pkg_dir: Path) -> Path | None:
    for sub in _SPEC_DIRS:
        d = pkg_dir / sub if sub else pkg_dir
        if not d.is_dir():
            continue
        specs = sorted(d.glob("*.spec"))
        if specs:
            return specs[0]
    return None


def _find_source_dir(pkg_dir: Path) -> Path:
    for name in _SOURCE_DIRS:
        d = pkg_dir / name
        if d.is_dir():
            return d
    d = pkg_dir / "SOURCES"
    d.mkdir(exist_ok=True)
    return d


def _spec_text(entry: CatalogEntry) -> str:
    source = entry.tarball or " ".join(entry.extra_sources) or f"{entry.name}.tar.gz"
    source_lines = []
    if entry.tarball:
        source_lines.append(f"Source0: {entry.tarball}")
    else:
        for i, name in enumerate(entry.extra_sources):
            source_lines.append(f"Source{i}: {name}")
    sources = "\n".join(source_lines) if source_lines else f"Source0: {source}"
    build = _build_section(entry)
    install = _install_section(entry)
    arch = "BuildArch: noarch\n" if entry.build == "install" else ""
    return f"""# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: {entry.origin}
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: {entry.name}
Version: {entry.version}
Release: 1
Summary: {entry.summary}
License: {entry.license}
{arch}{sources}

%description
{entry.summary}

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n {entry.name}-{entry.version}

%build
{build}

%install
{install}

%files
%defattr(-,root,root,-)
/*
"""


def _build_section(entry: CatalogEntry) -> str:
    if entry.build == "make":
        return "make"
    if entry.build == "install":
        return "# nothing to compile"
    if entry.build == "busybox":
        return "make defconfig\nmake"
    if entry.build == "openssl":
        return "./config --prefix=/usr\nmake"
    if entry.build == "kernel":
        return "make x86_64_defconfig\nmake"
    if entry.build == "factory":
        return "# Factory package: spec+SOURCES on git. OE (glibc/systemd/gcc-cross) still builds it."
    if entry.build == "tzdata":
        return "# timezone data; unpacked in %%prep"
    return "%configure\nmake"


def _install_section(entry: CatalogEntry) -> str:
    if entry.build == "make":
        return "make install DESTDIR=%{buildroot} PREFIX=/usr"
    if entry.build == "install":
        return "install -D -m 0755 * %{buildroot}%{_bindir}/ || true"
    if entry.build == "busybox":
        return "make install CONFIG_PREFIX=%{buildroot}"
    if entry.build == "kernel":
        return "# kernel image installed by Yocto kernel class"
    if entry.build == "factory":
        return "# not installed from this spec; OE recipe provides the image/toolchain copy"
    if entry.build == "tzdata":
        return "install -d %{buildroot}/usr/share/zoneinfo\ncp -a * %{buildroot}/usr/share/zoneinfo/ || true"
    return "make install DESTDIR=%{buildroot}"


def _tree_readme() -> str:
    return """# mcp-sources — Rocket Linux packages on git

This tree is the stand-in for CVS. **Do not copy MCP CVS or RHEL portal SRPMs.**

Each directory is one package:

```
acl/
  acl.spec
  SOURCES/          ← tarball or files
  source.json       ← public download URL
```

**Runtime** packages (wget, bash, coreutils, …) belong on rocket_linux after they build.
**Build** packages (bison, gettext, elfutils, …) are compiled to *make* those packages; they are not installed on the image.
**Factory** (glibc, systemd, gcc) still has spec+SOURCES here so GitHub holds the sources; OE builds them.

Sources are **public** tarballs / src.rpm (GNU, kernel.org, CentOS Stream, EPEL, Fedora). Run:

```
yoctowizard fetch-sources
yoctowizard own --rhel-image
```

That fills `SOURCES/` so Yocto never has to download those packages itself.
Then `bitbake rocket-fromgit` builds every spec recipe that has sources.
"""

