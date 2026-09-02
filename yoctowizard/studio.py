"""Requirement workflow used by the Python studio UI and tests.

Check git spec+SOURCES, close Requires/BuildRequires, fetch missing public
CentOS Stream / EPEL / Fedora src.rpm trees, generate a Yocto project.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from yoctowizard.catalog import BASIC_PACKAGES, by_name
from yoctowizard.closure import outline_dependencies
from yoctowizard.generator import ARCH_TO_MACHINE, KIRKSTONE_POKY, MACHINE_TO_ARCH, generate_project
from yoctowizard.git_packages import discover_packages
from yoctowizard.own import own_packages
from yoctowizard.recipe import VALIDATED_RUNTIME_ADAPTERS
from yoctowizard.rpm_map import source_package
from yoctowizard.security import apply_security_updates, scan_security_fixes

_NAME_SPLIT = re.compile(r"[,;\s]+")

ARCH_CHOICES = ("x86_64", "ppc64le", "s390x")


USAGE_ORDER = (
    "boot",
    "shell-core",
    "lib",
    "admin",
    "network",
    "package-management",
    "build",
    "factory",
    "other",
)

USAGE_LABELS = {
    "boot": "Boot — kernel",
    "shell-core": "Shell and core utilities — on the image",
    "lib": "Libraries — on the image",
    "admin": "Admin / system — on the image",
    "network": "Networking — on the image",
    "package-management": "Package manager (rpm / dnf) — on the image",
    "build": "Build-time only — compile, not on the image",
    "factory": "Factory — OE still builds libc / init / gcc",
    "other": "Other packages on git",
}


def parse_requirement_names(text: str) -> tuple[str, ...]:
    names = []
    for part in _NAME_SPLIT.split(text.strip()):
        name = part.strip().lower()
        if name:
            names.append(name)
    return tuple(dict.fromkeys(names))


def package_rows(root: Path) -> list[dict]:
    return [r for r in package_inventory(root) if r["on_git"]]


def package_inventory(root: Path) -> list[dict]:
    """Catalog + git tree, grouped later by usage. Shows on-git vs missing."""
    catalog = by_name()
    on_disk: dict[str, dict] = {}
    if root.exists():
        for pkg in discover_packages(root):
            key = pkg.path.name
            entry = pkg.catalog or catalog.get(key) or catalog.get(pkg.spec.name)
            on_disk[key] = {
                "name": key,
                "spec": pkg.spec.name,
                "version": pkg.spec.version,
                "release": pkg.spec.release,
                "on_git": True,
                "has_sources": pkg.has_sources,
                "tarballs": [p.name for p in pkg.source_files if p.is_file()],
                "summary": pkg.spec.summary or (entry.summary if entry else ""),
                "arch": pkg.spec.build_arch or "x86_64",
                "usage": (entry.role if entry else "other"),
                "need": (entry.need if entry else "runtime"),
            }
    rows: list[dict] = []
    seen: set[str] = set()
    for entry in BASIC_PACKAGES:
        seen.add(entry.name)
        disk = on_disk.get(entry.name)
        if disk:
            rows.append(disk)
            continue
        rows.append(
            {
                "name": entry.name,
                "spec": entry.name,
                "version": entry.version,
                "release": "1",
                "on_git": False,
                "has_sources": False,
                "tarballs": [],
                "summary": entry.summary,
                "arch": "x86_64",
                "usage": entry.role,
                "need": entry.need,
            }
        )
    for key, disk in sorted(on_disk.items()):
        if key not in seen:
            rows.append(disk)
    for row in rows:
        if not row["on_git"]:
            row["git_label"] = "not on git"
        elif not row["has_sources"]:
            row["git_label"] = "on git, no SOURCES"
        else:
            row["git_label"] = "on git"
        row["usage_label"] = USAGE_LABELS.get(row["usage"], USAGE_LABELS["other"])
    return rows


def check_packages_on_git(root: Path, names: tuple[str, ...] | list[str]) -> dict:
    """For each named package: on git, on git without SOURCES, or not on git."""
    root = root.resolve()
    seeds = parse_requirement_names(" ".join(names))
    if not seeds:
        raise ValueError("Enter at least one package name.")
    inv = {r["name"]: r for r in package_inventory(root)}
    packages = discover_packages(root) if root.exists() else []
    present = {p.name for p in packages} | {p.spec.name for p in packages} | {p.path.name for p in packages}
    rows: list[dict] = []
    on_git: list[str] = []
    not_on_git: list[str] = []
    for raw in seeds:
        folder = source_package(raw) or raw
        hit = inv.get(raw) or inv.get(folder)
        on_disk = raw in present or folder in present
        if on_disk:
            on_git.append(raw)
            has_src = bool(hit and hit.get("has_sources"))
            rows.append(
                {
                    "name": raw,
                    "folder": folder,
                    "status": "on git" if has_src else "on git, no SOURCES",
                    "sources": "yes" if has_src else "no",
                    "version": (hit or {}).get("version") or "",
                    "on_git": True,
                }
            )
        else:
            not_on_git.append(raw)
            rows.append(
                {
                    "name": raw,
                    "folder": folder,
                    "status": "not on git",
                    "sources": "no",
                    "version": (hit or {}).get("version") or "",
                    "on_git": False,
                }
            )
    return {
        "on_git": on_git,
        "not_on_git": not_on_git,
        "rows": rows,
        "inventory": list(inv.values()),
    }


def plan_requirement(root: Path, names: tuple[str, ...] | list[str]) -> dict:
    root = root.resolve()
    seeds = parse_requirement_names(" ".join(names))
    if not seeds:
        raise ValueError("Enter at least one package name.")
    packages = discover_packages(root) if root.exists() else []
    present = {p.name for p in packages} | {p.spec.name for p in packages} | {p.path.name for p in packages}
    on_git: list[str] = []
    not_on_git: list[str] = []
    for name in seeds:
        key = source_package(name) or name
        if name in present or key in present:
            on_git.append(name)
        else:
            not_on_git.append(name)
    outline = outline_dependencies(packages, seeds)
    closure = outline["closure"]
    return {
        "seeds": list(closure.seeds),
        "on_git": on_git,
        "not_on_git": not_on_git,
        "runtime": list(closure.runtime),
        "build": list(closure.build),
        "missing": list(closure.missing),
        "skipped": list(closure.skipped),
        "present": list(closure.present),
        "notes": list(closure.notes),
        "tree": {
            "runtime": outline["runtime"],
            "build": outline["build"],
            "skipped": outline["skipped"],
        },
    }


def fulfill_requirement(root: Path, names: tuple[str, ...] | list[str], *, fetch: bool = True) -> dict:
    seeds = parse_requirement_names(" ".join(names))
    if not seeds:
        raise ValueError("Enter at least one package name.")
    result = own_packages(root, seeds, fetch=fetch)
    plan = plan_requirement(root, seeds)
    plan["fetched"] = [{"name": n, "result": m} for n, m in result.fetched]
    plan["closure_path"] = str(result.closure_path)
    return plan


_NEW_CVE_STATUSES = frozenset({"open", "new CVE update"})


def _git_folder_name(name: str) -> str | None:
    """Recipe or image name → git source folder (git-acl → acl)."""
    raw = (name or "").strip()
    if not raw or raw.startswith(("$", "%", "{")):
        return None
    if raw.startswith("packagegroup-") or raw.startswith("virtual/"):
        return None
    if raw.lower().startswith("git-"):
        raw = raw[4:]
    mapped = source_package(raw)
    return mapped or raw.lower() or None


def project_build_packages(report: dict) -> list[str]:
    """Git packages this generated project ships or compiles from git."""
    names: list[str] = []
    for rec in report.get("git_recipes") or []:
        if rec.get("missing_sources"):
            continue
        folder = _git_folder_name(str(rec.get("source_name") or rec.get("recipe") or ""))
        if folder:
            names.append(folder)
    for pkg in report.get("image_packages") or []:
        folder = _git_folder_name(str(pkg))
        if folder:
            names.append(folder)
    prov = report.get("runtime_provenance") or {}
    for key in ("owned_runtime_sources", "requested_owned_packages"):
        for pkg in prov.get(key) or []:
            folder = _git_folder_name(str(pkg))
            if folder:
                names.append(folder)
    if report.get("kernel_from_git"):
        names.append("linux")
    return list(dict.fromkeys(names))


def security_report(
    root: Path,
    names: tuple[str, ...] | list[str] | None = None,
    *,
    check_open: bool = False,
    query_osv: bool = True,
) -> dict:
    """Local CVE patches, public OSV, and newer Stream/EPEL/Fedora src.rpm."""
    root = root.resolve()
    wanted = parse_requirement_names(" ".join(names)) if names else ()
    return scan_security_fixes(
        root, wanted or None, check_open=check_open, query_osv=query_osv
    )


def security_report_for_projects(
    git_root: Path,
    output_root: Path,
    *,
    check_open: bool = True,
    query_osv: bool | None = None,
    lookup=None,
    latest_srpm=None,
) -> dict:
    """Open / new CVEs for packages each generated project builds."""
    git_root = git_root.resolve()
    projects = list_projects(output_root)
    unique: list[str] = []
    for project in projects:
        for name in project.get("packages") or []:
            if name not in unique:
                unique.append(name)
    if query_osv is None:
        query_osv = bool(unique) and len(unique) <= 80
    scan: dict = {
        "rows": [],
        "updatable": [],
        "open_count": 0,
        "update_count": 0,
        "cve_count": 0,
        "patched_count": 0,
        "osv_error": "",
    }
    if unique and git_root.exists():
        scan = scan_security_fixes(
            git_root,
            unique,
            check_open=check_open,
            query_osv=query_osv,
            lookup=lookup,
            latest_srpm=latest_srpm,
        )
    interesting = [
        row for row in (scan.get("rows") or []) if row.get("status") in _NEW_CVE_STATUSES
    ]
    by_pkg: dict[str, list[dict]] = defaultdict(list)
    for row in interesting:
        by_pkg[row["package"]].append(row)
    views: list[dict] = []
    for project in projects:
        rows: list[dict] = []
        seen: set[tuple[str, str, str]] = set()
        for name in project.get("packages") or []:
            for row in by_pkg.get(name, []):
                key = (row["package"], row["cve"], row["status"])
                if key in seen:
                    continue
                seen.add(key)
                rows.append(row)
        views.append(
            {
                "name": project["name"],
                "arch": project["arch"],
                "path": project["path"],
                "packages": list(project.get("packages") or []),
                "open_count": sum(1 for row in rows if row["status"] == "open"),
                "update_count": sum(1 for row in rows if row["status"] == "new CVE update"),
                "rows": rows,
            }
        )
    return {
        "scope": "projects",
        "packages": unique,
        "cve_count": scan.get("cve_count", 0),
        "patched_count": scan.get("patched_count", 0),
        "open_count": int(scan.get("open_count") or 0),
        "update_count": int(scan.get("update_count") or 0),
        "updatable": sorted({row["package"] for row in interesting}),
        "osv_error": scan.get("osv_error") or "",
        "rows": interesting,
        "projects": views,
    }


def apply_approved_updates(root: Path, names: tuple[str, ...] | list[str]) -> list[dict]:
    """User-approved replace of git spec+SOURCES from the latest public src.rpm."""
    return apply_security_updates(root.resolve(), names)


def create_project(
    git_root: Path,
    output: Path,
    *,
    arch: str = "x86_64",
    image_name: str = "rocket-linux",
    poky_path: str = KIRKSTONE_POKY,
    owned: tuple[str, ...] | None = None,
) -> dict:
    git_root = git_root.resolve()
    output = output.resolve()
    key = arch.replace("-", "_").lower()
    machine = ARCH_TO_MACHINE.get(key, "genericx86-64")
    pkgs = discover_packages(git_root)
    if not pkgs:
        raise ValueError(f"No spec+SOURCES packages in {git_root}")
    selected_owned = tuple(
        name for name in (owned or ()) if name in VALIDATED_RUNTIME_ADAPTERS
    )
    dest = generate_project(
        output,
        image_name=image_name,
        machine=machine,
        poky_path=poky_path,
        git_packages=pkgs,
        map_result=None,
        source_label=str(git_root),
        source_git=str(git_root),
        owned_packages=selected_owned,
    )
    report = dest / "mapping-report.json"
    payload = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else {}
    return {
        "path": str(dest),
        "arch": MACHINE_TO_ARCH.get(machine, arch),
        "machine": machine,
        "image_name": image_name,
        "kernel": payload.get("kernel"),
        "distro_version": payload.get("yocto_release"),
        "git_recipes": len(payload.get("git_recipes") or []),
    }


_SKIP_PROJECT_DIRS = frozenset(
    {"tmp", "build", "sstate-cache", "downloads", "cache", ".git", "__pycache__"}
)


def list_projects(output_root: Path) -> list[dict]:
    """Existing generated trees. Do not walk BitBake tmp/ (that freezes the UI)."""
    output_root = output_root.resolve()
    found: list[dict] = []
    if not output_root.is_dir():
        return found
    reports: list[Path] = []
    top = output_root / "mapping-report.json"
    if top.is_file():
        reports.append(top)
    try:
        children = list(output_root.iterdir())
    except OSError:
        return found
    for child in children:
        if not child.is_dir() or child.name in _SKIP_PROJECT_DIRS:
            continue
        report = child / "mapping-report.json"
        if report.is_file():
            reports.append(report)
    for report in sorted(reports):
        try:
            data = json.loads(report.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        project = report.parent
        machine = data.get("machine") or ""
        found.append(
            {
                "name": data.get("image_basename") or data.get("image_name") or project.name,
                "path": str(project),
                "arch": data.get("arch") or MACHINE_TO_ARCH.get(machine, machine),
                "machine": machine,
                "version": data.get("distro_name", "Rocket Linux")
                + " "
                + str(data.get("yocto_release") or ""),
                "kernel": data.get("kernel") or "",
                "source_git": data.get("source_git") or "",
                "packages": project_build_packages(data),
            }
        )
    return found


def group_projects(projects: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in projects:
        grouped[row["name"]].append(row)
    return dict(grouped)
