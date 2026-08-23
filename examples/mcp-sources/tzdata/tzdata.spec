# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: IANA (CentOS Stream tzdata)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: tzdata
Version: 2024b
Release: 1
Summary: Timezone data
License: Public Domain
Source0: tzdata2024b.tar.gz

%description
Timezone data

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n tzdata-2024b

%build
# timezone data; unpacked in %%prep

%install
install -d %{buildroot}/usr/share/zoneinfo
cp -a * %{buildroot}/usr/share/zoneinfo/ || true

%files
%defattr(-,root,root,-)
/*
