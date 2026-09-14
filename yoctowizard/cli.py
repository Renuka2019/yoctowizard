"""yoctowizard command line."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import click

from yoctowizard.catalog import BASIC_PACKAGES
from yoctowizard.generator import ARCH_TO_MACHINE, KIRKSTONE_POKY, generate_project
from yoctowizard.git_packages import discover_packages, fetch_git, fetch_sources, materialize_tree
from yoctowizard.srpm import fetch_srpms
from yoctowizard.mapper import map_packages
from yoctowizard.own import own_packages
from yoctowizard.closure import rhel_image_seeds
from yoctowizard.provenance import RUNTIME_PHASES
from yoctowizard.xml_parser import parse_manifest

DEFAULT_SOURCES = Path("examples/mcp-sources")


@click.group()
def main() -> None:
    """Build customer packages with Yocto from git spec+SOURCES (not mcp-mock)."""


@main.command("init-sources")
@click.option(
    "-o",
    "--output",
    type=click.Path(path_type=Path),
    default=DEFAULT_SOURCES,
    help="Git-style package tree to create.",
)
def init_sources(output: Path) -> None:
    """Create the basic-functionality package tree (spec + SOURCES layout)."""
    dest = materialize_tree(output)
    n = len(BASIC_PACKAGES)
    click.echo(f"Wrote {n} packages under {dest}")
    click.echo("Next: yoctowizard fetch-sources  # public tarballs into SOURCES/")
    click.echo("Then push that folder to git. Do not copy MCP CVS or RHEL portal RPMs.")


@main.command("fetch-sources")
@click.option(
    "-d",
    "--dir",
    "root",
    type=click.Path(path_type=Path),
    default=DEFAULT_SOURCES,
    help="Package tree (created by init-sources).",
)
@click.option("--package", "names", multiple=True, help="Only these packages (default: all).")
def fetch_sources_cmd(root: Path, names: tuple[str, ...]) -> None:
    """Download public CentOS/Fedora-equivalent tarballs into SOURCES/."""
    results = fetch_sources(root, list(names) if names else None)
    failed = 0
    for name, msg in results:
        click.echo(f"  {name}: {msg}")
        if msg.startswith("FAILED"):
            failed += 1
    click.echo(f"Done. {len(results) - failed} ok, {failed} failed.")
    click.echo("Yocto will use these files (file://). It will not fetch those packages itself.")


@main.command("fetch-srpm")
@click.option(
    "-d",
    "--dir",
    "root",
    type=click.Path(path_type=Path),
    default=DEFAULT_SOURCES,
    help="Package tree to fill from official src.rpm.",
)
@click.option("--package", "names", multiple=True, help="Only these packages (default: all).")
def fetch_srpm_cmd(root: Path, names: tuple[str, ...]) -> None:
    """Download official CentOS Stream / EPEL / Fedora src.rpm and extract spec+SOURCES."""
    results = fetch_srpms(root, list(names) if names else None)
    failed = 0
    for name, msg in results:
        click.echo(f"  {name}: {msg}")
        if msg.startswith("FAILED"):
            failed += 1
    click.echo(f"Done. {len(results) - failed} ok, {failed} failed.")
    click.echo("Each package now has SRPMS/*.src.rpm plus the extracted spec and SOURCES/.")


@main.command("own")
@click.option(
    "-d",
    "--dir",
    "--from-git",
    "root",
    type=click.Path(path_type=Path),
    default=DEFAULT_SOURCES,
    help="Package git tree (spec + SOURCES).",
)
@click.option("--package", "names", multiple=True, help="Seed package (repeatable).")
@click.option(
    "--rhel-image",
    is_flag=True,
    help="Seed the RHEL-like set: GNU userland + networking + rpm/dnf.",
)
@click.option("--fetch/--no-fetch", default=True, show_default=True, help="Fetch missing src.rpm from CentOS/EPEL/Fedora.")
def own_cmd(root: Path, names: tuple[str, ...], rhel_image: bool, fetch: bool) -> None:
    """Close runtime/build deps, fetch public SRPMs onto GitHub, write github-closure.json.

    meta-rocket-github (created by `create`) then installs those git-* recipes
    instead of Poky recipes-core.
    """
    seeds: tuple[str, ...]
    if rhel_image or not names:
        seeds = tuple(dict.fromkeys((*names, *rhel_image_seeds())))
    else:
        seeds = names
    result = own_packages(root, seeds, fetch=fetch)
    click.echo(f"Seeds: {', '.join(result.closure.seeds)}")
    click.echo(f"Runtime on GitHub: {len(result.closure.runtime)}  {', '.join(result.closure.runtime)}")
    click.echo(f"Build on GitHub: {len(result.closure.build)}  {', '.join(result.closure.build) or '(none)'}")
    if result.closure.missing:
        click.echo(f"Still missing SRPMs: {', '.join(result.closure.missing)}")
    if result.closure.skipped:
        click.echo(f"Skipped (toolchain/factory): {', '.join(result.closure.skipped[:24])}")
    for name, msg in result.fetched:
        click.echo(f"  {name}: {msg}")
    click.echo(f"Wrote {result.closure_path}")
    click.echo("Next: python -m yoctowizard create --from-git {root} -o output/rocket_linux --arch x86_64".format(root=root))
    click.echo("Then copy the project to the VM and: bash ./build-kirkstone.sh --kernel && bash ./build-kirkstone.sh --image")


@main.command("fetch")
@click.argument("git_url")
@click.option(
    "-o",
    "--output",
    type=click.Path(path_type=Path),
    default=Path("packages"),
    help="Where to clone/copy the package git.",
)
def fetch_cmd(git_url: str, output: Path) -> None:
    """Clone or copy a package git (spec + SOURCES per package)."""
    dest = fetch_git(git_url, output)
    pkgs = discover_packages(dest)
    click.echo(f"Fetched {dest} ({len(pkgs)} packages with specs)")
    for pkg in pkgs:
        src = "yes" if pkg.has_sources else "MISSING — run fetch-sources"
        click.echo(f"  {pkg.name}  spec={pkg.spec_path.name}  sources={src}")


@main.command()
@click.argument("path", type=click.Path(exists=True, path_type=Path), required=False)
@click.option(
    "--from-git",
    type=click.Path(path_type=Path),
    default=None,
    help="Package tree to inspect.",
)
def inspect(path: Path | None, from_git: Path | None) -> None:
    """Show git packages, or map a project XML / name list."""
    if from_git or path is None or (path and path.is_dir()):
        git_root = from_git or path or DEFAULT_SOURCES
        if not git_root.exists():
            materialize_tree(git_root)
        pkgs = discover_packages(git_root)
        if not pkgs:
            materialize_tree(git_root)
            pkgs = discover_packages(git_root)
        click.echo(f"Git packages in {git_root}: {len(pkgs)}")
        for pkg in pkgs:
            nfiles = len([p for p in pkg.source_files if p.name != ".gitkeep"])
            click.echo(f"  {pkg.spec.name:16} {pkg.spec.version:12} SOURCES={nfiles}  {pkg.spec.summary}")
        return
    parsed = parse_manifest(path)
    mapped = map_packages(parsed.packages)
    click.echo(f"Project: {parsed.name}  arch={parsed.arch}")
    click.echo(f"RPM names: {len(parsed.packages)}")
    click.echo(f"IMAGE_INSTALL ({len(mapped.image_packages)}):")
    for name in mapped.image_packages:
        click.echo(f"  {name}")
    click.echo(f"Skipped ({len(mapped.skipped)}):")
    for rpm, reason in mapped.skipped[:40]:
        click.echo(f"  {rpm}: {reason}")
    if len(mapped.skipped) > 40:
        click.echo(f"  ... {len(mapped.skipped) - 40} more")


@main.command()
@click.argument("manifest_arg", type=click.Path(exists=True, path_type=Path), required=False)
@click.option(
    "--from-git",
    type=click.Path(path_type=Path),
    default=DEFAULT_SOURCES,
    help="Package git tree (spec + SOURCES).",
)
@click.option(
    "--manifest",
    type=click.Path(exists=True, path_type=Path),
    default=None,
    help="Optional customer XML / name list (extra IMAGE_INSTALL mapping).",
)
@click.option(
    "-o",
    "--output",
    type=click.Path(path_type=Path),
    default=Path("output/from-git"),
    help="Directory to write the generated Yocto project.",
)
@click.option(
    "--image-name",
    default="rocket-linux",
    help="BitBake image recipe name (deploys as rocket_linux).",
)
@click.option(
    "--machine",
    default="genericx86-64",
    help="Yocto MACHINE. Default genericx86-64 = x86_64 CPU family (IBM-style).",
)
@click.option("--arch", default=None, help="x86_64 (genericx86-64), ppc64le, or s390x.")
@click.option("--poky-path", default=KIRKSTONE_POKY, show_default=True)
@click.option("--package", "only", multiple=True, help="Only generate these git packages.")
@click.option(
    "--runtime-phase",
    type=click.Choice(RUNTIME_PHASES),
    default="bootstrap",
    show_default=True,
    help="Cumulative Rocket-owned runtime migration phase.",
)
@click.option(
    "--owned-package",
    "owned_packages",
    multiple=True,
    help="Select one validated git package for the image; repeat as needed.",
)
def create(
    manifest_arg: Path | None,
    from_git: Path,
    manifest: Path | None,
    output: Path,
    image_name: str,
    machine: str,
    arch: str | None,
    poky_path: str,
    only: tuple[str, ...],
    runtime_phase: str,
    owned_packages: tuple[str, ...],
) -> None:
    """Create a Yocto project from git packages (spec + SOURCES)."""
    manifest = manifest or manifest_arg
    if arch:
        machine = ARCH_TO_MACHINE.get(arch.replace("-", "_").lower(), machine)
        if arch.lower() == "s390x":
            click.echo("Note: stock Kirkstone has no s390x QEMU machine; using qemux86-64 for the demo.")
    if not from_git.exists():
        materialize_tree(from_git)
    pkgs = discover_packages(from_git)
    if not pkgs:
        materialize_tree(from_git)
        pkgs = discover_packages(from_git)
    if only:
        wanted = set(only)
        pkgs = [p for p in pkgs if p.name in wanted or p.spec.name in wanted]
    mapped = map_packages(parse_manifest(manifest).packages) if manifest else None
    try:
        dest = generate_project(
            output,
            image_name=image_name,
            machine=machine,
            poky_path=poky_path,
            git_packages=pkgs,
            map_result=mapped,
            source_label=str(from_git),
            source_git=str(from_git.resolve()),
            runtime_phase=runtime_phase,
            owned_packages=owned_packages,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Git packages: {len(pkgs)}")
    click.echo(f"Wrote {dest}")
    click.echo("Spec files were not modified (same rule as mcp-mock). Recipes are generated from them.")
    click.echo("Distro is Rocket Linux; image is rocket_linux (not packagegroup-core-boot).")
    click.echo("meta-rocket-github (priority 20) installs GitHub git-* recipes, not Poky recipes-core.")
    click.echo(f"Runtime migration phase: {runtime_phase}")
    if owned_packages:
        click.echo(f"Rocket-owned image packages: {', '.join(owned_packages)}")
    click.echo("Kernel is linux-rocket 5.14 (PN cannot be linux). wget is in the image.")
    click.echo()
    click.echo("On the Linux VM (kernel, then git deps, then image):")
    click.echo(f"  bash {dest / 'build-kirkstone.sh'} --kernel")
    click.echo(f"  bash {dest / 'build-kirkstone.sh'} --packages")
    click.echo("  # --packages = bitbake rocket-fromgit (all git-* with SOURCES)")
    click.echo(f"  bash {dest / 'build-kirkstone.sh'} --image")
    click.echo(f"  bash {dest / 'build-kirkstone.sh'} --all")
    click.echo("Single package (like make REPO=mcp10 mockbuild):")
    click.echo(f"  bash {dest / 'build-kirkstone.sh'} --package git-acl")
    click.echo("RPMs: tmp/deploy/rpm/")


@main.command()
@click.argument("project", type=click.Path(exists=True, path_type=Path))
@click.option("--package", default=None, help="BitBake this recipe only (default: the image).")
@click.option("--image-name", default="rocket-linux")
def build(project: Path, package: str | None, image_name: str) -> None:
    """Run the build on Linux. On Windows, prints the VM command."""
    script = project / "build-kirkstone.sh"
    if not script.exists():
        raise click.UsageError(f"No build-kirkstone.sh in {project} — run create first")
    args = [str(script)]
    if package:
        args.extend(["--package", package])
    if sys.platform == "win32":
        click.echo("Build on the Linux VM (BitBake does not run on Windows):")
        click.echo("  chmod +x build-kirkstone.sh")
        click.echo("  " + " ".join(args))
        return
    os.chmod(script, 0o755)
    raise SystemExit(subprocess.call(args))


@main.command("security-scan")
@click.option(
    "-d",
    "--from-git",
    "root",
    type=click.Path(path_type=Path),
    default=DEFAULT_SOURCES,
    help="Package git tree (spec + SOURCES).",
)
@click.option("--package", "names", multiple=True, help="Only these packages (default: all).")
@click.option(
    "--projects",
    "projects_root",
    type=click.Path(path_type=Path),
    default=None,
    help="Scan packages in each generated project under this folder.",
)
@click.option("--check-open", is_flag=True, help="Query public OSV for CVEs not on git.")
@click.option("--update", "do_update", is_flag=True, help="Fetch latest public src.rpm for packages with open CVEs.")
@click.option("--yes", "yes", is_flag=True, help="Required with --update (no prompt).")
def security_scan_cmd(
    root: Path,
    names: tuple[str, ...],
    projects_root: Path | None,
    check_open: bool,
    do_update: bool,
    yes: bool,
) -> None:
    """List patched CVEs on git; optionally show open public CVEs and update."""
    from yoctowizard.studio import apply_approved_updates, security_report, security_report_for_projects

    if projects_root is not None:
        report = security_report_for_projects(
            root, projects_root, check_open=check_open or do_update
        )
        click.echo(
            f"{len(report.get('projects') or [])} project(s), "
            f"{report.get('open_count', 0)} open OSV, "
            f"{report.get('update_count', 0)} newer public src.rpm"
        )
        for proj in report.get("projects") or []:
            click.echo(
                f"  {proj['name']} ({proj['arch']}): "
                f"{proj['open_count']} open, {proj['update_count']} newer src.rpm, "
                f"{len(proj['packages'])} packages in build"
            )
            for row in proj.get("rows") or []:
                click.echo(
                    f"    {row['package']} {row['version']}  {row['cve']}  {row['status']}  {row['where']}"
                )
    else:
        report = security_report(
            root, names or None, check_open=check_open or do_update, query_osv=bool(names)
        )
        click.echo(
            f"{report['cve_count']} CVE IDs on git, {report.get('open_count', 0)} open OSV, "
            f"{report.get('update_count', 0)} newer public src.rpm"
        )
        for row in report["rows"]:
            click.echo(f"  {row['package']} {row['version']}  {row['cve']}  {row['status']}  {row['where']}")
    if do_update:
        if not yes:
            raise click.UsageError("Refusing --update without --yes")
        to_fetch = report.get("updatable") or []
        if not to_fetch:
            click.echo("No newer public src.rpm and no open CVEs — nothing to update.")
            return
        click.echo("Updating: " + ", ".join(to_fetch))
        for item in apply_approved_updates(root, to_fetch):
            click.echo(f"  {item['name']}: {item['result']}")


@main.command("studio")
@click.option(
    "-d",
    "--from-git",
    "root",
    type=click.Path(path_type=Path),
    default=DEFAULT_SOURCES,
    help="Package git tree (spec + SOURCES).",
)
@click.option(
    "-o",
    "--output-root",
    type=click.Path(path_type=Path),
    default=Path("output"),
    help="Folder that holds generated Yocto projects.",
)
@click.option("--poky-path", default=KIRKSTONE_POKY, show_default=True)
@click.option("--no-splash", is_flag=True, help="Skip the launch screen.")
def studio_cmd(root: Path, output_root: Path, poky_path: str, no_splash: bool) -> None:
    """Python desktop UI: requirement → git check → fetch → deps → recipes."""
    from yoctowizard.studio_ui import run_studio

    click.echo(f"Git tree: {root.resolve()}")
    click.echo(f"Projects: {output_root.resolve()}")
    run_studio(git_root=root, output_root=output_root, poky_path=poky_path, splash=not no_splash)


if __name__ == "__main__":
    main()
