# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream ncurses)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: ncurses
Version: 6.4
Release: 1
Summary: Terminal UI library
License: MIT
Source0: ncurses-6.4.tar.gz

%description
Terminal UI library

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n ncurses-6.4

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
