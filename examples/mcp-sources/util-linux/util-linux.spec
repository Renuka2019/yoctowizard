# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: kernel.org (CentOS Stream util-linux)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: util-linux
Version: 2.39.3
Release: 1
Summary: mount, lsblk, dmesg, more, …
License: GPLv2+
Source0: util-linux-2.39.3.tar.xz

%description
mount, lsblk, dmesg, more, …

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n util-linux-2.39.3

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
