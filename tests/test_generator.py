from pathlib import Path
import subprocess
import sys

import pytest

from yoctowizard.generator import _kernel_source_archive, generate_project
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
    assert "require conf/distro/rocket-github-providers.inc" in distro_text
    assert 'VIRTUAL-RUNTIME_init_manager = "systemd"' in distro_text
    assert 'VIRTUAL-RUNTIME_base-utils = "packagegroup-core-base-utils"' in distro_text
    assert 'BBMASK += "meta/recipes-kernel/linux/linux-yocto"' not in distro_text
    kas = (dest / "kas.yml").read_text(encoding="utf-8")
    assert "distro: rocket" in kas
    assert 'DISTRO = "rocket"' in kas
    assert "meta-rocket-github" in kas
    image = (dest / "meta-yoctowizard/recipes-core/images/rocket-linux.bb").read_text(encoding="utf-8")
    assert "packagegroup-rocket-linux" in image
    github_layer = (dest / "meta-rocket-github/conf/layer.conf").read_text(encoding="utf-8")
    assert "BBFILE_PRIORITY_rocketgithub = \"20\"" in github_layer
    append = (dest / "meta-rocket-github/recipes-core/images/rocket-linux.bbappend").read_text(
        encoding="utf-8"
    )
    assert 'IMAGE_INSTALL = "packagegroup-rocket-github"' not in append
    assert "packagegroup-rocket-linux" in image
    github_pg = (
        dest / "meta-rocket-github/recipes-core/packagegroups/packagegroup-rocket-github.bb"
    ).read_text(encoding="utf-8")
    assert "wget" in github_pg
    assert "hello-mcp" not in github_pg
    assert "mcp-banner" not in github_pg
    assert "packagegroup-core-boot" not in image
    assert 'IMAGE_NAME = "rocket_linux"' in image
    assert "splash" in image
    assert "tar.gz" in image
    assert 'WKS_FILE:forcevariable = "rocket-bios.wks"' in image
    assert "syslinux" in image
    wks = (dest / "meta-yoctowizard/wic/rocket-bios.wks").read_text(encoding="utf-8")
    assert "bootimg-pcbios" in wks
    assert "--ptable msdos" in wks
    assert "vga=791" in wks
    assert "rocket-syslinux.cfg" in wks
    assert "bootimg-efi" not in wks
    syslinux = (dest / "meta-yoctowizard/wic/rocket-syslinux.cfg").read_text(encoding="utf-8")
    assert "SERIAL 0 115200" in syslinux
    assert "KERNEL /bzImage" in syslinux
    assert "INITRD /initramfs.img" in syslinux
    initramfs = (
        dest / "meta-yoctowizard/recipes-core/images/rocket-initramfs.bb"
    ).read_text(encoding="utf-8")
    assert "cpio.gz" in initramfs
    assert "initramfs.img" in image
    assert 'EFI_PROVIDER:forcevariable = ""' in distro_text
    pg = (dest / "meta-yoctowizard/recipes-core/packagegroups/packagegroup-rocket-linux.bb").read_text(
        encoding="utf-8"
    )
    assert "wget" in pg
    assert "rpm" in pg
    assert "dnf" in pg
    assert "git-attr" in pg
    assert "git-acl" in pg
    assert "systemd" in pg
    assert "coreutils" in pg
    assert "hello-mcp" not in pg
    assert "mcp-banner" not in pg
    assert "openssh" in pg
    assert "tzdata" in pg
    assert "SSTATE_DIR" in kas
    assert "DL_DIR" in kas
    assert 'PKGR:class-target = "rocket.${PR}"' in distro_text
    assert "PKGR:append" not in distro_text
    assert "quiet splash" in distro_text
    assert "vga=791" in distro_text
    assert 'TUNE_PKGARCH = "x86_64"' in distro_text
    kernel_bb = (dest / "meta-yoctowizard/recipes-kernel/linux/linux-rocket_5.14.bb").read_text(encoding="utf-8")
    assert "linux-5.14.tar.xz" in kernel_bb
    assert "defconfig-rocket.cfg" in kernel_bb
    assert "elfutils-native" in kernel_bb
    assert 'KERNEL_IMAGETYPE = "bzImage"' in kernel_bb
    assert 'INITRAMFS_IMAGE = "rocket-initramfs"' in kernel_bb
    assert "vmlinuz" in kernel_bb
    assert "kernel-image-bzimage" in kernel_bb
    assert "do_deploy:append" in kernel_bb
    assert "IMAGE_BOOT_FILES" in image
    assert "vmlinuz" in image
    assert "rocket_install_vmlinuz" in image
    assert "linux-${PV}.tar.xz" not in kernel_bb
    assert "-vanilla" not in kernel_bb
    cfg = (dest / "meta-yoctowizard/recipes-kernel/linux/files/defconfig-rocket.cfg").read_text(encoding="utf-8")
    assert "CONFIG_DEBUG_INFO_BTF" in cfg
    assert "CONFIG_CFS_BANDWIDTH=y" in cfg
    assert "CONFIG_FB_VESA=y" in cfg
    assert "CONFIG_DRM_BOCHS=y" in cfg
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
    assert "meta-rocket-github" in script
    assert "shadow" in pg
    assert "PACKAGE_CLASSES = \"package_rpm\"" in script
    splash = dest / "meta-yoctowizard/recipes-core/psplash/files/psplash-rocket.png"
    assert splash.is_file() and splash.stat().st_size > 1000
    append = (dest / "meta-yoctowizard/recipes-core/psplash/psplash_%.bbappend").read_text(encoding="utf-8")
    assert "psplash-rocket.png" in append
    assert "ConditionPathExists=/dev/fb0" in (
        dest / "meta-yoctowizard/recipes-core/psplash/files/fb.conf"
    ).read_text(encoding="utf-8")
    assert "psplash-start.service.d" in append
    assert 'MACHINE = "genericx86-64"' in script
    report = (dest / "mapping-report.json").read_text(encoding="utf-8")
    assert "hello-mcp" not in report
    assert "mcp-banner" not in report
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
    assert "hello-mcp" not in world
    assert "mcp-banner" not in world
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
    github_pg = (
        dest / "meta-rocket-github/recipes-core/packagegroups/packagegroup-rocket-github.bb"
    ).read_text(encoding="utf-8")
    assert "    git-acl \\" in github_pg
    assert "    git-attr \\" in github_pg
    assert list((dest / "meta-rocket-github/recipes-fromgit/git-acl").glob("git-acl_*.bb"))
    assert list((dest / "meta-rocket-github/recipes-fromgit/git-attr").glob("git-attr_*.bb"))
    providers = (
        dest / "meta-rocket-github/conf/distro/rocket-github-providers.inc"
    ).read_text(encoding="utf-8")
    assert 'PREFERRED_PROVIDER_acl:class-target = "git-acl"' in providers
    assert 'PREFERRED_PROVIDER_attr:class-target = "git-attr"' in providers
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


