# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: SourceForge (CentOS Stream procps-ng)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: procps-ng
Version: 4.0.4
Release: 1
Summary: ps, top, kill, free
License: GPLv2+
Source0: procps-ng-4.0.4.tar.xz

%description
ps, top, kill, free

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n procps-ng-4.0.4

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
