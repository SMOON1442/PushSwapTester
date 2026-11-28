# push_swap tester - just run `make`
#
#   make m                  mandatory tests only (this is what plain `make` does)
#   make b                  bonus tests only (builds and tests your `checker`)
#   make a                  both: mandatory, then bonus
#
# Options (work with m, b and a):
#   make a QUICK=1          skip the (slow) memory-leak sections
#   make a VERBOSE=1        show details of every check
#   make a SEED=42          replay a specific random run
#   make a KEEP=1           keep the built project (skip the final `make fclean`)
#   make a REPO=path/to/proj    test a specific project folder
#   make a CHECKER=./checker_linux
#
# Shortcuts kept from before: `make quick` (= make m QUICK=1), `make verbose` (= make m VERBOSE=1)
#
# Keep this folder SEPARATE from the project root (don't copy these files into
# the project, they would clash with its Makefile). Auto-detected layouts:
#   ./push_swap/   (project cloned inside the tester folder)
#   ../            (tester folder placed inside the project)
#   ../push_swap/  (tester and project side by side)
#
# Put checker_linux / checker_Mac next to this Makefile (or in the project)
# and it is used automatically to cross-check the results.

REPO    ?= $(patsubst %/Makefile,%,$(firstword $(wildcard push_swap/Makefile ../Makefile ../push_swap/Makefile)))
PYTHON  ?= python3
SEED    ?=
CHECKER ?=
KEEP    ?=
QUICK   ?=
VERBOSE ?=

ARGS = $(REPO) $(if $(SEED),--seed $(SEED)) $(if $(CHECKER),--checker $(CHECKER)) \
       $(if $(KEEP),--keep) $(if $(QUICK),--no-memory) $(if $(VERBOSE),-v)
TESTER = $(PYTHON) push_swap_tester.py

all: m

m:
	@$(TESTER) $(ARGS) --mode m

b:
	@$(TESTER) $(ARGS) --mode b

a:
	@$(TESTER) $(ARGS) --mode a

quick:
	@$(TESTER) $(ARGS) --mode m --no-memory

verbose:
	@$(TESTER) $(ARGS) --mode m -v

.PHONY: all m b a quick verbose
