# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream bash)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: bash
Version: 5.2.21
Release: 1
Summary: GNU Bourne-again shell
License: GPLv3+
Source0: bash-5.2.21.tar.gz

%description
GNU Bourne-again shell

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n bash-5.2.21

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