def test_kernel_tarball_ignores_rhel_el9(tmp_path: Path):
    el9 = tmp_path / "linux-5.14.0-737.el9.tar.xz"
    vanilla = tmp_path / "linux-5.14.tar.xz"
    el9.write_bytes(b"rhel-kernel-big" * 100)
    vanilla.write_bytes(b"kernel.org")
    chosen = _kernel_source_archive([el9, vanilla])
    assert chosen is not None
    assert chosen.name == "linux-5.14.tar.xz"
    assert _kernel_source_archive([el9]) is None


def test_generate_writes_git_rpm_recipe(tmp_path: Path):
    rpm = next(
        p
        for p in discover_packages(Path(__file__).resolve().parents[1] / "examples/mcp-sources")
        if p.name == "rpm"
    )
    dest = generate_project(
        tmp_path / "out",
        image_name="rocket-linux",
        machine="genericx86-64",
        poky_path="/home/renuka/poky",
        git_packages=[rpm],
        map_result=None,
        source_label="rpm",
    )
    bb = dest / "meta-rocket-github/recipes-fromgit/git-rpm/git-rpm_4.16.1.3.bb"
    assert bb.is_file()
    text = bb.read_text(encoding="utf-8")
    assert "file://rpm-4.16.1.3.tar.bz2" in text
    assert "db-5.3.15.tar.gz" not in text
