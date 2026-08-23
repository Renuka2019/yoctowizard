# mcp-sources — basic-functionality packages on git

This tree is the stand-in for CVS. **Do not copy MCP CVS or RHEL portal SRPMs.**

Each directory is one package:

```
hello-mcp/
  hello-mcp.spec
  SOURCES/          ← tarball or files
  source.json       ← public download URL
```

`hello-mcp` and `mcp-banner` are fully in git (you wrote them).

Everything else is a **public** tarball (GNU, kernel.org, busybox, OpenSSH, …)
the same projects CentOS Stream / EPEL rebuild. Run:

```
yoctowizard fetch-sources
```

That fills `SOURCES/` so Yocto never has to download those packages itself.
