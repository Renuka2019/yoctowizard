# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: github iputils (CentOS Stream iputils)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: iputils
Version: 20240117
Release: 1
Summary: ping, traceroute helpers
License: BSD and GPLv2
Source0: iputils-20240117.tar.gz

%description
ping, traceroute helpers

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n iputils-20240117

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
