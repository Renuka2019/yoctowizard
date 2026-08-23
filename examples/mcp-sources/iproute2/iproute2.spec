# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: kernel.org (CentOS Stream iproute)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: iproute2
Version: 6.6.0
Release: 1
Summary: ip, ss, tc
License: GPLv2
Source0: iproute2-6.6.0.tar.xz

%description
ip, ss, tc

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n iproute2-6.6.0

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
