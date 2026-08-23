# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream which)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: which
Version: 2.21
Release: 1
Summary: Locate a command
License: GPLv3+
Source0: which-2.21.tar.gz

%description
Locate a command

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n which-2.21

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
