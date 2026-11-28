# push_swap tester

This tester is designed for the **2026 version of the 42 push_swap project**.

It runs your own `push_swap` and `checker` implementations through a series of tests, showing you which tests pass and which fail.

**Disclaimer:** This tester does not reflect the final evaluation and does not guarantee that your project will pass. It only tests the code you provide. You are still expected to understand your implementation thoroughly and be able to explain every part of it during the evaluation.

## Install & run

From the root of your push_swap project:

```bash
git clone https://github.com/SMOON1442/PushSwapTester.git
cd PushSwapTester
make
```

Needs `python3` (nothing else to install). The project is auto-detected
(`..` when the tester is cloned inside it).

## Rules

```bash
make m      # mandatory tests only (plain `make` does the same)
make b      # bonus tests only: builds your checker with `make bonus` and tests it
make a      # both: mandatory, then bonus
```

Options (work with `m`, `b` and `a`):

```bash
make a QUICK=1             # skip the slow memory-leak sections
make a VERBOSE=1           # show details of every check
make a SEED=42             # replay a specific random run
make a KEEP=1              # keep the built project (skip the final fclean)
make a REPO=path/to/project
make a CHECKER=./checker_linux
```

Optional: drop `checker_linux` / `checker_Mac` in this folder and it is
used to cross-check the built-in simulator.

When it finishes, the tester runs `make fclean` on your project, so you never
commit build files by accident (`KEEP=1` disables that). It tells you only if
your own `fclean` fails or leaves files behind.

## What is checked

**Mandatory (`m`)**: Norminette (if installed), Makefile rules / flags /
no relink / clean / fclean / re, error management, strategy flags, sorted
inputs, 3 and 5 numbers, `--bench` output and disorder formula,
100 / 50 / 500 numbers, memory leaks (valgrind, or AddressSanitizer if
valgrind is missing). Operation-count limits are enforced on `--complex`
only; the other strategies are checked for correct sorting.

**Bonus (`b`)**: `make bonus` (rule, no warnings, no relink, `*_bonus.[ch]`
naming, fclean removes `checker`), then the scale's checker sections:
error management, false tests (KO), right tests (OK, including
`push_swap | checker` on 3 / 5 / 100 / 500 numbers with every strategy),
a 300-case differential test against the built-in simulator (edge cases
such as `pa` on an empty stack), and memory leaks / crashes of the checker.

Not covered: README check, live-coding.
The bonus is only graded by evaluators when the mandatory part is perfect;
`make a` warns you when it is not.
