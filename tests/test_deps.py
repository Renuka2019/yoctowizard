from yoctowizard.catalog import by_name, skip_bitbake_recipe
from yoctowizard.deps import inventory


def test_inventory_splits_runtime_build_factory():
    data = inventory()
    names_r = {p["name"] for p in data["runtime"]}
    names_b = {p["name"] for p in data["build"]}
    names_f = {p["name"] for p in data["factory"]}
    assert "wget" in names_r
    assert "bzip2" in names_r
    assert "pam" in names_r
    assert "hello-mcp" in names_r
    assert "bison" in names_b
    assert "gettext" in names_b
    assert "elfutils" in names_b
    assert names_f == {"glibc", "systemd", "gcc"}
    assert by_name()["wget"].need == "runtime"
    assert by_name()["bison"].need == "build"
    assert by_name()["glibc"].need == "factory"
    glibc = next(p for p in data["factory"] if p["name"] == "glibc")
    assert glibc["git_recipe"] is None
    assert glibc["provenance_class"] == "bootstrap"
    wget = next(p for p in data["runtime"] if p["name"] == "wget")
    assert wget["git_recipe"] == "git-wget"
    assert wget["in_image"] is True
    assert wget["provenance_class"] == "runtime"
    hello = next(p for p in data["runtime"] if p["name"] == "hello-mcp")
    assert hello["git_recipe"] == "hello-mcp"


def test_git_prefix_does_not_skip_attr_acl():
    assert skip_bitbake_recipe(by_name()["attr"]) is False
    assert skip_bitbake_recipe(by_name()["acl"]) is False
    assert skip_bitbake_recipe(by_name()["e2fsprogs"]) is False
    assert skip_bitbake_recipe(by_name()["glibc"]) is True
    assert skip_bitbake_recipe(by_name()["busybox"]) is True
