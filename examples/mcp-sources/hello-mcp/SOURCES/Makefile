CC ?= gcc
CFLAGS ?= -O2 -Wall
PREFIX ?= /usr
BINDIR ?= $(PREFIX)/bin

.PHONY: all install clean

all: hello-mcp

hello-mcp: hello-mcp.c
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ hello-mcp.c

install: hello-mcp
	install -d $(DESTDIR)$(BINDIR)
	install -m 0755 hello-mcp $(DESTDIR)$(BINDIR)/hello-mcp

clean:
	rm -f hello-mcp
