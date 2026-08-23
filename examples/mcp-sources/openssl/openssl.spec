# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: openssl.org (CentOS Stream openssl)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: openssl
Version: 3.0.15
Release: 1
Summary: TLS/crypto library
License: Apache-2.0
Source0: openssl-3.0.15.tar.gz

%description
TLS/crypto library

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n openssl-3.0.15

%build
./config --prefix=/usr
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
