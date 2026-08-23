# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream tar)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: tar
Version: 1.35
Release: 1
Summary: Tape archive
License: GPLv3+
Source0: tar-1.35.tar.xz

%description
Tape archive

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n tar-1.35

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
