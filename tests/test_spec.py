from pathlib import Path

from yoctowizard.git_packages import discover_packages, materialize_tree
from yoctowizard.recipe import recipe_from_package
from yoctowizard.spec_parser import parse_spec, recipe_pv, yocto_license


def test_parse_acl_spec_from_examples():
    spec = parse_spec(Path(__file__).resolve().parents[1] / "examples/mcp-sources/acl/acl.spec")
    assert spec.name == "acl"
    assert spec.version == "2.4.0"
    assert "acl-2.4.0.tar.gz" in spec.sources


def test_yocto_license_mapping():
    assert yocto_license("GPLv2") == "GPL-2.0-only"
    assert yocto_license("MIT") == "MIT"


def test_discover_and_attr_recipe(tmp_path: Path):
    root = materialize_tree(tmp_path / "mcp-sources")
    pkgs = {p.name: p for p in discover_packages(root)}
    assert "hello-mcp" not in pkgs
    assert "mcp-banner" not in pkgs
    assert "busybox" in pkgs
    assert "attr" in pkgs
    attr = pkgs["attr"]
    (attr.source_dir / "attr-2.5.1.tar.gz").write_bytes(b"placeholder")
    attr.source_files = sorted(p for p in attr.source_dir.iterdir() if p.is_file())
    rec = recipe_from_package(attr)
    assert rec.name == "git-attr"
    assert rec.in_image is True
    assert "file://attr-2.5.1.tar.gz" in rec.content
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
    attr = next(p for p in discover_packages(root) if p.name == "attr")
    (attr.source_dir / "attr-2.5.1.tar.gz").write_bytes(b"placeholder")
    attr.source_files = sorted(p for p in attr.source_dir.iterdir() if p.is_file())
    rec = recipe_from_package(attr)
    assert "never modified" in rec.content
    assert "attr.spec" in rec.content


def test_parse_original_acl_spec():
    spec = parse_spec(Path(__file__).resolve().parents[1] / "examples/mcp-sources/acl/acl.spec")
    assert spec.name == "acl"
    assert spec.version == "2.4.0"
    assert "acl-2.4.0.tar.gz" in spec.sources
    assert spec.license == "GPLv2+"
    assert [sp.name for sp in spec.subpackages] == ["libacl", "libacl-devel"]
    assert any("${bindir}/getfacl" in line for line in spec.main_files)
    libacl = next(sp for sp in spec.subpackages if sp.name == "libacl")
    assert any("${libdir}/libacl.so.*" in line for line in libacl.files)


def test_original_acl_spec_becomes_autotools_recipe(tmp_path: Path):
    spec_src = Path(__file__).resolve().parents[1] / "examples/mcp-sources/acl/acl.spec"
    pkg = tmp_path / "acl"
    sources = pkg / "SOURCES"
    sources.mkdir(parents=True)
    (pkg / "acl.spec").write_text(spec_src.read_text(encoding="utf-8"), encoding="utf-8")
    (sources / "acl-2.4.0.tar.gz").write_bytes(b"placeholder")
    from yoctowizard.git_packages import GitPackage
    from yoctowizard.spec_parser import parse_spec as parse

    parsed = parse(pkg / "acl.spec")
    rec = recipe_from_package(
        GitPackage(
            name="acl",
            path=pkg,
            spec_path=pkg / "acl.spec",
            spec=parsed,
            source_dir=sources,
            source_files=[sources / "acl-2.4.0.tar.gz"],
        )
    )
    assert rec.skip is False
    assert rec.in_image is True
    assert rec.name == "git-acl"
    assert rec.source_name == "acl"
    assert 'PROVIDES += "acl"' in rec.content
    assert 'RPROVIDES:${PN} += "acl"' in rec.content
    assert 'PR = "1"' in rec.content
    assert "inherit autotools" in rec.content
    assert "file://acl-2.4.0.tar.gz" in rec.content
    assert "%gpgverify" not in rec.content
    assert "%find_lang" not in rec.content
    assert rec.missing_sources == []
    assert "PKG:${PN}" not in rec.content
    assert 'PACKAGES =+ "${PN}-libacl ${PN}-libacl-dev"' in rec.content
    assert "FILES:${PN}-libacl" in rec.content
    assert "${libdir}/libacl.so.*" in rec.content
    assert "FILES:${PN}-libacl-dev" in rec.content
    assert "FILES:${PN}" in rec.content
    assert "${bindir}/getfacl" in rec.content
    assert 'RDEPENDS:${PN} += "${PN}-libacl"' in rec.content
    assert "libattr-devel" not in rec.content
    assert 'RDEPENDS:${PN}-libacl-dev += "${PN}-libacl git-attr"' in rec.content
    assert "fed54355545ffd980b814dab4a3b312c" in rec.content
    assert "6d2d9952d88b50a51a5c73dc431d06c7" in rec.content
    assert 'DEPENDS += "gettext-native git-attr"' in rec.content
    assert "inherit autotools gettext" in rec.content


