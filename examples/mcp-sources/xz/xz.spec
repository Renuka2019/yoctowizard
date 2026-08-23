# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: tukaani (CentOS Stream xz)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: xz
Version: 5.4.6
Release: 1
Summary: xz compression
License: GPLv2+
Source0: xz-5.4.6.tar.gz

%description
xz compression

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n xz-5.4.6

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
