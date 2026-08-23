# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: greenwoodsoftware (CentOS Stream less)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: less
Version: 643
Release: 1
Summary: Pager
License: GPLv3+
Source0: less-643.tar.gz

%description
Pager

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n less-643

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
