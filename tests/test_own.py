from pathlib import Path
import shutil

from yoctowizard.closure import expand_closure, rhel_image_seeds
from yoctowizard.git_packages import discover_packages, materialize_tree
from yoctowizard.own import own_packages
from yoctowizard.rpm_map import source_package

_EXAMPLES = Path(__file__).resolve().parents[1] / "examples/mcp-sources"


def _copy_pkg(dest: Path, name: str) -> None:
    shutil.copytree(_EXAMPLES / name, dest / name, dirs_exist_ok=True)


def test_rpm_names_map_to_source_packages():
    assert source_package("libattr-devel") == "attr"
    assert source_package("libacl") == "acl"
    assert source_package("openssl-devel") == "openssl"
    assert source_package("openssh-server") == "openssh"
    assert source_package("iproute") == "iproute2"
    assert source_package("python3-dnf") == "dnf"
    assert source_package("gcc") is None
    assert source_package("make") is None
    assert source_package("glibc") == "glibc"
    assert source_package("${bindir}/gpg2") is None
    assert source_package("libgnutls.so.30") is None
    assert source_package("grub") == "grub2"
    assert source_package("grub2-tools") == "grub2"
    assert source_package("grub2-efi-x64") == "grub2"
    assert source_package("grubby") == "grubby"


def test_acl_closure_pulls_attr_runtime(tmp_path: Path):
    _copy_pkg(tmp_path, "acl")
    _copy_pkg(tmp_path, "attr")
    pkgs = discover_packages(tmp_path)
    closure = expand_closure(pkgs, ("acl",))
    assert "acl" in closure.runtime
    assert "attr" in closure.runtime
    assert "gcc" not in closure.runtime
    assert "gcc" in closure.skipped or "make" in closure.skipped


def test_own_without_fetch_writes_closure(tmp_path: Path):
    _copy_pkg(tmp_path, "acl")
    _copy_pkg(tmp_path, "attr")
    result = own_packages(tmp_path, ("acl",), fetch=False)
    assert result.closure_path.is_file()
    text = result.closure_path.read_text(encoding="utf-8")
    assert '"acl"' in text
    assert '"attr"' in text
    assert "git-acl" in text
    assert "git-attr" in text


def test_rhel_image_seeds_include_network_and_dnf():
    seeds = rhel_image_seeds()
    assert "wget" in seeds
    assert "openssh" in seeds
    assert "iproute2" in seeds
    assert "rpm" in seeds
    assert "dnf" in seeds
    assert "hello-mcp" not in seeds
    assert "mcp-banner" not in seeds
    assert "glibc" not in seeds
    assert "systemd" not in seeds
    assert "gcc" not in seeds
