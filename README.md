# yoctowizard

Rocket Linux build tool: take packages as **spec + SOURCES on git**, generate
BitBake recipes, build Rocket RPMs and optionally compose `rocket_linux`.
OpenEmbedded is build machinery; runtime provenance is tracked separately.

Does **not** copy MCP CVS. Does **not** use RHEL Customer Portal SRPMs. Does **not** run mcp-mock.

```text
Public sources (CentOS Stream / EPEL / GNU / kernel.org)
        │
        ▼
your git   pkg/pkg.spec + pkg/SOURCES/
        │
        ▼
yoctowizard create     →  .bb recipes (file:// only)
        │
        ▼
bitbake hello-mcp      →  tmp/deploy/rpm/*.rpm
bitbake rocket-linux   →  rocket_linux image (systemd + wget + hello-mcp)
```

## Basic-functionality packages on git

These live under `examples/mcp-sources/` (push that folder to git):

| Role | Packages |
|---|---|
| Demo (yours, complete in git) | `hello-mcp`, `mcp-banner` |
| Boot | `linux` 5.14 |
| Shell + core | `busybox`, `bash`, `coreutils`, `findutils`, `grep`, `sed`, `gawk`, `which`, `tar`, `gzip`, `xz` |
| Libs | `zlib`, `openssl`, `ncurses`, `readline`, `attr`, `acl` |
| Admin | `util-linux`, `procps-ng`, `psmisc`, `less`, `shadow`, `sudo`, `tzdata`, `e2fsprogs` |
| Network | `iproute2`, `iputils`, `openssh`, `curl`, `wget` |

**hello-mcp** and **mcp-banner** are already full source. The rest are **specs + download URLs**. Fill tarballs with `yoctowizard fetch-sources` (public upstream, same projects CentOS Stream rebuilds).

Poky still provides **bitbake + cross-gcc + glibc sysroot**. That is the builder, not the customer package git.

## Install

```bash
python3 -m venv .venv
.venv\Scripts\activate          # Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

## Demo flow

```bash
# 1. Create the git-style tree (specs for every basic package)
yoctowizard init-sources

# 2. Optional: download public tarballs into SOURCES/ (not from CVS/RHEL portal)
yoctowizard fetch-sources
# or one package: yoctowizard fetch-sources --package busybox

# 3. See what is on git
yoctowizard inspect

# 4. Generate Yocto layer + recipes (SRC_URI is file:// from that git)
yoctowizard create --from-git examples/mcp-sources -o output/from-git

# 5. On the Linux VM — one package (like make REPO=mcp10 mockbuild)
cd output/from-git
chmod +x build-kirkstone.sh
./build-kirkstone.sh --package hello-mcp
# RPMs: build/tmp/deploy/rpm/

# 6. Optional: rocket_linux image (systemd + GNU userland + wget + hello-mcp)
./build-kirkstone.sh --image
```

### Move validated runtime packages to git sources

The default `bootstrap` phase keeps the existing Poky/OpenEmbedded target
providers. Select replacements explicitly after their adapters compile:

```bash
yoctowizard create --from-git examples/mcp-sources -o output/rocket_linux \
  --arch x86_64 --owned-package attr

# acl automatically selects its owned attr dependency
yoctowizard create --from-git examples/mcp-sources -o output/rocket_linux \
  --arch x86_64 --owned-package acl
```

Selection is fail-closed: generation stops if `SOURCES`, the kernel archive, or
a validated adapter is missing. `runtime-provenance.json` records owned target
packages and temporary bootstrap exceptions. `--runtime-phase libraries` and
later phases are cumulative gates; they intentionally fail until every package
in that phase has a validated adapter.

After downloads and layers are populated, prove the build is offline:

```bash
./build-kirkstone.sh --image --offline

# Boot with runqemu and execute Yocto's ping + SSH runtime tests
./build-kirkstone.sh --test --offline
```

On Windows, `yoctowizard build` prints the VM command; BitBake runs on Linux.

If BitBake errors on locale:

```bash
export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8
```

## What goes in the image vs what stays on git

| In the **rocket_linux image** (runtime) | On **git** (spec + SOURCES) |
|---|---|
| `packagegroup-rocket-linux`: systemd, GNU coreutils, wget, curl, ssh | All basic packages listed above |
| `hello-mcp`, `mcp-banner` built from git | `bitbake wget`, `bitbake bash`, … after fetch-sources |
| Bootstrap mode: glibc and unprefixed packages from OE recipes | Target replacements are selected as validated `git-*` recipes |

Build-time tools (gcc, autoconf, `*-native`) compile packages and are **not** installed on rocket_linux.

Recipe PNs match the spec Name (`acl`, `bash`, `wget`). Poky copies of those recipes are BBMASKed so there is one provider. `hello-mcp` is the “customer asked for a package we do not have” path. The image installs the runtime set (not busybox, not gcc/`*-native`). Specs still have to compile before `--packages` / `--image` succeed.

## Policy

| Allowed | Not allowed |
|---|---|
| GNU / kernel.org / busybox / OpenSSH tarballs | MCP CVS |
| CentOS Stream / EPEL / Fedora public dist-git | RHEL Customer Portal SRPMs |
| Packages you wrote (`hello-mcp`) | Calling the result “RHEL” |

Keep licenses. Ask compliance before pushing even public sources to **company** git.

## Your VM

| Item | Value |
|---|---|
| Poky | `/home/renuka/poky` |
| Release | kirkstone |
| Machine | `qemux86-64` (ppc64le: `--arch ppc64le`) |
