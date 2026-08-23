# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream sed)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: sed
Version: 4.9
Release: 1
Summary: Stream editor
License: GPLv3+
Source0: sed-4.9.tar.xz

%description
Stream editor

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n sed-4.9

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
