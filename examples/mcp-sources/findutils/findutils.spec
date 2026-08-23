# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream findutils)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: findutils
Version: 4.9.0
Release: 1
Summary: find, xargs
License: GPLv3+
Source0: findutils-4.9.0.tar.xz

%description
find, xargs

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n findutils-4.9.0

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
