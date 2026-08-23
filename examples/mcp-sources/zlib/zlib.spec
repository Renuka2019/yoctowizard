# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: zlib.net (CentOS Stream zlib)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: zlib
Version: 1.3.1
Release: 1
Summary: Compression library
License: Zlib
Source0: zlib-1.3.1.tar.gz

%description
Compression library

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n zlib-1.3.1

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
