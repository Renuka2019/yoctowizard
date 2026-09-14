# Rocket Linux — Linux VM steps (current tree)

Do **not** overwrite `/home/renuka/rocket_linux` with a new `create`.
Do **not** run `--packages` or `--all`.

Work as user `renuka`. Poky stays at `/home/renuka/poky`.

---

## 0. One-time packages

```bash
sudo apt-get update
sudo apt-get install -y qemu-system-x86 qemu-utils
which qemu-system-x86_64
```

No OVMF. No `-enable-kvm` (KVM is not available inside VirtualBox).

---

## 1. Enter the existing project

```bash
cd /home/renuka/rocket_linux
export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8
ls meta-yoctowizard/recipes-core/images/rocket-linux.bb
ls meta-yoctowizard/recipes-kernel/linux/linux-rocket_5.14.bb
ls build/tmp/deploy/images/genericx86-64/rocket_linux.wic
```

If the `.wic` is missing, stop — this is the wrong folder.

---

## 2. BIOS kickstart (MBR, not EFI)

```bash
mkdir -p /home/renuka/rocket_linux/meta-yoctowizard/wic
cat > /home/renuka/rocket_linux/meta-yoctowizard/wic/rocket-bios.wks << 'EOF'
# Rocket Linux BIOS/MBR (SeaBIOS). Not EFI.
part /boot --source bootimg-pcbios --sourceparams="configfile=rocket-syslinux.cfg" --ondisk sda --label boot --active --align 1024
part / --source rootfs --ondisk sda --fstype=ext4 --label platform --align 1024 --use-uuid
part swap --ondisk sda --size 44 --label swap1 --fstype=swap
bootloader --ptable msdos --timeout=2 --append="root=LABEL=platform rootwait rootfstype=ext4 console=ttyS0,115200 console=tty0 vga=791"
EOF
```

---

## 3. Distro: BIOS, not grub-efi

Edit `meta-yoctowizard/conf/distro/rocket.conf`. Add if missing:

```text
EFI_PROVIDER = ""
WKS_FILE = "rocket-bios.wks"
APPEND:append = " quiet splash vga=791"
```

If this file has `require conf/distro/rocket-github-providers.inc` and that
include is **missing**, comment the require out or the parse will fail:

```bash
ls meta-yoctowizard/conf/distro/rocket-github-providers.inc \
   meta-rocket-github/conf/distro/rocket-github-providers.inc
```

---

## 4. Image recipe: BIOS disk + vmlinuz on the boot files list

Edit `meta-yoctowizard/recipes-core/images/rocket-linux.bb`.

Keep:

```text
IMAGE_INSTALL = "packagegroup-rocket-linux"
```

Add if missing:

```text
WKS_FILE = "rocket-bios.wks"
WKS_FILE_DEPENDS += "syslinux syslinux-native dosfstools-native mtools-native"
IMAGE_BOOT_FILES:append = " bzImage vmlinuz"
IMAGE_FEATURES += "package-management"
```

If `meta-rocket-github/recipes-core/images/rocket-linux.bbappend` contains:

```text
IMAGE_INSTALL = "packagegroup-rocket-github"
```

**delete or comment that line.** The demo image must stay `packagegroup-rocket-linux`.

---

## 5. Kernel: RHEL-style `vmlinuz`

Edit `meta-yoctowizard/recipes-kernel/linux/linux-rocket_5.14.bb`.

Keep `KERNEL_IMAGETYPE = "bzImage"` (x86 make target). Append:

```text
FILES:${KERNEL_PACKAGE_NAME}-image:append = " /${KERNEL_IMAGEDEST}/vmlinuz /${KERNEL_IMAGEDEST}/vmlinuz-${KERNEL_VERSION}"

do_install:append() {
    install -m 0644 ${D}/${KERNEL_IMAGEDEST}/${KERNEL_IMAGETYPE}-${KERNEL_VERSION} \
        ${D}/${KERNEL_IMAGEDEST}/vmlinuz-${KERNEL_VERSION}
    ln -sf vmlinuz-${KERNEL_VERSION} ${D}/${KERNEL_IMAGEDEST}/vmlinuz
}

do_deploy:append() {
    install -m 0644 ${DEPLOYDIR}/${KERNEL_IMAGETYPE} ${DEPLOYDIR}/vmlinuz
    install -m 0644 ${DEPLOYDIR}/${KERNEL_IMAGETYPE} ${DEPLOYDIR}/vmlinuz-${KERNEL_VERSION}
}
```

Append framebuffer options to `meta-yoctowizard/recipes-kernel/linux/files/defconfig-rocket.cfg`
(psplash needs a **built-in** `/dev/fb0`; modules load too late):

```text
CONFIG_FB=y
CONFIG_FB_VESA=y
CONFIG_FRAMEBUFFER_CONSOLE=y
CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y
CONFIG_VT=y
CONFIG_VT_CONSOLE=y
CONFIG_DRM=y
CONFIG_DRM_BOCHS=y
```

This **recompiles** the kernel (not just deploy).

### psplash: skip when there is no framebuffer

```bash
mkdir -p /home/renuka/rocket_linux/meta-yoctowizard/recipes-core/psplash/files
cat > /home/renuka/rocket_linux/meta-yoctowizard/recipes-core/psplash/files/fb.conf << 'EOF'
[Unit]
ConditionPathExists=/dev/fb0
EOF
```

