# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: savannah (CentOS Stream acl)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: acl
Version: 2.3.1
Release: 1
Summary: Access control lists
License: LGPLv2+
Source0: acl-2.3.1.tar.xz

%description
Access control lists

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n acl-2.3.1

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
