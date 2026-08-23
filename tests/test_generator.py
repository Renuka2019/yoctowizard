from pathlib import Path

from yoctowizard.generator import generate_project
from yoctowizard.git_packages import discover_packages, materialize_tree


def test_generate_from_git(tmp_path: Path):
    sources = materialize_tree(tmp_path / "mcp-sources")
    pkgs = discover_packages(sources)
    dest = generate_project(
        tmp_path / "out",
        image_name="custom-image",
        machine="qemux86-64",
        poky_path="/home/renuka/poky",
        git_packages=pkgs,
        map_result=None,
        source_label=str(sources),
        source_git=str(sources),
    )
    distro = dest / "meta-yoctowizard/conf/distro/rocket.conf"
    assert distro.is_file()
    distro_text = distro.read_text(encoding="utf-8")
    assert 'DISTRO_NAME = "Rocket"' in distro_text
    assert 'PREFERRED_PROVIDER_virtual/kernel = "linux-vanilla-5.14"' in distro_text
    kas = (dest / "kas.yml").read_text(encoding="utf-8")
    assert "distro: rocket" in kas
    assert 'DISTRO = "rocket"' in kas
    hello = dest / "meta-yoctowizard/recipes-fromgit/hello-mcp/hello-mcp_1.0.bb"
    assert hello.is_file()
    text = hello.read_text(encoding="utf-8")
    assert "file://hello-mcp.c" in text
    assert "file://hello-mcp.c \\ \\" not in text
    assert "file://hello-mcp.c \\" in text
    assert (dest / "meta-yoctowizard/recipes-fromgit/hello-mcp/files/hello-mcp.c").is_file()
    image = (dest / "meta-yoctowizard/recipes-core/images/custom-image.bb").read_text(encoding="utf-8")
    assert "hello-mcp" in image
    assert "mcp-banner" in image
    assert "packagegroup-core-boot" in image
    assert "tzdata" in image
    assert "openssh" in image
    assert "SSTATE_DIR" in kas
    assert "DL_DIR" in kas
    assert 'PKGR:append:class-target = ".rocket"' in distro_text
    assert 'TUNE_PKGARCH = "x86_64"' in distro_text
    assert "tar.gz" in image
    assert "x86_64_rocket" in image
    script = (dest / "build-kirkstone.sh").read_text(encoding="utf-8")
    assert script.startswith("#!/bin/bash")
    assert "--package" in script
    assert "PACKAGE_CLASSES = \"package_rpm\"" in script
    report = (dest / "mapping-report.json").read_text(encoding="utf-8")
    assert "hello-mcp" in report
    # linux is not a competing recipe; kernel class handles it
    assert not list((dest / "meta-yoctowizard/recipes-fromgit").glob("linux*"))
    assert not list((dest / "meta-yoctowizard/recipes-fromgit").glob("git-linux*"))
    assert not (dest / "meta-yoctowizard/recipes-fromgit/git-busybox").exists()
