from pathlib import Path

from yoctowizard.git_packages import discover_packages, materialize_tree
from yoctowizard.recipe import recipe_from_package
from yoctowizard.spec_parser import parse_spec, yocto_license


def test_parse_hello_spec(tmp_path: Path):
    root = materialize_tree(tmp_path / "mcp-sources")
    spec = parse_spec(root / "hello-mcp" / "hello-mcp.spec")
    assert spec.name == "hello-mcp"
    assert spec.version == "1.0"
    assert "hello-mcp.c" in spec.sources
    assert spec.license == "MIT"


def test_yocto_license_mapping():
    assert yocto_license("GPLv2") == "GPL-2.0-only"
    assert yocto_license("MIT") == "MIT"


def test_discover_and_hello_recipe(tmp_path: Path):
    root = materialize_tree(tmp_path / "mcp-sources")
    pkgs = {p.name: p for p in discover_packages(root)}
    assert "hello-mcp" in pkgs
    assert "busybox" in pkgs
    hello = pkgs["hello-mcp"]
    assert (hello.source_dir / "hello-mcp.c").is_file()
    rec = recipe_from_package(hello)
    assert rec.name == "hello-mcp"
    assert rec.in_image is True
    assert "file://hello-mcp.c" in rec.content
    assert "file://hello-mcp.c \\ \\" not in rec.content
    assert "oe_runmake" in rec.content
    assert rec.missing_sources == []


def test_skip_recipe_when_tarball_missing(tmp_path: Path):
    root = materialize_tree(tmp_path / "mcp-sources")
    busybox = next(p for p in discover_packages(root) if p.name == "busybox")
    rec = recipe_from_package(busybox)
    assert rec.skip is True
    assert rec.missing_sources


def test_existing_spec_is_never_overwritten(tmp_path: Path):
    root = tmp_path / "mcp-sources"
    pkg = root / "busybox"
    pkg.mkdir(parents=True)
    (pkg / "SOURCES").mkdir()
    original = "# my original spec — do not touch\nName: busybox\nVersion: 1.36.1\n"
    spec_path = pkg / "busybox.spec"
    spec_path.write_text(original, encoding="utf-8")
    materialize_tree(root)
    assert spec_path.read_text(encoding="utf-8") == original


def test_recipe_says_spec_unchanged(tmp_path: Path):
    root = materialize_tree(tmp_path / "mcp-sources")
    hello = next(p for p in discover_packages(root) if p.name == "hello-mcp")
    rec = recipe_from_package(hello)
    assert "never modified" in rec.content
    assert "hello-mcp.spec" in rec.content
    assert "oe_runmake" in rec.content


def test_banner_noarch(tmp_path: Path):
    root = materialize_tree(tmp_path / "mcp-sources")
    banner = next(p for p in discover_packages(root) if p.name == "mcp-banner")
    rec = recipe_from_package(banner)
    assert "inherit allarch" in rec.content
    assert rec.in_image is True
