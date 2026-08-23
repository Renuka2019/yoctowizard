# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: github shadow-maint (CentOS Stream shadow-utils)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: shadow
Version: 4.14.2
Release: 1
Summary: passwd, useradd, login
License: BSD
Source0: shadow-4.14.2.tar.xz

%description
passwd, useradd, login

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n shadow-4.14.2

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
