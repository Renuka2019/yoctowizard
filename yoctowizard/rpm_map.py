"""Map Fedora/CentOS RPM names to git source-package folders.

BuildRequires and Requires use subpackage names (libacl, openssl-devel).
GitHub stores one folder per src.rpm (acl, openssl).
"""

from __future__ import annotations

import re

_MACRO = re.compile(r"%\{[^}]+\}")
_VER_OPS = re.compile(r"\s*(=|>=|<=|>|<)\s*.*$")
_ISA = re.compile(r"\([^)]*\)$")

# rpmbuild host toolchain — Poky *-native / cross-gcc, never an image package.
HOST_TOOLCHAIN = {
    "gcc",
    "gcc-c++",
    "gcc-g++",
    "g++",
    "make",
    "cmake",
    "ninja",
    "meson",
    "libtool",
    "autoconf",
    "automake",
    "autoconf-archive",
    "gnupg",
    "gnupg2",
    "perl",
    "python3",
    "python3-devel",
    "python3-setuptools",
    "python3-wheel",
    "python3-pip",
    "python3-sphinx",
    "redhat-rpm-config",
    "fedora-rpm-macros",
    "epel-rpm-macros",
    "kernel-srpm-macros",
    "efi-srpm-macros",
    "annobin",
    "annobin-annocheck",
    "glibc-static",
    "gcc-plugin-annobin",
}

# Appear in Requires but are libc/init/identity — OE still builds these.
FACTORY_RUNTIME = {
    "glibc",
    "glibc-common",
    "glibc-devel",
    "glibc-headers",
    "glibc-gconv-extra",
    "glibc-langpack-en",
    "filesystem",
    "setup",
    "basesystem",
    "systemd",
    "systemd-libs",
    "systemd-udev",
    "dbus",
    "dbus-libs",
    "gcc",
}

# RPM capability / folder aliases (src.rpm Name on CentOS Stream).
_SOURCE_ALIASES = {
    "libattr": "attr",
    "libacl": "acl",
    "shadow-utils": "shadow",
    "iproute": "iproute2",
    "procps": "procps-ng",
    "linux-pam": "pam",
    "pam": "pam",
    "openssl-libs": "openssl",
    "libzstd": "zstd",
    "libxcrypt": "libxcrypt",
    "pcre": "pcre2",
    "libpcre2": "pcre2",
    "libpcre": "pcre2",
    "libselinux": "libselinux",
    "libsepol": "libsepol",
    "libcap": "libcap",
    "libcap-ng": "libcap-ng",
    "elfutils-libelf": "elfutils",
    "elfutils-libs": "elfutils",
    "libelf": "elfutils",
    "pkgconf-pkg-config": "pkgconf",
    "pkgconfig": "pkgconf",
    "pkg-config": "pkgconf",
    "ca-certificates": "ca-certificates",
    "python3-dnf": "dnf",
    "python3-rpm": "rpm",
    "rpm-libs": "rpm",
    "rpm-build-libs": "rpm",
    "libdnf": "libdnf",
    "librepo": "librepo",
    "libsolv": "libsolv",
    "gpgme": "gpgme",
    "libassuan": "libassuan",
    "libgpg-error": "libgpg-error",
    "sqlite": "sqlite",
    "sqlite-libs": "sqlite",
    "libsqlite3x": "sqlite",
    "libcurl": "curl",
    "libnghttp2": "nghttp2",
    "libssh": "libssh",
    "openldap": "openldap",
    "krb5-libs": "krb5",
    "libcom_err": "e2fsprogs",
    "e2fsprogs-libs": "e2fsprogs",
    "libss": "e2fsprogs",
    "libuuid": "util-linux",
    "libblkid": "util-linux",
    "libmount": "util-linux",
    "libsmartcols": "util-linux",
    "libfdisk": "util-linux",
    "util-linux-core": "util-linux",
    "ncurses-libs": "ncurses",
    "ncurses-base": "ncurses",
    "readline": "readline",
    "bzip2-libs": "bzip2",
    "xz-libs": "xz",
    "zlib": "zlib",
    "libz": "zlib",
    "popt": "popt",
    "lua-libs": "lua",
    "libarchive": "libarchive",
    "file-libs": "file",
    "findutils": "findutils",
    "coreutils-common": "coreutils",
    "coreutils-single": "coreutils",
    "bash-completion": "bash-completion",
    "which": "which",
    "gawk": "gawk",
    "sed": "sed",
    "grep": "grep",
    "tar": "tar",
    "gzip": "gzip",
    "xz": "xz",
    "bzip2": "bzip2",
    "less": "less",
    "psmisc": "psmisc",
    "kmod-libs": "kmod",
    "openssh-clients": "openssh",
    "openssh-server": "openssh",
    "wget": "wget",
    "curl": "curl",
    "iputils": "iputils",
    "sudo": "sudo",
    "tzdata": "tzdata",
    "gettext-libs": "gettext",
    "gettext-runtime": "gettext",
}

_DROP_SUFFIXES = (
    "-debuginfo",
    "-debugsource",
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
    "-help",
    "-manual",
)


def rpm_tokens(raw: str) -> list[str]:
    """Split one Requires/BuildRequires line into RPM names."""
    names: list[str] = []
    cleaned = _MACRO.sub("", raw)
    for part in cleaned.split(","):
        part = part.strip()
        if not part or part.startswith("/"):
            continue
        lower = part.lower()
        if lower.startswith("rpmlib") or lower.startswith("config("):
            continue
        if "(" in part and not part.lower().startswith("pkgconfig("):
            continue
        if part.lower().startswith("pkgconfig("):
            inner = part[part.find("(") + 1 : part.rfind(")")]
            if inner:
                names.append(inner.strip().lower())
            continue
        if _VER_OPS.search(part):
            name = _VER_OPS.sub("", part).strip().split()[0]
            if name:
                names.append(name)
            continue
        names.extend(tok for tok in part.split() if tok and not tok.startswith("-"))
    return names


def source_package(rpm_name: str) -> str | None:
    """Src.rpm / git folder for an RPM name, or None to ignore."""
    name = rpm_name.strip()
    if not name:
        return None
    name = _MACRO.sub("", name).strip()
    name = _ISA.sub("", name).strip()
    name = name.lower()
    if not name or name in HOST_TOOLCHAIN:
        return None
    if "/" in name or name.startswith(("%", "$", "{")):
        return None
    if ".so" in name or "(" in name or ")" in name:
        return None
    if name.startswith("perl(") or name.startswith("python3("):
        return None
    # CentOS/Fedora src.rpm is grub2; "grub" and grub2-* binaries share that tree.
    if name == "grub" or name == "grub2" or name.startswith("grub2-"):
        return "grub2"
    for suffix in _DROP_SUFFIXES:
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    if name.endswith("-devel"):
        name = name[: -len("-devel")]
    elif name.endswith("-dev"):
        name = name[: -len("-dev")]
    elif name.endswith("-libs"):
        stem = name[: -len("-libs")]
        name = _SOURCE_ALIASES.get(name, _SOURCE_ALIASES.get(stem, stem))
        return name or None
    aliased = _SOURCE_ALIASES.get(name, name)
    if aliased in HOST_TOOLCHAIN:
        return None
    return aliased or None


def is_factory_runtime(source_name: str) -> bool:
    return source_name in FACTORY_RUNTIME


def is_host_toolchain(source_name: str) -> bool:
    return source_name in HOST_TOOLCHAIN
