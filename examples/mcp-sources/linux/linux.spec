# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: kernel.org (same series as RHEL 9 / CentOS Stream 9)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: linux
Version: 5.14
Release: 1
Summary: Linux kernel 5.14 (vanilla)
License: GPLv2
Source0: linux-5.14.tar.xz

%description
Linux kernel 5.14 (vanilla)

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n linux-5.14

%build
make x86_64_defconfig
make

%install
# kernel image installed by Yocto kernel class

%files
%defattr(-,root,root,-)
/*
