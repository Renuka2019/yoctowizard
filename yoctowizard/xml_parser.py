"""Parse RPM-style project XML or a plain package-name list."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ManifestPackage:
    name: str
    version: str | None = None
    release: str | None = None
    arch: str | None = None


@dataclass
class Manifest:
    name: str
    arch: str
    packages: list[ManifestPackage]

    @property
    def package_names(self) -> list[str]:
        return [p.name for p in self.packages]


def parse_manifest(path: Path) -> Manifest:
    text = path.read_text(encoding="utf-8", errors="ignore")
    stripped = text.lstrip()
    if stripped.startswith("<") or "<?xml" in stripped[:80]:
        return _parse_xml(path, text)
    return _parse_name_list(path, text)


def _parse_xml(path: Path, text: str) -> Manifest:
    # Strip stylesheet PI if present; ElementTree handles it, but be safe.
    root = ET.fromstring(text)
    if root.tag != "project":
        found = root.find("project")
        if found is None:
            raise ValueError(f"{path}: expected a <project> root element")
        root = found

    packages: list[ManifestPackage] = []
    for pkg in root.findall("package"):
        name = (pkg.get("name") or "").strip()
        if not name:
            continue
        version = _child_text(pkg, "version")
        release = _child_text(pkg, "release")
        arch = _child_text(pkg, "arch")
        packages.append(
            ManifestPackage(name=name, version=version, release=release, arch=arch)
        )

    return Manifest(
        name=root.get("name") or path.stem,
        arch=root.get("arch") or "x86_64",
        packages=packages,
    )


def _parse_name_list(path: Path, text: str) -> Manifest:
    names = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        names.append(ManifestPackage(name=line.split()[0]))
    return Manifest(name=path.stem, arch="x86_64", packages=names)


def _child_text(el: ET.Element, tag: str) -> str | None:
    child = el.find(tag)
    if child is None or child.text is None:
        return None
    return child.text.strip() or None
