from pathlib import Path
import json
import shutil

from yoctowizard.security import scan_security_fixes
from yoctowizard.studio import security_report, security_report_for_projects

_EXAMPLES = Path(__file__).resolve().parents[1] / "examples/mcp-sources"


def test_coreutils_lists_cve_patch():
    report = scan_security_fixes(_EXAMPLES, ("coreutils",))
    cves = {r["cve"] for r in report["rows"]}
    assert "CVE-2025-5278" in cves
    row = next(r for r in report["rows"] if r["cve"] == "CVE-2025-5278")
    assert row["package"] == "coreutils"
    assert row["status"] in {"patched", "mentioned in spec"}


def test_security_report_filters_to_named_package(tmp_path: Path):
    shutil.copytree(_EXAMPLES / "attr", tmp_path / "attr")
    shutil.copytree(_EXAMPLES / "acl", tmp_path / "acl")
    report = security_report(tmp_path, ("attr",))
    assert all(r["package"] == "attr" for r in report["rows"])
    assert any(r["cve"].startswith("CVE-") for r in report["rows"])


def test_open_cve_not_already_on_git(tmp_path: Path):
    shutil.copytree(_EXAMPLES / "coreutils", tmp_path / "coreutils")

    def fake_lookup(name: str, version: str) -> list[dict]:
        return [
            {"cve": "CVE-2025-5278", "osv_id": "RLSA-1", "summary": "already patched"},
            {"cve": "CVE-2099-0001", "osv_id": "RLSA-2", "summary": "not on this git tree"},
        ]

    report = scan_security_fixes(
        tmp_path,
        ("coreutils",),
        check_open=True,
        lookup=fake_lookup,
        latest_srpm=lambda _n: None,
    )
    statuses = {r["cve"]: r["status"] for r in report["rows"]}
    assert statuses.get("CVE-2025-5278") == "patched"
    assert statuses.get("CVE-2099-0001") == "open"
    assert "coreutils" in report["updatable"]
    assert report["open_count"] == 1


def test_newer_public_srpm_marks_package_updatable(tmp_path: Path):
    shutil.copytree(_EXAMPLES / "attr", tmp_path / "attr")
    (tmp_path / "attr" / "source.json").write_text(
        '{"name": "attr", "srpm": "attr-2.5.1-1.el9.src.rpm"}\n', encoding="utf-8"
    )

    def fake_latest(folder: str) -> str | None:
        return "attr-2.5.2-3.el9.src.rpm" if folder == "attr" else None

    report = scan_security_fixes(
        tmp_path,
        ("attr",),
        check_open=True,
        query_osv=False,
        latest_srpm=fake_latest,
    )
    assert report["update_count"] == 1
    assert "attr" in report["updatable"]
    row = next(r for r in report["rows"] if r["status"] == "new CVE update")
    assert "attr-2.5.2-3.el9.src.rpm" in row["where"]


def test_project_scan_shows_open_cves_for_packages_in_build(tmp_path: Path):
    shutil.copytree(_EXAMPLES / "attr", tmp_path / "src" / "attr")
    (tmp_path / "src" / "attr" / "source.json").write_text(
        '{"name": "attr", "srpm": "attr-2.5.1-1.el9.src.rpm"}\n', encoding="utf-8"
    )
    project = tmp_path / "out" / "rocket_x86"
    project.mkdir(parents=True)
    (project / "mapping-report.json").write_text(
        json.dumps(
            {
                "image_basename": "rocket_linux",
                "image_name": "rocket-linux",
                "machine": "genericx86-64",
                "arch": "x86_64",
                "distro_name": "Rocket Linux",
                "yocto_release": "kirkstone",
                "image_packages": ["git-attr", "bash"],
                "git_recipes": [
                    {"recipe": "git-attr", "in_image": True, "missing_sources": False},
                    {"recipe": "git-gettext", "in_image": False, "missing_sources": False},
                ],
            }
        ),
        encoding="utf-8",
    )

    def fake_latest(folder: str) -> str | None:
        return "attr-2.5.2-3.el9.src.rpm" if folder == "attr" else None

    def fake_lookup(name: str, version: str) -> list[dict]:
        return [{"cve": "CVE-2099-0001", "osv_id": "RLSA-9", "summary": "open in this build"}]

    report = security_report_for_projects(
        tmp_path / "src",
        tmp_path / "out",
        check_open=True,
        query_osv=True,
        lookup=fake_lookup,
        latest_srpm=fake_latest,
    )
    assert report["scope"] == "projects"
    assert report["update_count"] == 1
    assert "attr" in report["updatable"]
    assert len(report["projects"]) == 1
    proj = report["projects"][0]
    assert proj["name"] == "rocket_linux"
    assert "attr" in proj["packages"]
    statuses = {row["status"] for row in proj["rows"]}
    assert "new CVE update" in statuses
    assert "open" in statuses
    assert any(row["cve"] == "CVE-2099-0001" for row in proj["rows"])
