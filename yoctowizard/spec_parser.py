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
    r"^%(description|prep|build|install|files|changelog|check|package|"
    r"pre|post|preun|postun|pretrans|posttrans|verifyscript|"
    r"triggerin|triggerun|triggerpostun)\b(.*)$",
    re.IGNORECASE,
)
_NFLAG = re.compile(r"-n\s+(\S+)")
_SECTION_FLAG = re.compile(r"-[nfp]\s+\S+")
_IF = re.compile(r"^%if\b(.*)$", re.IGNORECASE)
_ELSE = re.compile(r"^%else\b", re.IGNORECASE)
_ENDIF = re.compile(r"^%endif\b", re.IGNORECASE)
_BCOND_WITH = re.compile(r"^%bcond_with\s+(\S+)", re.IGNORECASE)
_BCOND_WITHOUT = re.compile(r"^%bcond_without\s+(\S+)", re.IGNORECASE)
_WITH_REF = re.compile(r"%\{with\s+([A-Za-z0-9._]+)\}")
_WITHOUT_REF = re.compile(r"%\{without\s+([A-Za-z0-9._]+)\}")
_SAFE_IF = re.compile(r"^[0-9.\s()<>=!notandor]+$")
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
    "_docdir": "${docdir}",
    "_pkgdocdir": "${docdir}/${PN}",
    "_tmpfilesdir": "${nonarch_libdir}/tmpfiles.d",
    "_unitdir": "${systemd_system_unitdir}",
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
    subpackages: list["SpecSubpackage"] = field(default_factory=list)
    main_files: list[str] = field(default_factory=list)

    @property
    def is_noarch(self) -> bool:
        return (self.build_arch or "").lower() == "noarch"

    @property
    def recipe_name(self) -> str:
        return _recipe_name(self.name)


@dataclass
class SpecSubpackage:
    """One RPM from %package / %files (same split mcp-mock uses)."""

    name: str
    summary: str = ""
    license: str = ""
    requires: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    description: str = ""


def parse_spec(path: Path) -> Spec:
    text = path.read_text(encoding="utf-8", errors="ignore")
    macros: dict[str, str] = {}
    tags: dict[str, list[str]] = {}
    sections: dict[str, list[str]] = {}
    current: str | None = None
    current_pkg: str | None = None
    subpkgs: dict[str, SpecSubpackage] = {}
    main_files: list[str] = []
    pending_name = ""
    bconds: dict[str, bool] = {}
    # (parent_active, %if result, in_%else)
    cond_frames: list[tuple[bool, bool, bool]] = []

    def branch_active() -> bool:
        if not cond_frames:
            return True
        parent, cond, use_else = cond_frames[-1]
        if use_else:
            return parent and not cond
        return parent and cond

    def main_name() -> str:
        if pending_name:
            return pending_name
        vals = tags.get("name") or ["pkg"]
        return vals[0]

    def pkg(name: str) -> SpecSubpackage:
        if name not in subpkgs:
            subpkgs[name] = SpecSubpackage(name=name)
        return subpkgs[name]

    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if_m = _IF.match(stripped)
        if if_m:
            parent = branch_active()
            cond = _eval_rpm_if(if_m.group(1), bconds, macros) if parent else False
            cond_frames.append((parent, cond, False))
            continue
        if _ELSE.match(stripped):
            if cond_frames:
                parent, cond, _ = cond_frames[-1]
                cond_frames[-1] = (parent, cond, True)
            continue
        if _ENDIF.match(stripped):
            if cond_frames:
                cond_frames.pop()
            continue
        b_with = _BCOND_WITH.match(stripped)
        if b_with:
            if branch_active():
                bconds[b_with.group(1)] = False
            continue
        b_without = _BCOND_WITHOUT.match(stripped)
        if b_without:
            if branch_active():
                bconds[b_without.group(1)] = True
            continue
        if not branch_active():
            continue
        if current is None:
            mdef = _MACRO_DEF.match(stripped)
            if mdef:
                macros[mdef.group(1)] = mdef.group(2).strip()
                continue
            if stripped.startswith("#") or not stripped:
                continue
            preamble = _TAG.match(stripped)
            if preamble:
                key = preamble.group(1).lower()
                tags.setdefault(key, []).append(preamble.group(2).strip())
                if key == "name":
                    pending_name = preamble.group(2).strip()
                continue
        sec = _SECTION.match(stripped)
        if sec:
            kind = sec.group(1).lower()
            args = (sec.group(2) or "").strip()
            current = kind
            sections.setdefault(current, [])
            if kind == "package":
                current_pkg = _section_package_name(main_name(), args) or main_name()
                pkg(current_pkg)
            elif kind in {"description", "files"}:
                current_pkg = _section_package_name(main_name(), args)
                if current_pkg:
                    pkg(current_pkg)
            continue
        if current == "files":
            if current_pkg:
                pkg(current_pkg).files.append(line)
            else:
                main_files.append(line)
            continue
        if current == "package" and current_pkg:
            pkg_tag = _TAG.match(stripped)
            if pkg_tag:
                key = pkg_tag.group(1).lower()
                val = pkg_tag.group(2).strip()
                sp = pkg(current_pkg)
                if key == "summary":
                    sp.summary = val
                elif key == "license":
                    sp.license = val
                elif key == "requires":
                    sp.requires.append(val)
                continue
        if current == "description" and current_pkg:
            pkg(current_pkg).description += line + "\n"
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

    expanded_subs: list[SpecSubpackage] = []
    for sp in subpkgs.values():
        expanded_subs.append(
            SpecSubpackage(
                name=_expand(sp.name, macros),
                summary=_expand(sp.summary, macros),
                license=_expand(sp.license, macros),
                requires=[_expand(v, macros) for v in sp.requires],
                files=[_expand(v, macros) for v in sp.files],
                description=sp.description.strip(),
            )
        )

    spec = Spec(
        path=path,
        name=_expand(name, macros),
        version=_expand(version, macros),
        release=_expand(tag("release", "1"), macros),
        summary=_expand(tag("summary"), macros),
        license=_expand(tag("license", "MIT"), macros),
        url=_expand(tag("url") or tag("Url"), macros) or None,
        sources=[_source_filename(_expand(s, macros)) for s in tag_all("source")],
        patches=[_source_filename(_expand(s, macros)) for p in tag_all("patch") for s in [p]],
        build_arch=_expand(tag("buildarch"), macros) or None,
        build_requires=[_expand(v, macros) for v in tags.get("buildrequires", [])],
        requires=[_expand(v, macros) for v in tags.get("requires", [])],
        description="\n".join(sections.get("description", [])).strip(),
        prep="\n".join(sections.get("prep", [])).strip(),
        build="\n".join(sections.get("build", [])).strip(),
        install="\n".join(sections.get("install", [])).strip(),
        files="\n".join(sections.get("files", [])).strip(),
        macros=macros,
        subpackages=expanded_subs,
        main_files=[_expand(v, macros) for v in main_files],
    )
    spec.sources = [s for s in spec.sources if s]
    spec.patches = [p for p in spec.patches if p]
    return spec