def test_attr_spec_inherits_gettext(tmp_path: Path):
    spec_src = Path(__file__).resolve().parents[1] / "examples/mcp-sources/attr/attr.spec"
    pkg = tmp_path / "attr"
    sources = pkg / "SOURCES"
    sources.mkdir(parents=True)
    (pkg / "attr.spec").write_text(spec_src.read_text(encoding="utf-8"), encoding="utf-8")
    (sources / "attr-2.6.0.tar.xz").write_bytes(b"placeholder")
    from yoctowizard.git_packages import GitPackage
    from yoctowizard.spec_parser import parse_spec as parse

    parsed = parse(pkg / "attr.spec")
    rec = recipe_from_package(
        GitPackage(
            name="attr",
            path=pkg,
            spec_path=pkg / "attr.spec",
            spec=parsed,
            source_dir=sources,
            source_files=[sources / "attr-2.6.0.tar.xz"],
        )
    )
    assert rec.skip is False
    assert rec.in_image is True
    assert rec.name == "git-attr"
    assert rec.source_name == "attr"
    assert 'PROVIDES += "attr"' in rec.content
    assert "inherit autotools gettext" in rec.content
    assert "gettext-native" in rec.content
    assert "fed54355545ffd980b814dab4a3b312c" in rec.content
    assert "6d2d9952d88b50a51a5c73dc431d06c7" in rec.content


def test_bash_spec_runs_autoconf_not_autoreconf():
    bash = next(
        p
        for p in discover_packages(Path(__file__).resolve().parents[1] / "examples/mcp-sources")
        if p.name == "bash"
    )
    rec = recipe_from_package(bash)
    assert rec.skip is False
    assert rec.name == "git-bash"
    assert 'B = "${S}"' in rec.content
    assert "do_configure()" in rec.content
    assert "cd ${S}" in rec.content
    assert "    autoconf\n    oe_runconf" in rec.content
    assert "--with-bash-malloc=no" in rec.content
    assert "bash-5.2.21.tar.gz" not in rec.content
    assert "bison-native" in rec.content
    assert "file://bash-5.1.tar.gz" in rec.content
    assert 'PACKAGES =+ "${PN}-dev"' not in rec.content
    assert "FILES:${PN}-dev" in rec.content


def test_ncurses_multiline_configure_is_not_extra_oeconf():
    from yoctowizard.recipe import _configure_args
    from yoctowizard.spec_parser import parse_spec as parse

    spec = parse(Path(__file__).resolve().parents[1] / "examples/mcp-sources/ncurses/ncurses.spec")
    assert "%configure $(" in spec.build
    assert _configure_args(spec.build) == ""
    pkg = Path(__file__).resolve().parents[1] / "examples/mcp-sources/ncurses"
    sources = pkg / "SOURCES"
    tarball = next((p for p in sources.iterdir() if p.suffix in {".tgz", ".gz", ".bz2", ".xz"} and "ncurses" in p.name and not p.name.endswith(".asc")), None)
    if tarball is None:
        return
    from yoctowizard.git_packages import GitPackage

    rec = recipe_from_package(
        GitPackage(
            name="ncurses",
            path=pkg,
            spec_path=pkg / "ncurses.spec",
            spec=spec,
            source_dir=sources,
            source_files=[tarball],
        )
    )
    assert rec.name == "git-ncurses"
    assert 'EXTRA_OECONF += "$("' not in rec.content
    assert "EXTRA_OECONF" not in rec.content or "$(" not in rec.content


def test_sudo_package_suffix_without_n_flag():
    spec = parse_spec(Path(__file__).resolve().parents[1] / "examples/mcp-sources/sudo/sudo.spec")
    assert spec.name == "sudo"
    names = [sp.name for sp in spec.subpackages]
    assert "sudo-devel" in names
    assert "sudo-python-plugin" in names
    devel = next(sp for sp in spec.subpackages if sp.name == "sudo-devel")
    assert any("${includedir}/sudo_plugin.h" in line for line in devel.files)


def test_python_pip_optional_prerel_version():
    spec = parse_spec(
        Path(__file__).resolve().parents[1] / "examples/mcp-sources/python-pip/python-pip.spec"
    )
    assert spec.name == "python-pip"
    assert spec.version == "21.3.1"
    assert "?" not in spec.version
    assert ":" not in spec.version


def test_python_pip_recipe_filename_is_windows_safe():
    pip = next(
        p
        for p in discover_packages(Path(__file__).resolve().parents[1] / "examples/mcp-sources")
        if p.name == "python-pip"
    )
    rec = recipe_from_package(pip)
    assert rec.skip is False
    assert rec.recipe_filename == "git-python-pip_21.3.1.bb"
    assert rec.version == "21.3.1"
    assert 'PV = "21.3.1"' in rec.content
    for ch in '<>:"/\\|?*':
        assert ch not in rec.recipe_filename


def test_recipe_pv_strips_leftover_rpm_macros():
    assert recipe_pv("21.3.1%{?prerel:~%{prerel}}") == "21.3.1"
    assert recipe_pv("1.0") == "1.0"


def test_rpm_skips_disabled_bdb_source():
    spec = parse_spec(Path(__file__).resolve().parents[1] / "examples/mcp-sources/rpm/rpm.spec")
    assert spec.name == "rpm"
    assert spec.version == "4.16.1.3"
    assert "rpm-4.16.1.3.tar.bz2" in spec.sources
    assert "db-5.3.15.tar.gz" not in spec.sources
    rpm = next(
        p
        for p in discover_packages(Path(__file__).resolve().parents[1] / "examples/mcp-sources")
        if p.name == "rpm"
    )
    rec = recipe_from_package(rpm)
    assert rec.skip is False
    assert rec.missing_sources == []
    assert rec.recipe_filename == "git-rpm_4.16.1.3.bb"
    assert "file://rpm-4.16.1.3.tar.bz2" in rec.content
    assert "db-5.3.15.tar.gz" not in rec.content
