# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: local
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: mcp-banner
Version: 1.0
Release: 1
Summary: Prints the customer image banner
License: MIT
BuildArch: noarch
Source0: mcp-banner.sh
Source1: LICENSE

%description
Prints the customer image banner

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n mcp-banner-1.0

%build
# nothing to compile

%install
install -D -m 0755 mcp-banner.sh %{buildroot}%{_bindir}/mcp-banner

%files
%defattr(-,root,root,-)
/*
