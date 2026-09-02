from pathlib import Path
import json
import shutil

from yoctowizard.generator import generate_project
from yoctowizard.git_packages import discover_packages
from yoctowizard.studio import (
    check_packages_on_git,
    create_project,
    group_projects,
    list_projects,
    package_inventory,
    package_rows,
    parse_requirement_names,
    plan_requirement,
    project_build_packages,
)

_EXAMPLES = Path(__file__).resolve().parents[1] / "examples/mcp-sources"


def test_parse_requirement_names():
    assert parse_requirement_names("acl, attr\nwget") == ("acl", "attr", "wget")


def test_check_packages_on_git_reports_each_name(tmp_path: Path):
    shutil.copytree(_EXAMPLES / "acl", tmp_path / "acl")
    report = check_packages_on_git(tmp_path, ("acl", "nosuchpkg"))
    assert "acl" in report["on_git"]
    assert "nosuchpkg" in report["not_on_git"]
    statuses = {r["name"]: r["status"] for r in report["rows"]}
    assert statuses["acl"].startswith("on git")
    assert statuses["nosuchpkg"] == "not on git"


def test_plan_acl_lists_attr(tmp_path: Path):
    shutil.copytree(_EXAMPLES / "acl", tmp_path / "acl")
    shutil.copytree(_EXAMPLES / "attr", tmp_path / "attr")
    plan = plan_requirement(tmp_path, ("acl",))
    assert "acl" in plan["on_git"]
    assert "attr" in plan["runtime"]
    assert "gcc" in plan["skipped"] or "make" in plan["skipped"]
    tree = plan["tree"]
    runtime_names = [n["name"] for n in tree["runtime"]]
    assert "acl" in runtime_names
    acl_node = next(n for n in tree["runtime"] if n["name"] == "acl")
    assert "seed" in acl_node["relation"]
    child_names = [c["name"] for c in acl_node["children"]]
    assert "attr" in child_names
    assert all(c["need"] == "runtime" for c in acl_node["children"])
    acl_build = next(n for n in tree["build"] if n["name"] == "acl")
    build_child_names = [c["name"] for c in acl_build["children"]]
    assert "gettext" in build_child_names
    assert any(c["name"] == "gcc" and c["need"] == "skipped" for c in acl_build["children"])
    assert any(c["need"] == "build" for c in acl_build["children"])
    skipped_names = [n["name"] for n in tree["skipped"]]
    assert "gcc" not in runtime_names
    assert "gcc" in skipped_names or "make" in skipped_names
    assert "gettext" not in runtime_names
    rows = package_rows(tmp_path)
    assert {r["name"] for r in rows} >= {"acl", "attr"}


def test_project_build_packages_uses_image_and_git_recipes():
    pkgs = project_build_packages(
        {
            "image_packages": ["git-acl", "bash", "${VIRTUAL-RUNTIME_init_manager}"],
            "git_recipes": [
                {"recipe": "git-acl", "in_image": True, "missing_sources": False},
                {"recipe": "git-gettext", "in_image": False, "missing_sources": False},
                {"recipe": "git-foo", "in_image": True, "missing_sources": True},
            ],
            "kernel_from_git": True,
            "runtime_provenance": {"owned_runtime_sources": ["attr"]},
        }
    )
    assert pkgs == ["acl", "gettext", "bash", "attr", "linux"]
    assert "foo" not in pkgs


def test_package_inventory_groups_usage_and_git_status(tmp_path: Path):
    shutil.copytree(_EXAMPLES / "acl", tmp_path / "acl")
    inv = package_inventory(tmp_path)
    acl = next(r for r in inv if r["name"] == "acl")
    assert acl["on_git"] is True
    assert acl["usage"] == "lib"
    assert acl["git_label"] == "on git" or acl["git_label"].startswith("on git")
    bash = next(r for r in inv if r["name"] == "bash")
    assert bash["on_git"] is False
    assert bash["usage"] == "shell-core"
    assert bash["git_label"] == "not on git"
    linux = next(r for r in inv if r["name"] == "linux")
    assert linux["usage"] == "boot"
    gettext = next(r for r in inv if r["name"] == "gettext")
    assert gettext["usage"] == "build"


