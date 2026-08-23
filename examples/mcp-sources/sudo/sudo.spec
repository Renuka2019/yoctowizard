# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: sudo.ws (EPEL/CentOS sudo)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: sudo
Version: 1.9.15p5
Release: 1
Summary: Run commands as root
License: ISC
Source0: sudo-1.9.15p5.tar.gz

%description
Run commands as root

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n sudo-1.9.15p5

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
