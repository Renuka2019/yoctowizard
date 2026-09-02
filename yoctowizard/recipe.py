"""Turn a parsed spec + SOURCES files into a BitBake recipe and file copies."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from yoctowizard.catalog import package_in_image
from yoctowizard.git_packages import GitPackage
from yoctowizard.rpm_map import is_factory_runtime, source_package
from yoctowizard.spec_parser import recipe_pv, yocto_license

_TARBALL = re.compile(r"\.(tar\.(gz|bz2|xz)|tgz|zip)$", re.IGNORECASE)
# Signature/key files from Fedora specs — not required to generate a recipe.
_OPTIONAL_SOURCE = re.compile(r"\.(sig|asc|gpg)$", re.IGNORECASE)

# Fail-closed image selection uses this registry.  Generic conversion remains
# available for side-compilation experiments, but it does not make a package
# eligible for the Rocket runtime.
VALIDATED_RUNTIME_ADAPTERS = {
    "attr": "attr-autotools-v1",
    "acl": "acl-autotools-v1",
}


@dataclass
class GeneratedRecipe:
    name: str
    version: str
    recipe_filename: str
    content: str
    source_name: str = ""
    adapter: str | None = None
    files: dict[str, Path] = field(default_factory=dict)
    in_image: bool = False
    missing_sources: list[str] = field(default_factory=list)
    skip: bool = False


def recipe_from_package(pkg: GitPackage) -> GeneratedRecipe:
    spec = pkg.spec
    raw_name = spec.recipe_name
    local = bool(pkg.catalog and pkg.catalog.local)
    name = raw_name if local else f"git-{raw_name}"
    version = recipe_pv(spec.version)
    if pkg.catalog and pkg.catalog.build == "kernel":
        return GeneratedRecipe(
            name="linux",
            version=version,
            recipe_filename="",
            content="",
            source_name=raw_name,
            adapter=VALIDATED_RUNTIME_ADAPTERS.get(raw_name),
            skip=True,
            missing_sources=[],
        )

    files: dict[str, Path] = {}
    missing: list[str] = []

    wanted = list(spec.sources) + list(spec.patches)
    if not wanted:
        wanted = [p.name for p in pkg.source_files]

    for filename in wanted:
        if _OPTIONAL_SOURCE.search(filename):
            continue
        match = _locate(pkg.source_dir, filename)
        if match:
            files[match.name] = match
        else:
            missing.append(filename)

    for extra in pkg.source_files:
        if extra.name not in files and extra.name not in {".gitkeep"}:
            # Do not add leftover version tarballs (e.g. bash-5.2.21 next to 5.1).
            if _TARBALL.search(extra.name):
                continue
            files[extra.name] = extra

    src_names = [n for n in files if n != ".gitkeep"]
    if missing and not src_names:
        return GeneratedRecipe(
            name=name,
            version=version,
            recipe_filename="",
            content="",
            source_name=raw_name,
            adapter=VALIDATED_RUNTIME_ADAPTERS.get(raw_name),
            skip=True,
            missing_sources=missing,
        )
    # Extra SourceN tarballs from unevaluated %if (e.g. db-*.tar.gz) must not
    # block a recipe when the real upstream archive is already on git.
    if any(_TARBALL.search(n) for n in src_names):
        missing = [m for m in missing if not _TARBALL.search(m)]

    src_uri_lines = [f"    file://{n} \\" for n in src_names]
    src_uri = "\n".join(src_uri_lines)

    tarball = next((n for n in src_names if _TARBALL.search(n)), None)
    unpack_dir = _unpack_dir(raw_name, version, tarball) if tarball else ""
    if tarball and unpack_dir:
        s_assign = f'S = "${{WORKDIR}}/{unpack_dir}"'
    else:
        s_assign = 'S = "${WORKDIR}"'

    build_kind = pkg.catalog.build if pkg.catalog else _guess_build(pkg)
    adapter = VALIDATED_RUNTIME_ADAPTERS.get(raw_name)

    inherits: list[str] = []
    if spec.is_noarch or build_kind == "install":
        inherits.append("allarch")
    if build_kind == "autotools" and tarball:
        inherits.append("autotools")
        if _needs_gettext(spec):
            inherits.append("gettext")
    inherit_line = f"inherit {' '.join(inherits)}\n" if inherits else ""
    extra_lines = _oe_compat_lines(name, raw_name)

    compile_fn, install_fn, extra_conf = _tasks_from_spec(pkg, build_kind, tarball is not None)
    extra_conf_line = f'EXTRA_OECONF += "{extra_conf}"\n' if extra_conf else ""
    depends_line = _depends_from_spec(spec)
    summary = _bb_str(spec.summary or name)
    description = _bb_str(spec.description or spec.summary or name)
    license, packaging = _rpm_packaging(spec, name, local)
    lic_line, files = _license_line(license, files)

    content = f'''SUMMARY = "{summary}"
DESCRIPTION = "{description}"
HOMEPAGE = "{spec.url or ""}"
LICENSE = "{license}"
{lic_line}
PV = "{version}"
PR = "1"

# Spec is the input and is never modified (same as mcp-mock).
# This .bb is generated from {spec.path.name} + SOURCES. Not rpmbuild.
# SRC_URI is file:// only — BitBake does not download this package.
# Runtime adapter: {adapter or "unvalidated-side-compile"}

SRC_URI = "\\
{src_uri}
"

{s_assign}
{depends_line}{extra_conf_line}{inherit_line}{extra_lines}{packaging}{compile_fn}{install_fn}'''
    return GeneratedRecipe(
        name=name,
        version=version,
        recipe_filename=f"{name}_{version}.bb",
        content=content,
        source_name=raw_name,
        adapter=adapter,
        files=files,
        in_image=_in_image(pkg, name),
        missing_sources=missing,
    )


def _bb_str(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()


_FILE_PREFIX = re.compile(
    r"^(?:"
    r"%attr\([^)]*\)|"
    r"%config(?:\([^)]*\))?|"
    r"%dir|"
    r"%verify(?:\([^)]*\))?|"
    r"%caps(?:\([^)]*\))?"
    r")\s+",
    re.IGNORECASE,
)
_SKIP_FILES = re.compile(
    r"^%(defattr|ghost|exclude|license|doc|global|define)\b|^%\{!",
    re.IGNORECASE,
)
_VER_OPS = re.compile(r"\s*(=|>=|<=|>|<)\s*.*$")

# Fedora BuildRequires → our recipes (same PN as the spec). *-native = host tools.
_BR_TO_DEPENDS = {
    "libattr-devel": "git-attr",
    "attr-devel": "git-attr",
    "libacl-devel": "git-acl",
    "acl-devel": "git-acl",
    "gettext": "gettext-native",
    "gettext-devel": "gettext-native",
    "pkgconfig": "pkgconfig-native",
    "pkg-config": "pkgconfig-native",
    "pkgconf": "pkgconfig-native",
    "zlib-devel": "zlib",
    "openssl-devel": "openssl",
    "ncurses-devel": "ncurses",
    "readline-devel": "readline",
    "libcap-devel": "libcap",
    "pam-devel": "pam",
    "pcre2-devel": "pcre2",
    "pcre-devel": "pcre2",
    "bzip2-devel": "bzip2",
    "elfutils-devel": "elfutils",
    "libelf-devel": "elfutils",
    "expat-devel": "expat",
    "bison": "bison-native",
    "flex": "flex-native",
    "m4": "m4-native",
    "bc": "bc-native",
}

_EXTRA_PROVIDES = {
    "pam": "libpam",
    "procps-ng": "procps",
    "iproute": "iproute2",
}


def _in_image(pkg: GitPackage, name: str) -> bool:
    if name in {"git-attr", "git-acl"}:
        return True
    if pkg.catalog:
        return package_in_image(pkg.catalog)
    return False


def _oe_compat_lines(name: str, source_name: str) -> str:
    bits: list[str] = []
    if name.startswith("git-"):
        # Build-time and package-time aliases let target dependencies resolve
        # to a validated git recipe without masking the Poky recipe that also
        # supplies useful *-native variants.
        provider = _EXTRA_PROVIDES.get(source_name, source_name)
        bits.append(f'PROVIDES += "{provider}"')
        bits.append(f'RPROVIDES:${{PN}} += "{provider}"')
    extra = _EXTRA_PROVIDES.get(source_name)
    if extra and not name.startswith("git-"):
        bits.append(f'PROVIDES += "{extra}"')
    return "".join(f"{b}\n" for b in bits)


_BR_SKIP = {
    "gcc",
    "gcc-c++",
    "make",
    "libtool",
    "autoconf",
    "automake",
    "gnupg2",
    "gnupg",
    "gawk",
    "sed",
    "grep",
    "bash",
    "coreutils",
    "findutils",
    "diffutils",
    "tar",
    "gzip",
    "xz",
    "which",
    "perl",
    "python3",
    "python3-devel",
}


def _rpm_packaging(spec, _recipe_pn: str, _local: bool) -> tuple[str, str]:
    """Map spec %package/%files to BitBake PACKAGES/FILES.

    Recipe PN is git-acl so Poky acl/libacl stay. Extra packages are
    namespaced under ${PN} (libacl -> ${PN}-libacl).
    """
    main_lic = yocto_license(spec.license)
    if not spec.subpackages:
        return main_lic, ""

    extras: list[tuple[object, list[str]]] = []
    for sp in spec.subpackages:
        mapped = _oe_file_list(sp.files)
        if mapped:
            extras.append((sp, mapped))
    main_files = _oe_file_list(spec.main_files)
    if not extras and not main_files:
        return main_lic, ""

    licenses = [main_lic]
    lines = [
        "# Spec %package/%files split (same split mcp-mock uses).",
        "# BitBake names are ${PN}-* so Poky acl/libacl remain in the sysroot.",
        "# Not rpmbuild: no scriptlets, NEVRA, or %changelog.",
    ]

    bb_names: list[str] = []
    spec_to_bb = {spec.name: "${PN}"}
    for sp, _files in extras:
        bb = _bb_extra_pkg(sp.name, spec.name)
        bb_names.append(bb)
        spec_to_bb[sp.name] = bb

    if bb_names:
        extra_pkgs = [b for b in bb_names if not _is_oe_stock_pkg(b)]
        if extra_pkgs:
            lines.append(f'PACKAGES =+ "{" ".join(extra_pkgs)}"')

    if main_files:
        lines.append(_files_assign("${PN}", main_files))
        lines.append(f'LICENSE:${{PN}} = "{main_lic}"')

    for (sp, files), bb in zip(extras, bb_names):
        lines.append(_files_assign(bb, files))
        if sp.summary:
            lines.append(f'SUMMARY:{bb} = "{_bb_str(sp.summary)}"')
        sp_lic = yocto_license(sp.license) if sp.license else main_lic
        licenses.append(sp_lic)
        lines.append(f'LICENSE:{bb} = "{sp_lic}"')
        rdeps = _rdepends(sp.requires, spec_to_bb, spec.name)
        if rdeps:
            lines.append(f'RDEPENDS:{bb} += "{" ".join(rdeps)}"')

    main_rdeps = _rdepends(spec.requires, spec_to_bb, spec.name)
    if main_rdeps:
        lines.append(f'RDEPENDS:${{PN}} += "{" ".join(main_rdeps)}"')

    unique = list(dict.fromkeys(licenses))
    combined = " & ".join(unique)
    return combined, "\n".join(lines) + "\n"


def _bb_extra_pkg(sp_name: str, spec_name: str) -> str:
    """Namespace a spec subpackage under ${PN} (libacl -> ${PN}-libacl).

    RPM uses -devel; BitBake QA (dev-so) requires the package name to end
    in -dev, so libacl-devel becomes ${PN}-libacl-dev.
    """
    if sp_name == spec_name:
        return "${PN}"
    prefix = spec_name + "-"
    if sp_name.startswith(prefix):
        suffix = sp_name[len(prefix) :]
    else:
        suffix = sp_name
    if suffix.endswith("-devel"):
        suffix = suffix[: -len("-devel")] + "-dev"
    elif suffix == "devel":
        suffix = "dev"
    return "${PN}-" + suffix


_OE_STOCK_SUFFIXES = frozenset({"dev", "dbg", "doc", "src", "staticdev", "locale"})


def _is_oe_stock_pkg(bb: str) -> bool:
    """True for packages already in BitBake's default PACKAGES.

    PACKAGES =+ "${PN}-dev" duplicates ${PN}-dev and fails QA packages-list.
    """
    if bb == "${PN}":
        return True
    prefix = "${PN}-"
    if bb.startswith(prefix):
        return bb[len(prefix) :] in _OE_STOCK_SUFFIXES
    return False


def _files_assign(override: str, paths: list[str]) -> str:
    if len(paths) == 1:
        return f'FILES:{override} = "{paths[0]}"'
    body = "\n".join(f"    {p} \\" for p in paths)
    return f'FILES:{override} = "\\\n{body}\n"'


def _oe_file_list(lines: list[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#") or _SKIP_FILES.match(s):
            continue
        while True:
            nxt = _FILE_PREFIX.sub("", s).strip()
            if nxt == s:
                break
            s = nxt
        if not s or s.startswith("%") or "%{" in s:
            continue
        if s not in out:
            out.append(s)
    return out


def _rdepends(requires: list[str], spec_to_bb: dict[str, str], spec_name: str = "") -> list[str]:
    """Runtime deps: same-spec subpackages plus GitHub git-* providers.

    Spec Requires like libattr-devel are Fedora RPM names. They map to
    git-attr, not to a Fedora NEVRA.
    """
    out: list[str] = []
    for raw in requires:
        for part in raw.split(","):
            part = part.strip()
            if not part or part.startswith("/") or part.lower().startswith("rpmlib"):
                continue
            if "(" in part:
                continue
            name = _VER_OPS.sub("", part).strip().split()[0] if part else ""
            if not name or not re.match(r"^[A-Za-z0-9._+-]+$", name):
                continue
            mapped = spec_to_bb.get(name)
            if not mapped:
                src = source_package(name)
                if not src or src == spec_name or is_factory_runtime(src):
                    continue
                mapped = f"git-{src}"
            if mapped not in out:
                out.append(mapped)
    return out


def _needs_gettext(spec) -> bool:
    """Autotools recipes that use translations need inherit gettext."""
    if any("gettext" in br.lower() for br in spec.build_requires):
        return True
    blob = f"{spec.prep}\n{spec.build}\n{spec.install}\n{spec.files}"
    return bool(re.search(r"%find_lang|AM_GNU_GETTEXT", blob, re.IGNORECASE))


def _br_names(raw: str) -> list[str]:
    """Split a BuildRequires line into RPM names (handles 'texinfo bison')."""
    names: list[str] = []
    for part in raw.split(","):
        part = part.strip()
        if not part or part.startswith("/") or "(" in part:
            continue
        if _VER_OPS.search(part):
            name = _VER_OPS.sub("", part).strip().split()[0]
            if name:
                names.append(name.lower())
            continue
        names.extend(tok.lower() for tok in part.split() if tok)
    return names


def _depends_from_spec(spec) -> str:
    """Map spec BuildRequires to OE DEPENDS (not Fedora RPM names)."""
    deps: list[str] = []
    for raw in spec.build_requires:
        for name in _br_names(raw):
            if not name or name in _BR_SKIP:
                continue
            mapped = _BR_TO_DEPENDS.get(name)
            if mapped and mapped not in deps:
                deps.append(mapped)
    if _needs_gettext(spec) and "gettext-native" not in deps:
        deps.append("gettext-native")
    if not deps:
        return ""
    return f'DEPENDS += "{" ".join(deps)}"\n'


def _locate(source_dir: Path, filename: str) -> Path | None:
    direct = source_dir / filename
    if direct.is_file():
        return direct
    matches = list(source_dir.glob(filename))
    if matches:
        return matches[0]
    stem = Path(filename).name
    again = source_dir / stem
    return again if again.is_file() else None


def _unpack_dir(name: str, version: str, tarball: str) -> str:
    base = tarball
    for ext in (".tar.xz", ".tar.bz2", ".tar.gz", ".tgz", ".zip"):
        if base.lower().endswith(ext):
            base = base[: -len(ext)]
            break
    if name == "iputils" and not base.startswith("iputils"):
        return f"iputils-{version}"
    if name == "tzdata":
        return ""
    return base


def _license_line(license: str, files: dict[str, Path]) -> tuple[str, dict[str, Path]]:
    for candidate in ("LICENSE", "COPYING", "LICENCE"):
        if candidate in files:
            md5 = hashlib.md5(files[candidate].read_bytes()).hexdigest()
            return f'LIC_FILES_CHKSUM = "file://{candidate};md5={md5}"', files
    common = {
        # Kirkstone meta/files/common-licenses (not generic SPDX dumps).
        "MIT": ("MIT", "0835ade698e0bcf8506ecda2f7b4f302"),
        "GPL-2.0-only": ("GPL-2.0-only", "801f80980d171dd6425610833a22dbe6"),
        "GPL-2.0-or-later": ("GPL-2.0-or-later", "fed54355545ffd980b814dab4a3b312c"),
        "GPL-3.0-only": ("GPL-3.0-only", "c79ff39f19dfec6d293b95dea7b07891"),
        "GPL-3.0-or-later": ("GPL-3.0-or-later", "1c76c4cc354acaac30ed4d5eefea7245"),
        "LGPL-2.1-or-later": ("LGPL-2.1-or-later", "2a4f4fd2128ea2f65047ee63fbca9f68"),
        "LGPL-2.0-or-later": ("LGPL-2.0-or-later", "6d2d9952d88b50a51a5c73dc431d06c7"),
        "Apache-2.0": ("Apache-2.0", "89aea4e17d99a7cacdbeed46a0096b10"),
        "BSD-3-Clause": ("BSD-3-Clause", "550794465ba0ec5312d6919e203a55f9"),
        "Zlib": ("Zlib", "87f239f408daca8a157858e192597633"),
        "ISC": ("ISC", "f3b90e78ea0cffb20bf5cca7947a896d"),
    }
    entries: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"\s*[&|]\s*", license):
        part = part.strip()
        if not part or part in seen:
            continue
        seen.add(part)
        spdx, md5 = common.get(part, ("MIT", "0835ade698e0bcf8506ecda2f7b4f302"))
        entries.append(f"file://${{COMMON_LICENSE_DIR}}/{spdx};md5={md5}")
    if len(entries) == 1:
        line = f'LIC_FILES_CHKSUM = "{entries[0]}"'
    else:
        joined = " \\\n                    ".join(entries)
        line = f'LIC_FILES_CHKSUM = "{joined}"'
    return line, files


_COMPLEX_SPEC = re.compile(
    r"%if(?:n?arch)?\b|%endif\b|%else\b|%bcond|%\{with|%\{without|%lua\b|%\{expand",
    re.IGNORECASE,
)
# Fedora/CentOS Stream specs: read headers, do not dump rpm macros into BitBake.
_FEDORA_STYLE = re.compile(
    r"%make_build|%make_install|%find_lang|%gpgverify|%ldconfig|%autosetup|\$RPM_BUILD_ROOT",
    re.IGNORECASE,
)


def _spec_is_simple(spec) -> bool:
    blob = f"{spec.prep}\n{spec.build}\n{spec.install}"
    return not _COMPLEX_SPEC.search(blob) and not _FEDORA_STYLE.search(blob)


def _rpm_line_to_bitbake(line: str) -> str | None:
    s = line.strip()
    if not s or s.startswith("#"):
        return None
    if s.startswith(("%setup", "%autosetup", "%autopatch", "%patch")):
        return None
    if s == "%configure" or s.startswith("%configure "):
        return None
    s = (
        s.replace("%{buildroot}", "${D}")
        .replace("%{_buildroot}", "${D}")
        .replace("%{_bindir}", "${bindir}")
        .replace("%{_sbindir}", "${sbindir}")
        .replace("%{_libdir}", "${libdir}")
        .replace("%{_datadir}", "${datadir}")
        .replace("%{_sysconfdir}", "${sysconfdir}")
        .replace("%{_mandir}", "${mandir}")
        .replace("%{_includedir}", "${includedir}")
        .replace("%{_prefix}", "${prefix}")
        .replace("%{__make}", "oe_runmake")
        .replace("%make_install", "oe_runmake install DESTDIR=${D}")
        .replace("%make_build", "oe_runmake")
    )
    s = re.sub(r"%\{\?_smp_mflags\}", "", s)
    s = re.sub(r"\bmake\b", "oe_runmake", s)
    return s


def _shell_block(text: str) -> str:
    lines = [_rpm_line_to_bitbake(line) for line in text.splitlines()]
    kept = [line for line in lines if line]
    if not kept:
        return "    :"
    return "\n".join(f"    {line}" for line in kept)


def _configure_args(build: str) -> str:
    """One-line Fedora `%configure --foo` → EXTRA_OECONF. Skip `%configure $(`."""
    for line in build.splitlines():
        s = line.strip()
        if s == "%configure":
            return ""
        if s.startswith("%configure "):
            rest = s[len("%configure ") :].strip()
            # ncurses (and similar) use: %configure $( echo $flags ... )
            # That is not a BitBake extra-conf list; stuffing "$(" into
            # EXTRA_OECONF makes autotools.bbclass unparsable.
            if rest.startswith("$(") or rest.startswith("`"):
                return ""
            if "$(" in rest:
                return ""
            return _bb_str(rest)
    return ""


def _uses_plain_autoconf(spec) -> bool:
    """True when the spec runs autoconf, not full autoreconf/aclocal.

    GNU bash (and similar) ship configure.ac that includes m4 files which
    are not in the tarball. Fedora runs `autoconf` only; BitBake's
    autotools class runs autoreconf/aclocal and fails on missing m4.
    """
    blob = spec.build
    if re.search(r"\bautoreconf\b", blob):
        return False
    return bool(re.search(r"(?m)^\s*autoconf\b", blob))


def _tasks_from_spec(
    pkg: GitPackage, build_kind: str, has_tarball: bool
) -> tuple[str, str, str]:
    """Build tasks from the spec. The spec file itself is never edited."""
    spec = pkg.spec
    extra = _configure_args(spec.build)
    if _spec_is_simple(spec) and (spec.build.strip() or spec.install.strip()):
        compile_body = _shell_block(spec.build)
        install_body = _shell_block(spec.install)
        if compile_body.strip() == ":":
            compile_fn = ""
        else:
            compile_fn = f"do_compile() {{\n{compile_body}\n}}\n\n"
        if install_body.strip() == ":":
            install_fn = ""
        else:
            install_fn = f"do_install() {{\n{install_body}\n}}\n"
        return compile_fn, install_fn, extra
    compile_fn, install_fn = _tasks(build_kind, pkg, has_tarball)
    if build_kind == "autotools" and _uses_plain_autoconf(spec):
        # autotools.bbclass sets B=${WORKDIR}/build. autoconf must run
        # in ${S} (where configure.ac is). bash does not out-of-tree well.
        compile_fn = (
            'B = "${S}"\n'
            "do_configure() {\n"
            "    cd ${S}\n"
            "    rm -f y.tab.c y.tab.h\n"
            "    autoconf\n"
            "    oe_runconf\n"
            "}\n\n"
        ) + compile_fn
    return compile_fn, install_fn, extra


def _tasks(build_kind: str, pkg: GitPackage, has_tarball: bool) -> tuple[str, str]:
    if build_kind == "make":
        return (
            """do_compile() {
    oe_runmake
}

