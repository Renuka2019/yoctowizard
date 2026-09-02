"""Fetch public CentOS Stream / EPEL / Fedora src.rpm and extract spec+SOURCES.

Does not use MCP CVS or RHEL Customer Portal.
"""

from __future__ import annotations

import gzip
import io
import json
import lzma
import re
import struct
import tarfile
from pathlib import Path

from yoctowizard.catalog import BASIC_PACKAGES
from yoctowizard.git_packages import _download, materialize_tree
from yoctowizard.rpm_map import source_package

# Distro RPM name when it differs from our folder name.
SRPM_NAME = {
    "linux": "kernel",
    "shadow": "shadow-utils",
    "iproute2": "iproute",
    "grub": "grub2",
}

CENTOS_BASEOS = "https://mirror.stream.centos.org/9-stream/BaseOS/source/tree/Packages"
CENTOS_APPSTREAM = "https://mirror.stream.centos.org/9-stream/AppStream/source/tree/Packages"
EPEL9 = "https://dl.fedoraproject.org/pub/epel/9/Everything/source/tree/Packages"
FEDORA = "https://dl.fedoraproject.org/pub/fedora/linux/releases/41/Everything/source/tree/Packages"

_HREF = re.compile(r"""(?:href=["']|/| )([A-Za-z0-9._+-]+\.src\.rpm)["'\s|<]""", re.I)


def fetch_srpms(
    root: Path,
    names: list[str] | None = None,
    *,
    materialize: bool = True,
) -> list[tuple[str, str]]:
    """Download official src.rpm, keep it under SRPMS/, extract spec + SOURCES."""
    root = root.resolve()
    if materialize:
        root = materialize_tree(root)
    else:
        root.mkdir(parents=True, exist_ok=True)
    catalog = {entry.name: entry for entry in BASIC_PACKAGES}
    if names:
        wanted = list(dict.fromkeys(names))
    else:
        wanted = [entry.name for entry in BASIC_PACKAGES]
    results: list[tuple[str, str]] = []
    for name in wanted:
        entry = catalog.get(name)
        if entry and entry.local:
            results.append((name, "local demo package — not a distro SRPM"))
            continue
        try:
            folder = source_package(name) or name
            results.append((name, fetch_one_srpm(root, folder)))
        except Exception as exc:  # noqa: BLE001
            results.append((name, f"FAILED: {exc}"))
    return results


