# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: busybox.net (Fedora/EPEL/CentOS also ship this)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: busybox
Version: 1.36.1
Release: 1
Summary: Single binary: shell, coreutils, vi, mount, ping
License: GPLv2
Source0: busybox-1.36.1.tar.bz2

%description
Single binary: shell, coreutils, vi, mount, ping

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n busybox-1.36.1

%build
make defconfig
make

%install
make install CONFIG_PREFIX=%{buildroot}

%files
%defattr(-,root,root,-)
/*
