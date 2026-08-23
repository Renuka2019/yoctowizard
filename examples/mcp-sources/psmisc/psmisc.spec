# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: SourceForge (CentOS Stream psmisc)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: psmisc
Version: 23.6
Release: 1
Summary: killall, pstree, fuser
License: GPLv2+
Source0: psmisc-23.6.tar.xz

%description
killall, pstree, fuser

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n psmisc-23.6

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