""",
            """do_install() {
    oe_runmake install DESTDIR=${D} PREFIX=${prefix}
}
""",
        )
    if build_kind == "install":
        script = next((p.name for p in pkg.source_files if p.suffix == ".sh"), "install.sh")
        dest_name = pkg.spec.recipe_name
        return (
            "do_compile() {\n    :\n}\n\n",
            f"""do_install() {{
    install -d ${{D}}${{bindir}}
    install -m 0755 ${{S}}/{script} ${{D}}${{bindir}}/{dest_name}
}}
""",
        )
    if build_kind == "busybox":
        return (
            """do_configure() {
    oe_runmake defconfig
}

do_compile() {
    oe_runmake
}

""",
            """do_install() {
    oe_runmake install CONFIG_PREFIX=${D}
}
""",
        )
    if build_kind == "openssl":
        return (
            """do_configure() {
    perl ./Configure linux-generic64 --prefix=${prefix} --openssldir=${sysconfdir}/ssl
}

do_compile() {
    oe_runmake
}

""",
            """do_install() {
    oe_runmake DESTDIR=${D} install
}
""",
        )
    if build_kind == "tzdata":
        return (
            "do_compile() {\n    :\n}\n\n",
            """do_install() {
    install -d ${D}${datadir}/zoneinfo
    cp -a ${S}/* ${D}${datadir}/zoneinfo/ || true
}
""",
        )
    if has_tarball and build_kind == "autotools":
        return "", ""
    return (
        """do_compile() {
    oe_runmake
}

""",
        """do_install() {
    oe_runmake install DESTDIR=${D}
}
""",
    )


def _guess_build(pkg: GitPackage) -> str:
    text = f"{pkg.spec.build}\n{pkg.spec.install}".lower()
    if "defconfig" in text:
        return "busybox"
    if "%configure" in text or "./configure" in text or "%make_build" in text:
        return "autotools"
    if pkg.spec.is_noarch:
        return "install"
    if "make" in text:
        return "make"
    return "autotools"
