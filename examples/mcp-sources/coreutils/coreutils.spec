# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream coreutils)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: coreutils
Version: 9.4
Release: 1
Summary: ls, cat, cp, mv, rm, chmod, …
License: GPLv3+
Source0: coreutils-9.4.tar.xz

%description
ls, cat, cp, mv, rm, chmod, …

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n coreutils-9.4

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
