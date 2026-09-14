from yoctowizard.srpm import latest_srpm_name


def test_picks_latest_acl_not_nfs4_acl():
    html = """
    <a href="acl-2.3.1-3.el9.src.rpm">acl-2.3.1-3.el9.src.rpm</a>
    <a href="acl-2.3.1-4.el9.src.rpm">acl-2.3.1-4.el9.src.rpm</a>
    <a href="nfs4-acl-tools-0.4.2-3.el9.src.rpm">nfs4-acl-tools</a>
    """
    assert latest_srpm_name(html, "acl") == "acl-2.3.1-4.el9.src.rpm"
