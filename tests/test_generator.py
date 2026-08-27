from pathlib import Path
import subprocess
import sys

import pytest

from yoctowizard.generator import generate_project
from yoctowizard.git_packages import discover_packages, materialize_tree


def test_generate_from_git(tmp_path: Path):
    sources = materialize_tree(tmp_path / "mcp-sources")
    pkgs = discover_packages(sources)
    dest = generate_project(
        tmp_path / "out",
        image_name="rocket-linux",
        machine="genericx86-64",
        poky_path="/home/renuka/poky",
        git_packages=pkgs,
        map_result=None,
        source_label=str(sources),
        source_git=str(sources),
    )
    distro = dest / "meta-yoctowizard/conf/distro/rocket.conf"
    assert distro.is_file()
    distro_text = distro.read_text(encoding="utf-8")
    assert 'DISTRO_NAME = "Rocket Linux"' in distro_text
    assert 'DISTRO = "rocket"' in distro_text
    assert "require conf/distro/poky.conf" not in distro_text
    assert "require conf/distro/include/default-providers.inc" in distro_text
    assert 'SDK_VENDOR = "-rocketsdk"' in distro_text
    assert 'SDKPATHINSTALL = "/opt/rocket/${SDK_VERSION}"' in distro_text
    assert 'PREFERRED_PROVIDER_virtual/kernel = "linux-rocket"' in distro_text
    assert 'VIRTUAL-RUNTIME_init_manager = "systemd"' in distro_text
    assert 'VIRTUAL-RUNTIME_base-utils = "packagegroup-core-base-utils"' in distro_text
    assert 'BBMASK += "meta/recipes-kernel/linux/linux-yocto"' not in distro_text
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
    image = (dest / "meta-yoctowizard/recipes-core/images/rocket-linux.bb").read_text(encoding="utf-8")
    assert "packagegroup-rocket-linux" in image
    assert "packagegroup-core-boot" not in image
    assert 'IMAGE_NAME = "rocket_linux"' in image
    assert "splash" in image
    assert "tar.gz" in image
    pg = (dest / "meta-yoctowizard/recipes-core/packagegroups/packagegroup-rocket-linux.bb").read_text(
        encoding="utf-8"
    )
    assert "wget" in pg
    assert "systemd" in pg
    assert "coreutils" in pg
    assert "hello-mcp" in pg
    assert "mcp-banner" in pg
    assert "openssh" in pg
    assert "tzdata" in pg
    assert "SSTATE_DIR" in kas
    assert "DL_DIR" in kas
    assert 'PKGR:class-target = "rocket.${PR}"' in distro_text
    assert "PKGR:append" not in distro_text
    assert "quiet splash" in distro_text
    assert 'TUNE_PKGARCH = "x86_64"' in distro_text
    kernel_bb = (dest / "meta-yoctowizard/recipes-kernel/linux/linux-rocket_5.14.bb").read_text(encoding="utf-8")
    assert "linux-5.14.tar.xz" in kernel_bb
    assert "elfutils-native" in kernel_bb
    assert "linux-${PV}.tar.xz" not in kernel_bb
    assert "-vanilla" not in kernel_bb
    assert not (dest / "meta-yoctowizard/recipes-kernel/linux/linux-vanilla-5.14.bb").exists()
    assert not (dest / "meta-yoctowizard/recipes-kernel/linux/linux_5.14.bb").exists()
    script = (dest / "build-kirkstone.sh").read_text(encoding="utf-8")
    assert script.startswith("#!/bin/bash")
    assert "--package" in script
    assert "--kernel" in script
    assert "--packages" in script
    assert "--all" in script
    assert "--test" in script
    assert '-c testimage "$IMAGE"' in script
    assert "DISTRO = \"rocket\"" in script
    assert "PREFERRED_PROVIDER_virtual/kernel = \"linux-rocket\"" in script
    assert 'KERNEL="linux-rocket"' in script
    assert "shadow" in pg
    assert "PACKAGE_CLASSES = \"package_rpm\"" in script
    splash = dest / "meta-yoctowizard/recipes-core/psplash/files/psplash-rocket.png"
    assert splash.is_file() and splash.stat().st_size > 1000
    append = (dest / "meta-yoctowizard/recipes-core/psplash/psplash_%.bbappend").read_text(encoding="utf-8")
    assert "psplash-rocket.png" in append
    assert 'MACHINE = "genericx86-64"' in script
    report = (dest / "mapping-report.json").read_text(encoding="utf-8")
    assert "hello-mcp" in report
    deps = (dest / "rocket-deps.json").read_text(encoding="utf-8")
    assert '"need": "runtime"' in deps
    assert '"need": "build"' in deps
    assert '"need": "factory"' in deps
    assert "bzip2" in deps
    assert "gettext" in deps
    assert "glibc" in deps
    world = (dest / "meta-yoctowizard/recipes-core/packagegroups/rocket-fromgit.bb").read_text(
        encoding="utf-8"
    )
    assert "hello-mcp" in world
    assert "rocket-fromgit" in script
    assert not (dest / "meta-yoctowizard/recipes-fromgit/glibc").exists()
    assert not (dest / "meta-yoctowizard/recipes-fromgit/gcc").exists()
    assert not (dest / "meta-yoctowizard/recipes-fromgit/git-glibc").exists()
    assert not (dest / "meta-yoctowizard/recipes-fromgit/git-gcc").exists()
    # linux is the kernel recipe, not a competing fromgit recipe
    assert not list((dest / "meta-yoctowizard/recipes-fromgit").glob("linux*"))
    assert not list((dest / "meta-yoctowizard/recipes-fromgit").glob("git-linux*"))
    assert not (dest / "meta-yoctowizard/recipes-fromgit/busybox").exists()
    assert not (dest / "meta-yoctowizard/recipes-fromgit/git-busybox").exists()
    assert not (dest / "meta-yoctowizard/recipes-fromgit/util-linux").exists()
    assert not (dest / "meta-yoctowizard/recipes-fromgit/openssl").exists()
    assert not (dest / "meta-yoctowizard/recipes-fromgit/e2fsprogs").exists()
    provenance = (dest / "runtime-provenance.json").read_text(encoding="utf-8")
    assert '"phase": "bootstrap"' in provenance
    assert '"source_revision": null' in provenance
    assert '"offline_ready": false' in provenance
    assert (dest / "conf/offline.conf").is_file()
    offline = (dest / "conf/offline.conf").read_text(encoding="utf-8")
    assert 'BB_NO_NETWORK = "1"' in offline
    assert 'BB_FETCH_PREMIRRORONLY = "1"' in offline
    assert (dest / "verify-runtime-provenance.py").is_file()
    assert "buildhistory" in kas
    assert 'TEST_SUITES = "ping ssh"' in kas
    assert "meta-poky:" not in kas


