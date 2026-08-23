# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream gzip)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: gzip
Version: 1.13
Release: 1
Summary: gzip compression
License: GPLv3+
Source0: gzip-1.13.tar.xz

%description
gzip compression

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n gzip-1.13

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
