# Public-source spec (not MCP CVS, not RHEL portal).
# Origin: OpenBSD (CentOS Stream openssh)
# YoctoWizard reads this + SOURCES/ and generates a .bb recipe.
# The mcp-mock Makefile is not used.

Name: openssh
Version: 9.6p1
Release: 1
Summary: ssh, sshd, scp
License: BSD
Source0: openssh-9.6p1.tar.gz

%description
ssh, sshd, scp

This package lives on git as spec + SOURCES. Yocto is the builder.

%prep
%setup -q -n openssh-9.6p1

%build
%configure
make

%install
make install DESTDIR=%{buildroot}

%files
%defattr(-,root,root,-)
/*
