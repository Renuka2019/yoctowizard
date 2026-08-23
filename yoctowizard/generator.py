"""Write a Kirkstone layer from git packages (spec + SOURCES) plus optional manifest mapping."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape

from yoctowizard.git_packages import GitPackage
from yoctowizard.mapper import MapResult
from yoctowizard.recipe import GeneratedRecipe, recipe_from_package

KIRKSTONE_POKY = "/home/renuka/poky"
ARCH_TO_MACHINE = {
    "x86_64": "genericx86-64",
    "amd64": "genericx86-64",
    "ppc64le": "qemuppc64",
    "ppc64": "qemuppc64",
    "s390x": "qemux86-64",  # no stock kirkstone qemu machine; demo on x86
}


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
    for pkg in git_packages or []:
        if pkg.catalog and pkg.catalog.build == "kernel":
            tarball = next((p for p in pkg.source_files if p.name.endswith((".tar.xz", ".tar.gz", ".tar.bz2"))), None)
            if tarball:
                kernel_tarball = tarball.name
                dest = output_dir / "meta-yoctowizard/recipes-kernel/linux/files" / tarball.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tarball, dest)
            continue
        rec = recipe_from_package(pkg)
        if rec.skip:
            continue
        generated.append(rec)
        # Spec-only packages have no tarball yet — do not emit a broken .bb
        # (BitBake would warn: MISSING-run-yoctowizard-fetch-sources).
        if rec.missing_sources:
            continue
        recipe_dir = output_dir / "meta-yoctowizard" / "recipes-fromgit" / rec.name
        files_dir = recipe_dir / "files"
        files_dir.mkdir(parents=True, exist_ok=True)
        _write_unix(recipe_dir / rec.recipe_filename, rec.content)
        for fname, src in rec.files.items():
            shutil.copy2(src, files_dir / fname)

    image_packages: list[str] = []
    if map_result:
        image_packages.extend(map_result.image_packages)
    for rec in generated:
        if rec.in_image and rec.name not in image_packages:
            image_packages.append(rec.name)

    ctx = {
        "image_name": image_name,
        "machine": machine,
        "poky_path": poky_path,
        "packages": image_packages,
        "kernel_requested": bool(map_result.kernel_requested) if map_result else True,
        "source_label": source_label,
        "source_git": source_git or source_label,
        "layer_name": "meta-yoctowizard",
        "kernel_tarball": kernel_tarball,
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
        "meta-yoctowizard/recipes-kernel/linux/linux-vanilla-5.14.bb": "linux-vanilla-5.14.bb.j2",
        "build-kirkstone.sh": "build-kirkstone.sh.j2",
    }
    for rel, tmpl in files.items():
        dest = output_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        _write_unix(dest, env.get_template(tmpl).render(**ctx))

    report = {
        "source": source_label,
        "source_git": source_git,
        "yocto_release": "kirkstone",
        "poky_path": poky_path,
        "machine": machine,
        "distro": "rocket",
        "image_name": image_name,
        "kernel": "linux-vanilla-5.14 (5.14.0, x86_64_defconfig)",
        "kernel_from_git": bool(kernel_tarball),
        "image_packages": image_packages,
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
        "note": (
            "Image packages hello-mcp and mcp-banner are built from git spec+SOURCES. "
            "Other basic packages are on git as spec+SOURCES; bitbake git-<name> after fetch-sources. "
            "Poky still provides the cross compiler and boot libc."
        ),
    }
    _write_unix(output_dir / "mapping-report.json", json.dumps(report, indent=2) + "\n")
    return output_dir


def _write_unix(path: Path, text: str) -> None:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    path.write_bytes(normalized.encode("utf-8"))
