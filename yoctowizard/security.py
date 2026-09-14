"""Security scan for packages on git: patched CVEs vs public open CVEs.

Local scan reads CVE IDs from spec + SOURCES. Open CVEs come from the
public OSV API (Rocky/Alma el9). Approve-to-update fetches the latest
public CentOS Stream / EPEL / Fedora src.rpm onto git. Specs are only
replaced when that fetch is approved. No RHEL portal, no MCP CVS.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from yoctowizard.git_packages import GitPackage, discover_packages
from yoctowizard.rpm_map import source_package
from yoctowizard.srpm import fetch_one_srpm, resolve_srpm

_CVE = re.compile(r"CVE-\d{4}-\d{4,7}", re.I)
Lookup = Callable[[str, str], list[dict]]


def scan_security_fixes(
    root: Path,
    names: tuple[str, ...] | list[str] | None = None,
    *,
    check_open: bool = False,
    lookup: Lookup | None = None,
    latest_srpm: Callable[[str], str | None] | None = None,
    query_osv: bool = True,
) -> dict:
    packages = discover_packages(root) if root.exists() else []
    wanted = {source_package(n) or n for n in (names or ()) if n}
    selected = [pkg for pkg in packages if not wanted or _wanted(pkg, wanted)]
    rows: list[dict] = []
    for pkg in selected:
        rows.extend(_package_cves(pkg))
    patched_ids = {
        r["cve"]
        for r in rows
        if r["status"] in {"patched", "mentioned in spec", "patch file missing"}
    }
    open_rows: list[dict] = []
    update_rows: list[dict] = []
    osv_error = ""
    if check_open:
        if query_osv:
            fn = lookup or lookup_osv
            try:
                open_rows = _open_from_osv(selected, patched_ids, fn)
            except Exception as exc:  # noqa: BLE001 — surface in the report
                osv_error = str(exc)
        find_latest = latest_srpm or latest_public_srpm
        update_rows = _newer_srpm_rows(selected, find_latest)
    rows.extend(open_rows)
    rows.extend(update_rows)
    rows.sort(
        key=lambda r: (0 if r["status"] in {"open", "new CVE update"} else 1, r["package"], r["cve"])
    )
    updatable = sorted(
        {r["package"] for r in open_rows} | {r["package"] for r in update_rows}
    )
    return {
        "packages": sorted({r["package"] for r in rows}),
        "cve_count": len({r["cve"] for r in rows if str(r["cve"]).startswith("CVE-")}),
        "patched_count": len({r["cve"] for r in rows if r["status"] == "patched"}),
        "missing_patch_files": len([r for r in rows if r["status"] == "patch file missing"]),
        "open_count": len(open_rows),
        "update_count": len(update_rows),
        "updatable": updatable,
        "osv_error": osv_error,
        "rows": rows,
    }


def apply_security_updates(root: Path, names: tuple[str, ...] | list[str]) -> list[dict]:
    """Replace approved packages with the latest public src.rpm (spec + SOURCES)."""
    root = Path(root).resolve()
    results: list[dict] = []
    seen: set[str] = set()
    for raw in names:
        folder = source_package(str(raw)) or str(raw)
        if not folder or folder in seen:
            continue
        seen.add(folder)
        try:
            msg = fetch_one_srpm(root, folder, force=True)
            results.append({"name": folder, "result": msg})
        except Exception as exc:  # noqa: BLE001
            results.append({"name": folder, "result": f"FAILED: {exc}"})
    return results


def lookup_osv(name: str, version: str) -> list[dict]:
    """Public OSV IDs for a package version. Empty if the network fails."""
    version = (version or "").split("%")[0].strip()
    if not name or not version:
        return []
    found: list[dict] = []
    seen: set[str] = set()
    for ecosystem in ("Rocky Linux:9", "AlmaLinux:9"):
        payload = json.dumps(
            {"package": {"name": name, "ecosystem": ecosystem}, "version": version}
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.osv.dev/v1/query",
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "yoctowizard/0.2"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 — public OSV
                body = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            continue
        for vuln in body.get("vulns") or []:
            vid = str(vuln.get("id") or "")
            aliases = [str(a) for a in (vuln.get("aliases") or []) if str(a).upper().startswith("CVE-")]
            cves = aliases or ([vid] if vid.upper().startswith("CVE-") else [])
            summary = str(vuln.get("summary") or vuln.get("details") or "")[:200]
            for cve in cves:
                key = cve.upper()
                if key in seen:
                    continue
                seen.add(key)
                found.append({"cve": key, "osv_id": vid, "summary": summary})
    return found


def latest_public_srpm(folder_name: str) -> str | None:
    """Latest CentOS Stream / EPEL / Fedora src.rpm filename, or None."""
    try:
        _url, rpm_name = resolve_srpm(folder_name)
    except (FileNotFoundError, OSError, ValueError):
        return None
    return rpm_name


def _git_srpm_name(pkg: GitPackage) -> str:
    meta_path = pkg.path / "source.json"
    if meta_path.is_file():
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        name = str(data.get("srpm") or "")
        if name.endswith(".src.rpm"):
            return name
    srpm_dir = pkg.path / "SRPMS"
    if srpm_dir.is_dir():
        found = sorted(p.name for p in srpm_dir.glob("*.src.rpm"))
        if found:
            return found[-1]
    return ""


def _newer_srpm_rows(
    packages: list[GitPackage],
    latest_srpm: Callable[[str], str | None],
) -> list[dict]:
    """Public src.rpm newer than git — that is how Stream ships CVE fixes."""
    rows: list[dict] = []
    for pkg in packages:
        folder = pkg.path.name
        current = _git_srpm_name(pkg)
        latest = latest_srpm(folder)
        if not latest or latest == current:
            continue
        rows.append(
            {
                "package": folder,
                "version": pkg.spec.version,
                "cve": "(newer src.rpm)",
                "status": "new CVE update",
                "where": f"git has {current or 'no src.rpm'}; public {latest} (CVE fixes from Stream/EPEL/Fedora)",
            }
        )
    return rows


def _open_from_osv(
    packages: list[GitPackage],
    patched_ids: set[str],
    lookup: Lookup,
) -> list[dict]:
    rows: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for pkg in packages:
        version = pkg.spec.version
        release = (pkg.spec.release or "").split("%")[0].strip()
        queries = [(pkg.spec.name, version), (pkg.path.name, version)]
        if release and release != "1":
            queries.append((pkg.spec.name, f"{version}-{release}"))
        hits: list[dict] = []
        for name, ver in queries:
            hits.extend(lookup(name, ver))
        for hit in hits:
            key = (pkg.path.name, hit["cve"])
            if key in seen:
                continue
            seen.add(key)
            if hit["cve"] in patched_ids:
                continue
            rows.append(
                {
                    "package": pkg.path.name,
                    "version": version,
                    "cve": hit["cve"],
                    "status": "open",
                    "where": hit.get("summary") or "public OSV — not in this spec/SOURCES",
                }
            )
    return rows


def _wanted(pkg: GitPackage, wanted: set[str]) -> bool:
    keys = {pkg.path.name, pkg.spec.name, pkg.name, source_package(pkg.path.name) or ""}
    return bool(keys & wanted)


def _package_cves(pkg: GitPackage) -> list[dict]:
    spec_text = pkg.spec_path.read_text(encoding="utf-8", errors="ignore")
    source_names = [p.name for p in pkg.source_files if p.is_file()]
    source_lower = {n.lower(): n for n in source_names}
    cves = sorted({m.upper() for m in _CVE.findall(spec_text)})
    from_files = sorted({m.upper() for n in source_names for m in _CVE.findall(n)})
    all_cves = sorted(set(cves) | set(from_files))
    rows: list[dict] = []
    listed_patches = {Path(p).name.lower() for p in pkg.spec.patches}
    mentioned = {m.upper() for m in _CVE.findall(spec_text)}
    for cve in all_cves:
        needle = cve.lower()
        file_hit = next((source_lower[n] for n in source_lower if needle in n), "")
        in_spec_patch = any(needle in name for name in listed_patches)
        if file_hit:
            status = "patched"
            where = f"SOURCES/{file_hit}"
        elif in_spec_patch:
            status = "patch file missing"
            where = "spec Patch: line, file not in SOURCES"
        elif cve in mentioned:
            status = "mentioned in spec"
            where = "spec changelog / comment"
        else:
            status = "patched"
            where = "SOURCES filename"
        rows.append(
            {
                "package": pkg.path.name,
                "version": pkg.spec.version,
                "cve": cve,
                "status": status,
                "where": where,
            }
        )
    return rows