Replace `meta-yoctowizard/recipes-core/psplash/psplash_%.bbappend` with:

```text
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI += "file://fb.conf"
SPLASH_IMAGES = "file://psplash-rocket.png;outsuffix=default"

do_install:append() {
    install -d ${D}${systemd_system_unitdir}/psplash-start.service.d
    install -m 0644 ${WORKDIR}/fb.conf \
        ${D}${systemd_system_unitdir}/psplash-start.service.d/fb.conf
}

FILES:${PN} += "${systemd_system_unitdir}/psplash-start.service.d"
```

Keep `psplash-rocket.png` in that `files/` directory.

---

## 6. Packagegroup: rpm/dnf + git acl/attr

Edit `meta-yoctowizard/recipes-core/packagegroups/packagegroup-rocket-linux.bb`.
In `RDEPENDS:${PN}` add if missing:

```text
    rpm \
    dnf \
    git-attr \
    git-acl \
```

Find the recipes:

```bash
find /home/renuka/rocket_linux -path '*recipes-fromgit/git-acl*' | head
find /home/renuka/rocket_linux -path '*recipes-fromgit/git-attr*' | head
```

- If those folders exist, continue.
- If they do **not** exist, copy `meta-rocket-github/recipes-fromgit/git-acl` and
  `git-attr` from Windows `output/rocket_linux` into this tree, then:

```bash
cd /home/renuka/rocket_linux/build
source /home/renuka/poky/oe-init-build-env /home/renuka/rocket_linux/build
bitbake-layers add-layer /home/renuka/rocket_linux/meta-rocket-github || true
```

Do **not** add `git-bash` / `git-coreutils` to the image.

---

## 7. Build (kernel deploy, then image)

```bash
cd /home/renuka/rocket_linux
export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8
chmod +x build-kirkstone.sh
bash ./build-kirkstone.sh --kernel
bash ./build-kirkstone.sh --image
```

`--kernel` rebuilds with VESA framebuffer (needed for splash) and writes `vmlinuz`.
`--image` adds rpm/dnf/git-acl and rebuilds the BIOS `.wic`.
This takes a while. Leave it running.

---

## 8. Check artifacts before QEMU

```bash
cd /home/renuka/rocket_linux
ls -l build/tmp/deploy/images/genericx86-64/vmlinuz
ls -l build/tmp/deploy/images/genericx86-64/rocket_linux.wic
grep bootimg-pcbios build/tmp/deploy/images/genericx86-64/*.wks
grep -E 'ptable|bootimg' build/tmp/deploy/images/genericx86-64/*.wks
```

You want `bootimg-pcbios` and `msdos`, **not** `bootimg-efi`.

---

## 9. Boot — skip SeaBIOS “Booting from Hard Disk...”

That line is firmware, not Linux. The current `.wic` is still **EFI**, or syslinux
is drawing on VGA while this terminal is serial. **Load the kernel yourself:**

```bash
cd /home/renuka/rocket_linux/build
export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8

K=tmp/deploy/images/genericx86-64/vmlinuz
[ -e "$K" ] || K=tmp/deploy/images/genericx86-64/bzImage

qemu-system-x86_64 -m 2048 -nographic -serial mon:stdio \
  -kernel "$K" \
  -append "root=/dev/sda2 rw rootfstype=ext4 console=ttyS0,115200n8" \
  -drive file=tmp/deploy/images/genericx86-64/rocket_linux.wic,format=raw,if=ide \
  -nic user,model=e1000
```

Wait for a `login:` prompt. `root`, empty password. Leave QEMU: **Ctrl+A**, then **X**.

Do **not** put `quiet splash` on this command — it hides kernel text on serial.

Check why SeaBIOS stopped (optional):

```bash
grep -E 'bootimg|ptable' /home/renuka/rocket_linux/build/tmp/deploy/images/genericx86-64/*.wks
```

`bootimg-efi` / `gpt` = old EFI disk. BIOS rebuild has not landed yet.

### Splash later (after BIOS `.wic` exists)

```bash
qemu-system-x86_64 -m 2048 -vga std -display gtk,gl=off \
  -serial mon:stdio \
  -drive file=tmp/deploy/images/genericx86-64/rocket_linux.wic,format=raw,if=ide \
  -nic user,model=e1000
```

---

## 10. Inside the guest (demo proof)

```bash
cat /etc/os-release
uname -r
ls -l /boot/vmlinuz /boot/vmlinuz-*
systemctl is-system-running
rpm -q bash coreutils wget rpm dnf git-acl git-attr
which bash wget rpm dnf
dnf --version
getfacl --version
getfattr --version
```

What to say:

- Distro is Rocket, kernel is linux-rocket 5.14, boot is BIOS, kernel file is `vmlinuz`.
- `rpm` / `dnf` are the package managers.
- **git-acl** and **git-attr** are CentOS spec+SOURCES from git.
- bash/coreutils/wget/systemd are OE recipes so the appliance boots.

---

## Do not run

```bash
bash ./build-kirkstone.sh --packages
bash ./build-kirkstone.sh --all
bitbake -c testimage rocket-linux
runqemu
```

Do not pass `-bios /usr/share/OVMF/...`.
Do not pass `-enable-kvm`.