def fetch_one_srpm(root: Path, folder_name: str, *, force: bool = False) -> str:
    """Fetch one public src.rpm into root/<folder>/ spec+SOURCES."""
    url, rpm_name = resolve_srpm(folder_name)
    pkg = root / folder_name
    srpm_dir = pkg / "SRPMS"
    srpm_dir.mkdir(parents=True, exist_ok=True)
    srpm_path = srpm_dir / rpm_name
    if force or not srpm_path.exists() or srpm_path.stat().st_size == 0:
        _download(url, srpm_path)
    spec, sources = extract_srpm(srpm_path, pkg)
    if force:
        keep = {p.name for p in sources}
        source_dir = pkg / "SOURCES"
        if source_dir.is_dir():
            for old in source_dir.iterdir():
                if old.is_file() and old.name not in keep and old.name != ".gitkeep":
                    old.unlink()
        for extra_spec in pkg.glob("*.spec"):
            if extra_spec.resolve() != spec.resolve():
                extra_spec.unlink()
    meta = {
        "name": folder_name,
        "srpm": rpm_name,
        "srpm_url": url,
        "origin": "public CentOS Stream 9 / EPEL 9 / Fedora src.rpm",
        "spec": spec.name,
        "extracted_sources": [p.name for p in sources],
    }
    (pkg / "source.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return f"{rpm_name} -> {spec.name} + {len(sources)} SOURCES"


def resolve_srpm(folder_name: str) -> tuple[str, str]:
    rpm_name = SRPM_NAME.get(folder_name, folder_name)
    letter = rpm_name[0].lower()
    indexes = [
        CENTOS_BASEOS,
        CENTOS_APPSTREAM,
        f"{EPEL9}/{letter}",
        f"{FEDORA}/{letter}",
    ]
    for index in indexes:
        found = _latest_from_index(index, rpm_name)
        if found:
            return f"{index.rstrip('/')}/{found}", found
    raise FileNotFoundError(f"no public src.rpm for {rpm_name} on CentOS Stream/EPEL/Fedora")


def latest_srpm_name(html: str, rpm_name: str) -> str | None:
    pat = re.compile(rf"^{re.escape(rpm_name)}-[0-9].*\.src\.rpm$", re.I)
    matches = sorted({m for m in _HREF.findall(html) if pat.match(m)})
    return matches[-1] if matches else None


def _latest_from_index(index_url: str, rpm_name: str) -> str | None:
    try:
        html = _read_url(index_url)
    except Exception:  # noqa: BLE001
        return None
    return latest_srpm_name(html, rpm_name)


def _read_url(url: str) -> str:
    dest = Path.cwd() / ".yoctowizard-index-cache"
    dest.mkdir(exist_ok=True)
    cache = dest / (url.replace("https://", "").replace("/", "_") + ".html")
    if not cache.exists() or cache.stat().st_size == 0:
        _download(url, cache)
    return cache.read_text(encoding="utf-8", errors="ignore")


def extract_srpm(srpm: Path, pkg_dir: Path) -> tuple[Path, list[Path]]:
    """Extract an RPM payload into pkg_dir (spec) and pkg_dir/SOURCES."""
    payload = _rpm_payload(srpm.read_bytes())
    files = _cpio_extract(payload)
    sources = pkg_dir / "SOURCES"
    sources.mkdir(parents=True, exist_ok=True)
    spec_path: Path | None = None
    extracted: list[Path] = []
    for name, data in files.items():
        base = Path(name).name
        if not base or base in {".", ".."}:
            continue
        if base.endswith(".spec"):
            spec_path = pkg_dir / base
            spec_path.write_bytes(data)
        else:
            dest = sources / base
            dest.write_bytes(data)
            extracted.append(dest)
    if spec_path is None:
        raise ValueError(f"{srpm.name}: no .spec inside src.rpm")
    return spec_path, extracted


def _rpm_payload(blob: bytes) -> bytes:
    if len(blob) < 96 or blob[:4] != b"\xed\xab\xee\xdb":
        raise ValueError("not an RPM (missing lead magic)")
    offset = 96
    offset = _skip_rpm_header(blob, offset)  # signature
    offset = (offset + 7) & ~7
    offset = _skip_rpm_header(blob, offset)  # main header
    payload = blob[offset:]
    if payload.startswith(b"\x1f\x8b"):
        return gzip.decompress(payload)
    if payload[:6] == b"\xfd7zXZ\x00":
        return lzma.decompress(payload)
    if payload[:4] == b"\x28\xb5\x2f\xfd":
        try:
            import zstandard as zstd
        except ImportError as exc:
            raise ValueError("src.rpm uses zstd; install zstandard") from exc
        return zstd.ZstdDecompressor().decompress(payload)
    if payload[:3] == b"BZh":
        import bz2

        return bz2.decompress(payload)
    if payload.startswith((b"070701", b"070702", b"070707")):
        return payload
    raise ValueError(f"unknown RPM payload compression: {payload[:8]!r}")


def _skip_rpm_header(blob: bytes, offset: int) -> int:
    if blob[offset : offset + 3] != b"\x8e\xad\xe8":
        raise ValueError("RPM header magic not found")
    nindex = struct.unpack(">I", blob[offset + 8 : offset + 12])[0]
    hsize = struct.unpack(">I", blob[offset + 12 : offset + 16])[0]
    return offset + 16 + nindex * 16 + hsize


def _cpio_extract(payload: bytes) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    bio = io.BytesIO(payload)
    while True:
        hdr = bio.read(110)
        if len(hdr) < 110:
            break
        magic = hdr[:6]
        if magic not in {b"070701", b"070702"}:
            # some payloads are tar
            bio.seek(0)
            return _tar_extract(payload)
        namesize = int(hdr[94:102], 16)
        filesize = int(hdr[54:62], 16)
        name = bio.read(namesize).split(b"\x00", 1)[0].decode("utf-8", "replace")
        _pad4(bio)
        data = bio.read(filesize)
        _pad4(bio)
        if name == "TRAILER!!!":
            break
        files[name] = data
    return files


def _pad4(bio: io.BytesIO) -> None:
    pos = bio.tell()
    pad = (4 - (pos % 4)) % 4
    if pad:
        bio.read(pad)


def _tar_extract(payload: bytes) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:*") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            extracted = tar.extractfile(member)
            if extracted:
                files[member.name] = extracted.read()
    return files
