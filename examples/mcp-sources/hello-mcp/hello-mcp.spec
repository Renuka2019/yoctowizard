# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: local
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: hello-mcp
Version: 1.0
Release: 1
Summary: Demo package not in MCP — built from spec+SOURCES on git
License: MIT
Source0: hello-mcp.c
Source1: Makefile
Source2: LICENSE

%description
Demo package not in MCP — built from spec+SOURCES on git

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n hello-mcp-1.0

%build
make

%install
make install DESTDIR=%{buildroot} PREFIX=/usr

%files
%defattr(-,root,root,-)
/*
