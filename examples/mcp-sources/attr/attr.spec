# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: savannah (CentOS Stream attr)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: attr
Version: 2.5.1
Release: 1
Summary: Extended filesystem attributes
License: LGPLv2+
Source0: attr-2.5.1.tar.gz

%description
Extended filesystem attributes

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n attr-2.5.1

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