def test_plan_acl_separates_runtime_and_build_on_full_git():
    plan = plan_requirement(_EXAMPLES, ("acl",))
    assert "acl" in plan["runtime"]
    assert "attr" in plan["runtime"]
    assert "gettext" not in plan["runtime"]
    assert "gettext" in plan["build"]
    assert "gawk" in plan["build"]
    assert "bash" not in plan["runtime"]
    assert "git" not in plan["runtime"]
    assert all("/" not in name and not name.startswith("$") for name in plan["runtime"])
    assert len(plan["runtime"]) < 15
    assert len(plan["build"]) < 15
    acl_build = next(n for n in plan["tree"]["build"] if n["name"] == "acl")
    needs = {c["name"]: c["need"] for c in acl_build["children"]}
    assert needs.get("gettext") == "build"
    assert needs.get("gcc") == "skipped"
    runtime_roots = [n["name"] for n in plan["tree"]["runtime"]]
    assert runtime_roots == ["acl"] or runtime_roots[0] == "acl"


def test_plan_grub_stays_small_and_maps_to_grub2():
    plan = plan_requirement(_EXAMPLES, ("grub",))
    assert "grub2" in plan["runtime"]
    assert "grub" not in plan["runtime"]
    assert len(plan["runtime"]) < 30
    assert len(plan["build"]) < 40
    roots = [n["name"] for n in plan["tree"]["runtime"]]
    assert "grub2" in roots
    grub = next(n for n in plan["tree"]["runtime"] if n["name"] == "grub2")
    child_names = [c["name"] for c in grub["children"]]
    assert "gettext" in child_names
    assert "which" in child_names
    grub_build = next(n for n in plan["tree"]["build"] if n["name"] == "grub2")
    assert any(c["need"] == "build" for c in grub_build["children"])


def test_list_projects_groups_arch(tmp_path: Path):
    shutil.copytree(_EXAMPLES / "acl", tmp_path / "src" / "acl")
    shutil.copytree(_EXAMPLES / "attr", tmp_path / "src" / "attr")
    pkgs = discover_packages(tmp_path / "src")
    a = tmp_path / "out" / "rocket_x86"
    b = tmp_path / "out" / "rocket_ppc"
    generate_project(
        a,
        image_name="rocket-linux",
        machine="genericx86-64",
        poky_path="/home/renuka/poky",
        git_packages=pkgs,
        map_result=None,
        source_label="src",
        source_git=str(tmp_path / "src"),
    )
    generate_project(
        b,
        image_name="rocket-linux",
        machine="qemuppc64",
        poky_path="/home/renuka/poky",
        git_packages=pkgs,
        map_result=None,
        source_label="src",
        source_git=str(tmp_path / "src"),
    )
    report_a = json.loads((a / "mapping-report.json").read_text(encoding="utf-8"))
    assert report_a.get("arch") == "x86_64"
    projects = list_projects(tmp_path / "out")
    grouped = group_projects(projects)
    assert "rocket_linux" in grouped
    arches = {p["arch"] for p in grouped["rocket_linux"]}
    assert "x86_64" in arches
    assert "ppc64le" in arches
    for item in projects:
        assert "acl" in item["packages"]
        assert "attr" in item["packages"]


def test_create_project_writes_recipes(tmp_path: Path):
    shutil.copytree(_EXAMPLES / "acl", tmp_path / "src" / "acl")
    shutil.copytree(_EXAMPLES / "attr", tmp_path / "src" / "attr")
    info = create_project(
        tmp_path / "src",
        tmp_path / "proj",
        arch="x86_64",
    )
    assert Path(info["path"]).is_dir()
    assert info["arch"] == "x86_64"
    assert list((Path(info["path"]) / "meta-rocket-github/recipes-fromgit/git-acl").glob("git-acl_*.bb"))
