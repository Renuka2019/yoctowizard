# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream wget)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: wget
Version: 1.21.4
Release: 1
Summary: Non-interactive download
License: GPLv3+
Source0: wget-1.21.4.tar.gz

%description
Non-interactive download

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n wget-1.21.4

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
