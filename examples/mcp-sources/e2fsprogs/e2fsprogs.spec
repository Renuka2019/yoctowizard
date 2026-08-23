# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: kernel.org (CentOS Stream e2fsprogs)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: e2fsprogs
Version: 1.47.0
Release: 1
Summary: ext2/3/4 filesystem tools
License: GPLv2
Source0: e2fsprogs-1.47.0.tar.gz

%description
ext2/3/4 filesystem tools

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n e2fsprogs-1.47.0

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
