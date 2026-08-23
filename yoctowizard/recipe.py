"""Turn a parsed spec + SOURCES files into a BitBake recipe and file copies."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from yoctowizard.git_packages import GitPackage
from yoctowizard.spec_parser import yocto_license

_TARBALL = re.compile(r"\.(tar\.(gz|bz2|xz)|tgz|zip)$", re.IGNORECASE)


@dataclass
class GeneratedRecipe:
    name: str
    version: str
    recipe_filename: str
    content: str
    files: dict[str, Path] = field(default_factory=dict)
    in_image: bool = False
    missing_sources: list[str] = field(default_factory=list)
    skip: bool = False


def recipe_from_package(pkg: GitPackage) -> GeneratedRecipe:
    spec = pkg.spec
    raw_name = spec.recipe_name
    local = bool(pkg.catalog and pkg.catalog.local)
    # Poky already has busybox/zlib/openssh/…. Use git-<name> so our
    # recipes do not replace the boot image, but are still bitbake-able
    # from git sources: bitbake git-zlib
    name = raw_name if local else f"git-{raw_name}"
    if pkg.catalog and pkg.catalog.build == "kernel":
        return GeneratedRecipe(
            name="linux",
            version=spec.version,
            recipe_filename="",
            content="",
            skip=True,
            missing_sources=[],
        )

    version = spec.version
    files: dict[str, Path] = {}
    missing: list[str] = []

    wanted = list(spec.sources) + list(spec.patches)
    if not wanted:
        wanted = [p.name for p in pkg.source_files]

    for filename in wanted:
        match = _locate(pkg.source_dir, filename)
        if match:
            files[match.name] = match
        else:
            missing.append(filename)

    for extra in pkg.source_files:
        if extra.name not in files and extra.name not in {".gitkeep"}:
            files[extra.name] = extra

    src_names = [n for n in files if n != ".gitkeep"]
    if missing and not src_names:
        return GeneratedRecipe(
            name=name,
            version=version,
            recipe_filename="",
            content="",
            skip=True,
            missing_sources=missing,
        )

    src_uri_lines = [f"    file://{n} \\" for n in src_names]
    src_uri = "\n".join(src_uri_lines)

    tarball = next((n for n in src_names if _TARBALL.search(n)), None)
    unpack_dir = _unpack_dir(raw_name, version, tarball) if tarball else ""
    if tarball and unpack_dir:
        s_assign = f'S = "${{WORKDIR}}/{unpack_dir}"'
    else:
        s_assign = 'S = "${WORKDIR}"'

    license = yocto_license(spec.license)
    lic_line, files = _license_line(license, files)
    build_kind = pkg.catalog.build if pkg.catalog else _guess_build(pkg)

    inherits: list[str] = []
    if spec.is_noarch or build_kind == "install":
        inherits.append("allarch")
    if build_kind == "autotools" and tarball:
        inherits.append("autotools")
    inherit_line = f"inherit {' '.join(inherits)}\n" if inherits else ""

    compile_fn, install_fn, extra_conf = _tasks_from_spec(pkg, build_kind, tarball is not None)
    extra_conf_line = f'EXTRA_OECONF += "{extra_conf}"\n' if extra_conf else ""
    summary = _bb_str(spec.summary or name)
    description = _bb_str(spec.description or spec.summary or name)

    content = f'''SUMMARY = "{summary}"
DESCRIPTION = "{description}"
HOMEPAGE = "{spec.url or ""}"
LICENSE = "{license}"
{lic_line}
PV = "{version}"
PR = "r0"

# Spec is the input and is never modified (same as mcp-mock).
# This .bb is generated from {spec.path.name} + SOURCES. Not rpmbuild.
# SRC_URI is file:// only — BitBake does not download this package.

SRC_URI = "\\
{src_uri}
"

{s_assign}
{extra_conf_line}{inherit_line}{compile_fn}{install_fn}'''
    return GeneratedRecipe(
        name=name,
        version=version,
        recipe_filename=f"{name}_{version}.bb",
        content=content,
        files=files,
        in_image=local,
        missing_sources=missing,
    )


def _bb_str(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()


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
        "MIT": ("MIT", "0835ade698e0bcf8506ecda2f7b4f302"),
        "GPL-2.0-only": ("GPL-2.0-only", "b234ee4d69f5fce4486f80d734c8ae29"),
        "GPL-2.0-or-later": ("GPL-2.0-or-later", "b234ee4d69f5fce4486f80d734c8ae29"),
        "GPL-3.0-only": ("GPL-3.0-only", "1ebbd3e34237af26da5dc08a4e440464"),
        "GPL-3.0-or-later": ("GPL-3.0-or-later", "d32239bcb673463ab874e80d47fae504"),
        "LGPL-2.1-or-later": ("LGPL-2.1-or-later", "4fbd65380cdd255951079008b364516c"),
        "LGPL-2.0-or-later": ("LGPL-2.0-or-later", "5c213a12a0adc2d38e59790a7179de31"),
        "Apache-2.0": ("Apache-2.0", "c53fac0c6f1beb05ba6e90d49eaf3440"),
        "BSD-3-Clause": ("BSD-3-Clause", "550794465bafe11c1be13c0866d952b7"),
        "Zlib": ("Zlib", "8ddc2a77dbf1e809d41d21e80fe92226"),
        "ISC": ("ISC", "f24300972c5a1e27e83a64e76922169c"),
    }
    spdx, md5 = common.get(license, ("MIT", "0835ade698e0bcf8506ecda2f7b4f302"))
    line = f'LIC_FILES_CHKSUM = "file://${{COMMON_LICENSE_DIR}}/{spdx};md5={md5}"'
    return line, files


_COMPLEX_SPEC = re.compile(
    r"%if(?:n?arch)?\b|%endif\b|%else\b|%bcond|%\{with|%\{without|%lua\b|%\{expand",
    re.IGNORECASE,
)


def _spec_is_simple(spec) -> bool:
    blob = f"{spec.prep}\n{spec.build}\n{spec.install}"
    return not _COMPLEX_SPEC.search(blob)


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
    for line in build.splitlines():
        s = line.strip()
        if s == "%configure":
            return ""
        if s.startswith("%configure "):
            return _bb_str(s[len("%configure ") :].strip())
    return ""


def _tasks_from_spec(
    pkg: GitPackage, build_kind: str, has_tarball: bool
) -> tuple[str, str, str]:
    """Build tasks from the spec. The spec file itself is never edited."""
    spec = pkg.spec
    extra = _configure_args(spec.build) if _spec_is_simple(spec) else ""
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
        script = next((p.name for p in pkg.source_files if p.suffix == ".sh"), "mcp-banner.sh")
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
    if "%configure" in text or "./configure" in text:
        return "autotools"
    if pkg.spec.is_noarch:
        return "install"
    if "make" in text:
        return "make"
    return "autotools"
