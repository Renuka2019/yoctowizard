# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream readline)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: readline
Version: 8.2
Release: 1
Summary: Command-line editing
License: GPLv3+
Source0: readline-8.2.tar.gz

%description
Command-line editing

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n readline-8.2

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
