import pytest

from yoctowizard.provenance import (
    runtime_package_list,
    selected_packages,
)


def test_runtime_phases_are_cumulative():
    selected = selected_packages("core")
    assert "attr" in selected
    assert "acl" in selected
    assert "bash" in selected
    assert "coreutils" in selected
    assert "systemd" not in selected


def test_acl_owned_dependency_closure_includes_attr():
    assert selected_packages("bootstrap", ("acl",)) == {"acl", "attr"}


def test_runtime_package_replacement_is_target_only():
    packages = runtime_package_list({"attr", "acl"})
    assert "git-attr" in packages
    assert "git-acl" in packages
    assert "attr" not in packages
    assert "acl" not in packages
    assert "glibc" in packages
    assert "rpm" in packages
    assert "dnf" in packages
    assert "${VIRTUAL-RUNTIME_init_manager}" in packages


def test_unknown_runtime_phase_is_rejected():
    with pytest.raises(ValueError, match="unknown runtime phase"):
        selected_packages("everything")


def test_complete_phase_includes_bootstrap_boundary():
    selected = selected_packages("complete")
    assert {"rpm", "dnf", "glibc", "systemd", "base-files", "psplash"} <= selected