def test_owned_runtime_is_fail_closed_without_sources(tmp_path: Path):
    sources = materialize_tree(tmp_path / "mcp-sources")
    pkgs = discover_packages(sources)
    with pytest.raises(ValueError, match="missing SOURCES"):
        generate_project(
            tmp_path / "out",
            image_name="rocket-linux",
            machine="genericx86-64",
            poky_path="/home/renuka/poky",
            git_packages=pkgs,
            map_result=None,
            source_label=str(sources),
            owned_packages=("attr",),
        )


def test_owned_acl_selects_git_acl_and_git_attr(tmp_path: Path):
    sources = materialize_tree(tmp_path / "mcp-sources")
    (sources / "linux/SOURCES/linux-5.14.tar.xz").write_bytes(b"kernel")
    (sources / "attr/SOURCES/attr-2.5.1.tar.gz").write_bytes(b"attr")
    (sources / "acl/SOURCES/acl-2.4.0.tar.gz").write_bytes(b"acl")
    pkgs = discover_packages(sources)
    dest = generate_project(
        tmp_path / "out",
        image_name="rocket-linux",
        machine="genericx86-64",
        poky_path="/home/renuka/poky",
        git_packages=pkgs,
        map_result=None,
        source_label=str(sources),
        owned_packages=("acl",),
    )
    pg = (
        dest
        / "meta-yoctowizard/recipes-core/packagegroups/packagegroup-rocket-linux.bb"
    ).read_text(encoding="utf-8")
    assert "    git-acl \\" in pg
    assert "    git-attr \\" in pg
    assert "\n    acl \\" not in pg
    assert "\n    attr \\" not in pg
    distro = (dest / "meta-yoctowizard/conf/distro/rocket.conf").read_text(
        encoding="utf-8"
    )
    assert 'PREFERRED_PROVIDER_acl:class-target = "git-acl"' in distro
    assert 'PREFERRED_PROVIDER_attr:class-target = "git-attr"' in distro
    provenance = (dest / "runtime-provenance.json").read_text(encoding="utf-8")
    assert '"owned_runtime_sources"' in provenance
    assert '"acl"' in provenance
    assert '"attr"' in provenance
    image_manifest = tmp_path / "rocket_linux.rootfs.manifest"
    image_manifest.write_text(
        "git-acl x86_64 2.4.0\ngit-attr x86_64 2.5.1\n",
        encoding="utf-8",
    )
    verified = subprocess.run(
        [sys.executable, str(dest / "verify-runtime-provenance.py"), str(image_manifest)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert verified.returncode == 0, verified.stdout + verified.stderr

    image_manifest.write_text(
        "git-acl x86_64 2.4.0\ngit-attr x86_64 2.5.1\nattr x86_64 2.5.1\n",
        encoding="utf-8",
    )
    rejected = subprocess.run(
        [sys.executable, str(dest / "verify-runtime-provenance.py"), str(image_manifest)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert rejected.returncode == 1
    assert "forbidden stock counterpart installed: attr" in rejected.stdout
