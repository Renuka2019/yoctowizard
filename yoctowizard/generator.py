"""Write a Kirkstone layer from git packages (spec + SOURCES) plus optional manifest mapping."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from importlib.resources import files as pkg_files
from jinja2 import Environment, PackageLoader, select_autoescape

from yoctowizard.catalog import DROPPED_PACKAGES, bbmask_for_recipes, skip_bitbake_recipe
from yoctowizard.deps import inventory
from yoctowizard.git_packages import GitPackage
from yoctowizard.mapper import MapResult
from yoctowizard.provenance import (
    evaluate_provenance,
    github_provider_list,
    github_runtime_list,
    recipe_name,
    stock_package_name,
)
from yoctowizard.recipe import GeneratedRecipe, recipe_from_package

KIRKSTONE_POKY = "/home/renuka/poky"
ARCH_TO_MACHINE = {
    "x86_64": "genericx86-64",
    "amd64": "genericx86-64",
    "ppc64le": "qemuppc64",
    "ppc64": "qemuppc64",
    "s390x": "qemux86-64",  # no stock kirkstone qemu machine; demo on x86
}
MACHINE_TO_ARCH = {
    "genericx86-64": "x86_64",
    "qemux86-64": "x86_64",
    "qemuppc64": "ppc64le",
}

# Merged after x86_64_defconfig. RHEL certs/BTF break a defconfig build.
_KERNEL_ROCKET_CFG = """\
CONFIG_CGROUPS=y
CONFIG_CGROUP_SCHED=y
CONFIG_FAIR_GROUP_SCHED=y
CONFIG_CFS_BANDWIDTH=y
# CONFIG_DEBUG_INFO_BTF is not set
CONFIG_SYSTEM_TRUSTED_KEYS=""
CONFIG_SYSTEM_REVOCATION_KEYS=""
# CONFIG_MODULE_SIG_ALL is not set
# psplash needs a built-in framebuffer (modules load too late). BIOS QEMU: vesafb.
CONFIG_FB=y
CONFIG_FB_VESA=y
CONFIG_FRAMEBUFFER_CONSOLE=y
CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y
CONFIG_VT=y
CONFIG_VT_CONSOLE=y
CONFIG_DRM=y
CONFIG_DRM_BOCHS=y
"""


def generate_project(
    output_dir: Path,
    *,
    image_name: str,
    machine: str,
    poky_path: str,
    git_packages: list[GitPackage] | None = None,
    map_result: MapResult | None = None,
    source_label: str,
    source_git: str | None = None,
    runtime_phase: str = "bootstrap",
    owned_packages: tuple[str, ...] = (),
) -> Path:
    output_dir = output_dir.resolve()
    env = Environment(
        loader=PackageLoader("yoctowizard", "templates"),
        autoescape=select_autoescape(enabled_extensions=()),
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )

    generated: list[GeneratedRecipe] = []
    kernel_tarball: str | None = None
    kernel_files = output_dir / "meta-yoctowizard/recipes-kernel/linux/files"
    for pkg in git_packages or []:
        if pkg.catalog and pkg.catalog.build == "kernel":
            tarball = _kernel_source_archive(pkg.source_files)
            if tarball:
                kernel_tarball = tarball.name
                dest = kernel_files / tarball.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tarball, dest)
            continue
        if pkg.path.name in DROPPED_PACKAGES or pkg.spec.name in DROPPED_PACKAGES:
            continue
        if skip_bitbake_recipe(pkg.catalog):
            continue
        rec = recipe_from_package(pkg)
        generated.append(rec)
        if rec.skip:
            continue
        # Spec-only packages have no tarball yet — do not emit a broken .bb.
        # Extra SourceN from a disabled %if must not block when the archive exists.
        if rec.missing_sources and not any(
            n.lower().endswith(ext)
            for n in rec.files
            for ext in (".tar.gz", ".tar.bz2", ".tar.xz", ".tgz", ".zip", ".whl")
        ):
            continue
        layer = "meta-rocket-github" if rec.name.startswith("git-") else "meta-yoctowizard"
        recipe_dir = output_dir / layer / "recipes-fromgit" / rec.name
        files_dir = recipe_dir / "files"
        files_dir.mkdir(parents=True, exist_ok=True)
        _write_unix(recipe_dir / rec.recipe_filename, rec.content)
        for fname, src in rec.files.items():
            shutil.copy2(src, files_dir / fname)

    kernel_files.mkdir(parents=True, exist_ok=True)
    _write_unix(kernel_files / "defconfig-rocket.cfg", _KERNEL_ROCKET_CFG)

    image_packages: list[str] = []
    if map_result:
        image_packages.extend(map_result.image_packages)
    for rec in generated:
        if rec.in_image and not rec.missing_sources and rec.name not in image_packages:
            image_packages.append(rec.name)

    kernel_git_tarball = kernel_tarball
    if not kernel_tarball:
        kernel_tarball = _existing_kernel_tarball(kernel_files)

    provenance = evaluate_provenance(
        git_packages or [],
        generated,
        phase=runtime_phase,
        requested=owned_packages,
        kernel_tarball=kernel_git_tarball,
    )
    source_revision = _git_revision(Path(source_git)) if source_git else None
    provenance.manifest["source_git"] = source_git or source_label
    provenance.manifest["source_revision"] = source_revision
    if (runtime_phase != "bootstrap" or owned_packages) and provenance.blockers:
        details = "\n  - ".join(provenance.blockers)
        raise ValueError(
            "Rocket-owned runtime validation failed:\n"
            f"  - {details}\n"
            "Populate SOURCES and validate package adapters before selecting this phase."
        )

    fromgit_names = [
        r.name for r in generated if not r.skip and not r.missing_sources and r.recipe_filename
    ]
    runtime_packages = list(provenance.runtime_packages)
    for package in image_packages:
        if package not in runtime_packages:
            runtime_packages.append(package)
    github_runtime_packages = list(
        github_runtime_list(generated, source_git=source_git)
    )
    github_provider_preferences = github_provider_list(generated)
    ctx = {
        "image_name": image_name,
        "machine": machine,
        "poky_path": poky_path,
        "packages": image_packages,
        "runtime_packages": runtime_packages,
        "github_runtime_packages": github_runtime_packages,
        "github_provider_preferences": github_provider_preferences,
        "runtime_phase": runtime_phase,
        "strict_runtime": runtime_phase != "bootstrap" or bool(owned_packages),
        "tmp_dir_name": "tmp-rocket-complete" if runtime_phase == "complete" else "tmp",
        "owned_runtime_sources": list(provenance.owned),
        "owned_provider_preferences": [
            {"provider": stock_package_name(name), "recipe": recipe_name(name)}
            for name in provenance.owned
        ],
        "kernel_requested": bool(map_result.kernel_requested) if map_result else True,
        "source_label": source_label,
        "source_git": source_git or source_label,
        "layer_name": "meta-yoctowizard",
        "kernel_tarball": kernel_tarball,
        "kernel_unpack_dir": _unpack_dir_name(kernel_tarball) if kernel_tarball else "linux-5.14",
        "fromgit_recipes": fromgit_names,
        "bbmask": bbmask_for_recipes(fromgit_names),
        "fromgit": [
            {
                "name": r.name,
                "version": r.version,
                "in_image": r.in_image,
                "missing": r.missing_sources,
            }
            for r in generated
        ],
    }

    files = {
        "kas.yml": "kas.yml.j2",
        "README.md": "project_readme.md.j2",
        "meta-yoctowizard/conf/layer.conf": "layer.conf.j2",
        "meta-yoctowizard/conf/distro/rocket.conf": "rocket.conf.j2",
        f"meta-yoctowizard/recipes-core/images/{image_name}.bb": "image.bb.j2",
        "meta-yoctowizard/recipes-core/images/rocket-initramfs.bb": "rocket-initramfs.bb.j2",
        "meta-yoctowizard/wic/rocket-bios.wks": "rocket-bios.wks.j2",
        "meta-yoctowizard/wic/rocket-syslinux.cfg": "rocket-syslinux.cfg.j2",
        "meta-yoctowizard/recipes-core/packagegroups/packagegroup-rocket-linux.bb": "packagegroup-rocket-linux.bb.j2",
        "meta-yoctowizard/recipes-core/packagegroups/rocket-fromgit.bb": "rocket-fromgit.bb.j2",
        "meta-yoctowizard/recipes-kernel/linux/linux-rocket_5.14.bb": "linux-rocket_5.14.bb.j2",
        "meta-rocket-github/conf/layer.conf": "github-layer.conf.j2",
        "meta-rocket-github/conf/distro/rocket-github-providers.inc": "rocket-github-providers.inc.j2",
        "meta-rocket-github/recipes-core/packagegroups/packagegroup-rocket-github.bb": "packagegroup-rocket-github.bb.j2",
        f"meta-rocket-github/recipes-core/images/{image_name}.bbappend": "rocket-linux.bbappend.j2",
        "conf/offline.conf": "offline.conf.j2",
        "verify-runtime-provenance.py": "verify-runtime-provenance.py.j2",
        "build-kirkstone.sh": "build-kirkstone.sh.j2",
    }
    for rel, tmpl in files.items():
        dest = output_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        _write_unix(dest, env.get_template(tmpl).render(**ctx))
    _drop_legacy_generated(output_dir)
    _copy_splash(output_dir)

    report = {
        "source": source_label,
        "source_git": source_git,
        "source_revision": source_revision,
        "yocto_release": "kirkstone",
        "poky_path": poky_path,
        "machine": machine,
        "arch": MACHINE_TO_ARCH.get(machine, machine),
        "distro": "rocket",
        "distro_name": "Rocket Linux",
        "image_name": image_name,
        "image_basename": "rocket_linux",
        "kernel": "linux-rocket (5.14.0, x86_64_defconfig)",
        "kernel_from_git": bool(kernel_git_tarball),
        "image_packages": github_runtime_packages,
        "runtime_phase": runtime_phase,
        "runtime_provenance": provenance.manifest,
        "git_recipes": [
            {
                "recipe": r.name,
                "version": r.version,
                "in_image": r.in_image,
                "missing_sources": r.missing_sources,
            }
            for r in generated
        ],
        "skipped": [{"rpm": n, "reason": r} for n, r in (map_result.skipped if map_result else [])],
        "mapped_from": map_result.mapped_from if map_result else {},
        "dependencies": inventory(),
        "note": (
            "Poky/OpenEmbedded is build machinery. runtime-provenance.json records "
            "which target packages are Rocket-owned and which remain approved bootstrap "
            "providers. git-<name> target recipes do not replace Poky *-native tools."
        ),
    }
    _write_unix(output_dir / "mapping-report.json", json.dumps(report, indent=2) + "\n")
    _write_unix(output_dir / "rocket-deps.json", json.dumps(inventory(), indent=2) + "\n")
    _write_unix(
        output_dir / "runtime-provenance.json",
        json.dumps(provenance.manifest, indent=2) + "\n",
    )
    return output_dir


def _drop_legacy_generated(output_dir: Path) -> None:
    """Remove old kernel names and leftover original-PN recipe dirs."""
    kernel_dir = output_dir / "meta-yoctowizard/recipes-kernel/linux"
    for stale in ("linux-vanilla-5.14.bb", "linux_5.14.bb"):
        old = kernel_dir / stale
        if old.exists():
            old.unlink()
    keep: set[str] = set()
    for layer in ("meta-yoctowizard", "meta-rocket-github"):
        fromgit = output_dir / layer / "recipes-fromgit"
        if not fromgit.is_dir():
            continue
        for child in list(fromgit.iterdir()):
            if not child.is_dir():
                continue
            if child.name.startswith("git-") or child.name in keep:
                continue
            shutil.rmtree(child)


def _kernel_source_archive(files: list[Path]) -> Path | None:
    """Pick kernel.org linux-5.14.tar.xz, not the RHEL linux-5.14.0-*.el9 tarball."""

    def usable(p: Path) -> bool:
        n = p.name.lower()
        if not n.startswith("linux-"):
            return False
        if not n.endswith((".tar.xz", ".tar.gz", ".tar.bz2")):
            return False
        if "stablelist" in n or "kabi" in n:
            return False
        if ".el" in n or "rhel" in n or "redhat" in n:
            return False
        return True

    archives = [p for p in files if usable(p)]
    preferred = [p for p in archives if p.name.startswith("linux-5.14.tar.")]
    if preferred:
        return preferred[0]
    if not archives:
        return None
    return max(archives, key=lambda p: p.stat().st_size if p.is_file() else 0)


def _existing_kernel_tarball(files_dir: Path) -> str | None:
    if not files_dir.is_dir():
        return None
    found = _kernel_source_archive(list(files_dir.iterdir()))
    return found.name if found else None


def _unpack_dir_name(tarball: str) -> str:
    name = tarball
    for ext in (".tar.xz", ".tar.bz2", ".tar.gz", ".tgz"):
        if name.lower().endswith(ext):
            return name[: -len(ext)]
    return name


def _copy_splash(output_dir: Path) -> None:
    """Rocket-Linux logo splash. psplash draws a live progress bar at boot."""
    dest_dir = output_dir / "meta-yoctowizard/recipes-core/psplash/files"
    dest_dir.mkdir(parents=True, exist_ok=True)
    src = pkg_files("yoctowizard.data").joinpath("psplash-rocket.png")
    shutil.copyfile(src, dest_dir / "psplash-rocket.png")
    _write_unix(
        dest_dir / "fb.conf",
        "[Unit]\n"
        "# Skip (do not fail boot) when QEMU is -nographic / no /dev/fb0.\n"
        "ConditionPathExists=/dev/fb0\n",
    )
    _write_unix(
        output_dir / "meta-yoctowizard/recipes-core/psplash/psplash_%.bbappend",
        'FILESEXTRAPATHS:prepend := "${THISDIR}/files:"\n'
        'SRC_URI += "file://fb.conf"\n'
        "# Artwork is logo + title only. psplash paints a real progress bar.\n"
        'SPLASH_IMAGES = "file://psplash-rocket.png;outsuffix=default"\n'
        "\n"
        "do_install:append() {\n"
        "    install -d ${D}${systemd_system_unitdir}/psplash-start.service.d\n"
        "    install -m 0644 ${WORKDIR}/fb.conf \\\n"
        "        ${D}${systemd_system_unitdir}/psplash-start.service.d/fb.conf\n"
        "}\n"
        "\n"
        'FILES:${PN} += "${systemd_system_unitdir}/psplash-start.service.d"\n',
    )


def _write_unix(path: Path, text: str) -> None:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    path.write_bytes(normalized.encode("utf-8"))


def _git_revision(path: Path) -> str | None:
    if not path.exists():
        return None
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else None
