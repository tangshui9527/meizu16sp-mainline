CC ?= gcc
CFLAGS ?= -O2 -Wall -Wextra
LDFLAGS ?= -lm

all: m16sp-cam-snap

m16sp-cam-snap: m16sp-cam-snap.c
	$(CC) $(CFLAGS) -o $@ $< $(LDFLAGS)

clean:
	rm -f m16sp-cam-snap
