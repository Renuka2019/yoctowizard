# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream grep)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: grep
Version: 3.11
Release: 1
Summary: Search text
License: GPLv3+
Source0: grep-3.11.tar.xz

%description
Search text

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n grep-3.11

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
