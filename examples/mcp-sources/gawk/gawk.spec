# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: GNU (CentOS Stream gawk)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: gawk
Version: 5.3.0
Release: 1
Summary: Pattern scanning and processing
License: GPLv3+
Source0: gawk-5.3.0.tar.xz

%description
Pattern scanning and processing

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n gawk-5.3.0

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
