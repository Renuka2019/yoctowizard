"""Parse RPM spec files (Name/Version/Source/%build/%install).

Yocto does not run rpmbuild. This extracts metadata and build hints
from spec + SOURCES so a .bb recipe can be generated.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_TAG = re.compile(
    r"^(Name|Version|Release|Summary|License|URL|Url|Group|BuildArch|"
    r"Source\d*|Patch\d*|BuildRequires|Requires|Epoch)\s*:\s*(.+)$",
    re.IGNORECASE,
)
_MACRO_DEF = re.compile(r"^%(?:global|define)\s+(\S+)\s+(.+)$")
_SECTION = re.compile(
    r"^%(description|prep|build|install|files|changelog|check|package)\b",
    re.IGNORECASE,
)
_MACRO_REF = re.compile(r"%\{([?!\w._]+)\}")
_RPM_PATHS = {
    "_bindir": "${bindir}",
    "_sbindir": "${sbindir}",
    "_libdir": "${libdir}",
    "_libexecdir": "${libexecdir}",
    "_datadir": "${datadir}",
    "_sysconfdir": "${sysconfdir}",
    "_mandir": "${mandir}",
    "_includedir": "${includedir}",
    "_prefix": "${prefix}",
    "buildroot": "${D}",
    "_buildroot": "${D}",
}


@dataclass
class Spec:
    path: Path
    name: str
    version: str
    release: str = "1"
    summary: str = ""
    license: str = "MIT"
    url: str | None = None
    sources: list[str] = field(default_factory=list)
    patches: list[str] = field(default_factory=list)
    build_arch: str | None = None
    build_requires: list[str] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)
    description: str = ""
    prep: str = ""
    build: str = ""
    install: str = ""
    files: str = ""
    macros: dict[str, str] = field(default_factory=dict)

    @property
    def is_noarch(self) -> bool:
        return (self.build_arch or "").lower() == "noarch"

    @property
    def recipe_name(self) -> str:
        return _recipe_name(self.name)


def parse_spec(path: Path) -> Spec:
    text = path.read_text(encoding="utf-8", errors="ignore")
    macros: dict[str, str] = {}
    tags: dict[str, list[str]] = {}
    sections: dict[str, list[str]] = {}
    current: str | None = None

    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if current is None:
            mdef = _MACRO_DEF.match(stripped)
            if mdef:
                macros[mdef.group(1)] = mdef.group(2).strip()
                continue
            if stripped.startswith("#") or not stripped:
                continue
            tag = _TAG.match(stripped)
            if tag:
                key = tag.group(1).lower()
                tags.setdefault(key, []).append(tag.group(2).strip())
                continue
        sec = _SECTION.match(stripped)
        if sec:
            name = sec.group(1).lower()
            current = name
            sections.setdefault(current, [])
            continue
        if current:
            sections[current].append(line)

    def tag(name: str, default: str = "") -> str:
        vals = tags.get(name.lower(), [])
        return vals[0] if vals else default

    def tag_all(prefix: str) -> list[str]:
        found: list[tuple[int, str]] = []
        for key, vals in tags.items():
            if key == prefix:
                found.append((0, vals[0]))
            elif key.startswith(prefix) and key[len(prefix) :].isdigit():
                found.append((int(key[len(prefix) :]), vals[0]))
        found.sort()
        return [v for _, v in found]

    name = tag("name")
    version = tag("version")
    if not name or not version:
        raise ValueError(f"{path}: spec must have Name and Version")

    macros.setdefault("name", name)
    macros.setdefault("version", version)
    macros.setdefault("release", tag("release", "1"))

    spec = Spec(
        path=path,
        name=_expand(name, macros),
        version=_expand(version, macros),
        release=_expand(tag("release", "1"), macros),
        summary=_expand(tag("summary"), macros),
        license=_expand(tag("license", "MIT"), macros),
        url=_expand(tag("url") or tag("Url"), macros) or None,
        sources=[_source_filename(_expand(s, macros)) for s in tag_all("source")],
        patches=[_source_filename(_expand(s, macros)) for s in tag_all("patch")],
        build_arch=_expand(tag("buildarch"), macros) or None,
        build_requires=[_expand(v, macros) for v in tags.get("buildrequires", [])],
        requires=[_expand(v, macros) for v in tags.get("requires", [])],
        description="\n".join(sections.get("description", [])).strip(),
        prep="\n".join(sections.get("prep", [])).strip(),
        build="\n".join(sections.get("build", [])).strip(),
        install="\n".join(sections.get("install", [])).strip(),
        files="\n".join(sections.get("files", [])).strip(),
        macros=macros,
    )
    spec.sources = [s for s in spec.sources if s]
    spec.patches = [p for p in spec.patches if p]
    return spec


def yocto_license(rpm_license: str) -> str:
    key = re.sub(r"\s+", " ", rpm_license.strip())
    mapping = {
        "MIT": "MIT",
        "BSD": "BSD-3-Clause",
        "BSD-2-Clause": "BSD-2-Clause",
        "BSD-3-Clause": "BSD-3-Clause",
        "ASL 2.0": "Apache-2.0",
        "Apache 2.0": "Apache-2.0",
        "Apache-2.0": "Apache-2.0",
        "GPLv2": "GPL-2.0-only",
        "GPLv2+": "GPL-2.0-or-later",
        "GPL-2.0": "GPL-2.0-only",
        "GPL-2.0-or-later": "GPL-2.0-or-later",
        "GPLv3": "GPL-3.0-only",
        "GPLv3+": "GPL-3.0-or-later",
        "LGPLv2": "LGPL-2.0-only",
        "LGPLv2+": "LGPL-2.0-or-later",
        "LGPLv2.1": "LGPL-2.1-only",
        "LGPLv2.1+": "LGPL-2.1-or-later",
        "Python": "PSF-2.0",
        "ISC": "ISC",
        "Zlib": "Zlib",
        "OpenSSL": "Apache-2.0",
        "Public Domain": "PD",
        "GPL-2.0-only": "GPL-2.0-only",
        "BSD and GPLv2": "GPL-2.0-or-later",
        "GPLv2 and GPLv2+": "GPL-2.0-or-later",
    }
    return mapping.get(key, "MIT")


def _recipe_name(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9+._-]+", "-", name.strip().lower())
    return cleaned.strip("-") or "package"


def _expand(value: str, macros: dict[str, str]) -> str:
    if not value:
        return value

    def repl(match: re.Match[str]) -> str:
        inner = match.group(1)
        if inner.startswith("?"):
            key = inner[1:].lstrip("!")
            return macros.get(key, "")
        if inner in _RPM_PATHS:
            return _RPM_PATHS[inner]
        return macros.get(inner, match.group(0))

    previous = None
    current = value
    for _ in range(8):
        if current == previous:
            break
        previous = current
        current = _MACRO_REF.sub(repl, current)
    return current.strip()


def _source_filename(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    if "/" in value or value.startswith("http"):
        return value.rstrip("/").rsplit("/", 1)[-1]
    return value