def _section_package_name(main: str, args: str) -> str | None:
    """RPM subpackage name for %package / %files / %description, or None for main."""
    args = (args or "").strip()
    nflag = _NFLAG.search(args)
    if nflag:
        return nflag.group(1)
    leftover = _SECTION_FLAG.sub("", args).strip()
    if not leftover:
        return None
    token = leftover.split()[0]
    if token.startswith("-"):
        return None
    return f"{main}-{token}"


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


_WIN_UNSAFE = re.compile(r'[<>:"/\\|?*]+')
_STRAY_MACRO = re.compile(r"%\{[^{}]*\}|%[A-Za-z_][A-Za-z0-9._]*")


def recipe_pv(version: str) -> str:
    """BitBake PV / filename token: drop unexpanded RPM macros and Windows-illegal chars."""
    text = (version or "").strip()
    for _ in range(6):
        nxt = _STRAY_MACRO.sub("", text)
        if nxt == text:
            break
        text = nxt
    text = _WIN_UNSAFE.sub("", text)
    text = re.sub(r"\s+", "", text)
    text = text.strip("._-")
    return text or "0"


def _eval_rpm_if(expr: str, bconds: dict[str, bool], macros: dict[str, str]) -> bool:
    """Evaluate a spec %if expression. Unknown forms keep the block (True)."""
    text = (expr or "").strip()
    if not text:
        return True
    text = _WITH_REF.sub(lambda m: "1" if bconds.get(m.group(1), False) else "0", text)
    text = _WITHOUT_REF.sub(lambda m: "0" if bconds.get(m.group(1), False) else "1", text)
    text = _expand(text, macros)
    text = text.replace("!=", " <> ")
    text = text.replace("&&", " and ")
    text = text.replace("||", " or ")
    text = text.replace("!", " not ")
    text = text.replace(" <> ", " != ")
    text = re.sub(r"\s+", " ", text).strip()
    if not text or not _SAFE_IF.match(text):
        return True
    try:
        return bool(eval(text, {"__builtins__": {}}, {}))  # noqa: S307 — digits/and/or only
    except Exception:
        return True


def _matching_brace(value: str, open_idx: int) -> int | None:
    depth = 0
    for idx in range(open_idx, len(value)):
        if value[idx] == "{":
            depth += 1
        elif value[idx] == "}":
            depth -= 1
            if depth == 0:
                return idx
    return None


def _eval_macro(inner: str, macros: dict[str, str]) -> str:
    inner = inner.strip()
    if inner.startswith("?"):
        rest = inner[1:]
        invert = rest.startswith("!")
        if invert:
            rest = rest[1:]
        name, alt = rest, None
        colon = rest.find(":")
        if colon >= 0:
            name, alt = rest[:colon], rest[colon + 1 :]
        name = name.strip()
        defined = name in macros
        if invert:
            return _expand(alt or "", macros) if not defined else ""
        if not defined:
            return ""
        return _expand(alt, macros) if alt is not None else macros[name]
    if inner in _RPM_PATHS:
        return _RPM_PATHS[inner]
    if inner in macros:
        return macros[inner]
    return "%{" + inner + "}"


def _expand(value: str, macros: dict[str, str]) -> str:
    if not value:
        return value
    previous = None
    current = value
    for _ in range(12):
        if current == previous:
            break
        previous = current
        pieces: list[str] = []
        idx = 0
        while idx < len(current):
            if current.startswith("%{", idx):
                end = _matching_brace(current, idx + 1)
                if end is None:
                    pieces.append(current[idx])
                    idx += 1
                    continue
                pieces.append(_eval_macro(current[idx + 2 : end], macros))
                idx = end + 1
            else:
                pieces.append(current[idx])
                idx += 1
        current = "".join(pieces)
    return current.strip()


def _source_filename(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    if "/" in value or value.startswith("http"):
        return value.rstrip("/").rsplit("/", 1)[-1]
    return value
