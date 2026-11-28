#!/usr/bin/env python3
"""
push_swap_tester.py -- automated version of the 42 push_swap evaluation scale
(mandatory and bonus; no live-coding, no README check;
operation-count limits are enforced on --complex only).

Usage:
    python3 push_swap_tester.py [REPO_DIR] [options]

Options:
    --checker PATH   path to the official checker_linux / checker_Mac (optional;
                     results are cross-checked with the built-in simulator)
    --mode m|b|a     m = mandatory tests (default), b = bonus (checker) only,
                     a = both
    --no-make        don't run the Makefile section (use the existing binary;
                     implies --keep)
    --keep           don't run `make fclean` on the project when finished
    --no-memory      skip the memory-leak section
    --seed N         random seed (default: random, printed so a run can be replayed)
    -v               verbose: show failing commands / outputs

Only the Python standard library is needed.
"""

import argparse
import itertools
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

# --------------------------------------------------------------------------- #
#  pretty printing
# --------------------------------------------------------------------------- #
USE_COLOR = sys.stdout.isatty()


def c(code, s):
    return f"\033[{code}m{s}\033[0m" if USE_COLOR else s


GREEN = lambda s: c("32", s)
RED = lambda s: c("31", s)
YELLOW = lambda s: c("33", s)
CYAN = lambda s: c("36", s)
BOLD = lambda s: c("1", s)
DIM = lambda s: c("2", s)

VERBOSE = False
SECTIONS = []          # (name, status, detail)
PART = {"v": "m"}      # which part is running: m = mandatory, b = bonus
CURRENT = None


class Section:
    """A scale section: collects checks, then decides PASS / FAIL by a rule."""

    def __init__(self, name, need=None, total=None, graded=True, note=""):
        self.name = name
        self.need = need          # minimum number of OK checks (None = all)
        self.graded = graded
        self.checks = []          # (ok, label, detail)
        self.note = note
        self.skipped = False
        self.warnings = 0
        self.part = PART["v"]

    def check(self, ok, label, detail=""):
        self.checks.append((ok, label, detail))
        mark = GREEN("  [OK]  ") if ok else RED(" [FAIL] ")
        print(f"{mark} {label}")
        if detail and (not ok or VERBOSE):
            for line in str(detail).splitlines()[:8]:
                print(DIM(f"          {line}"))
        return ok

    def warn(self, label, detail=""):
        """Non-graded finding (stress cases beyond the scale)."""
        self.warnings += 1
        print(YELLOW(f"  [WARN] {label}"))
        if detail:
            for line in str(detail).splitlines()[:6]:
                print(DIM(f"          {line}"))

    def info(self, msg):
        print(CYAN(f"  [i]    {msg}"))

    def skip(self, label, why):
        print(YELLOW(f"  [SKIP] {label} ({why})"))

    def result(self):
        oks = sum(1 for ok, _, _ in self.checks if ok)
        n = len(self.checks)
        need = self.need if self.need is not None else n
        passed = n > 0 and oks >= need
        return passed, oks, n, need


def section(name, **kw):
    global CURRENT
    print()
    print(BOLD(f"=== {name} ==="))
    if kw.get("note"):
        print(DIM(f"    {kw['note']}"))
    CURRENT = Section(name, **kw)
    SECTIONS.append(CURRENT)
    return CURRENT


# --------------------------------------------------------------------------- #
#  running the program
# --------------------------------------------------------------------------- #
class Run:
    def __init__(self, out, err, rc, timeout=False):
        self.out, self.err, self.rc, self.timeout = out, err, rc, timeout

    @property
    def crashed(self):
        return self.timeout or self.rc < 0 or self.rc in (139, 134, 136)

    @property
    def ops(self):
        return self.out.split("\n")[:-1] if self.out.endswith("\n") else self.out.split("\n") if self.out else []


def run(cmd, args, timeout=30, stdin=None):
    try:
        p = subprocess.run([cmd] + list(args), input=stdin, capture_output=True,
                           text=True, timeout=timeout)
        return Run(p.stdout, p.stderr, p.returncode)
    except subprocess.TimeoutExpired:
        return Run("", "", -999, timeout=True)
    except Exception as e:  # noqa
        return Run("", str(e), -998)


# --------------------------------------------------------------------------- #
#  push_swap instruction simulator (independent checker)
# --------------------------------------------------------------------------- #
VALID_OPS = {"sa", "sb", "ss", "pa", "pb", "ra", "rb", "rr", "rra", "rrb", "rrr"}


def simulate(numbers, ops):
    """returns (ok, reason). ok = valid instructions AND stack a sorted, b empty."""
    a, b = list(numbers), []
    for op in ops:
        if op not in VALID_OPS:
            return False, f"invalid instruction {op!r}"
        if op in ("sa", "ss") and len(a) > 1:
            a[0], a[1] = a[1], a[0]
        if op in ("sb", "ss") and len(b) > 1:
            b[0], b[1] = b[1], b[0]
        if op == "pa" and b:
            a.insert(0, b.pop(0))
        if op == "pb" and a:
            b.insert(0, a.pop(0))
        if op in ("ra", "rr") and len(a) > 1:
            a.append(a.pop(0))
        if op in ("rb", "rr") and len(b) > 1:
            b.append(b.pop(0))
        if op in ("rra", "rrr") and len(a) > 1:
            a.insert(0, a.pop())
        if op in ("rrb", "rrr") and len(b) > 1:
            b.insert(0, b.pop())
    if b:
        return False, "stack b not empty at the end"
    if a != sorted(numbers):
        return False, "stack a not sorted"
    return True, ""


class Ctx:
    ps = None            # push_swap path
    checker = None       # official checker path (optional)
    repo = None
    mychecker = None     # the student's own bonus checker (<repo>/checker)


def sort_and_verify(args, extra_flags=(), want_checker=True):
    """Runs push_swap, validates the result. Returns (ok, nops, detail)."""
    nums = [int(x) for x in args]
    r = run(Ctx.ps, list(extra_flags) + [str(x) for x in args])
    if r.crashed:
        return False, 0, f"crash/timeout rc={r.rc}"
    if r.rc != 0:
        return False, 0, f"non-zero exit {r.rc}, stderr={r.err.strip()!r}"
    ops = r.ops
    ok, why = simulate(nums, ops)
    detail = why
    if Ctx.checker and want_checker and len(ops) < 200000:
        cr = run(Ctx.checker, [str(x) for x in args], stdin=r.out)
        verdict = (cr.out + cr.err).strip()
        if ok and verdict != "OK":
            ok, detail = False, f"official checker says {verdict!r}"
        elif not ok and verdict == "OK":
            detail = f"{why} (simulator) but official checker says OK"
    return ok, len(ops), detail


def rand_list(n, hi):
    return random.sample(range(1, hi + 1), n)


# --------------------------------------------------------------------------- #
#  sections
# --------------------------------------------------------------------------- #
def sec_norminette(scope="m"):
    label = {"m": "(bonus files ignored)", "b": "(bonus files only)", "a": "(all files)"}[scope]
    s = section("Norminette", note=label)
    nm = shutil.which("norminette")
    if not nm:
        s.skip("norminette", "not installed on this machine - run it manually on the 42 computer")
        s.skipped = True
        return
    r = run(nm, [Ctx.repo], timeout=120)
    files, cur = {}, None
    for l in (r.out + r.err).splitlines():
        m = re.match(r"^(\S.*?):\s+(OK!|Error!)\s*$", l)
        if m:
            cur = m.group(1)
            files[cur] = [] if m.group(2) == "Error!" else None
        elif cur and files.get(cur) is not None and l.strip():
            files[cur].append(l.strip())
    isb = lambda f: "bonus" in f.lower()
    bad = {f: v for f, v in files.items() if v is not None
           and (scope == "a" or (scope == "m" and not isb(f)) or (scope == "b" and isb(f)))}
    detail = "\n".join(f"{f}: {v[0] if v else 'Error!'}" for f, v in list(bad.items())[:8])
    s.check(not bad, f"norminette reports no errors {label}", detail)


def sec_make():
    s = section("Compilation / Makefile")
    mk = os.path.join(Ctx.repo, "Makefile")
    if not os.path.isfile(mk):
        s.check(False, "Makefile present")
        return
    text = open(mk, errors="replace").read()
    s.check(True, "Makefile present")
    for rule in ("NAME", "all", "clean", "fclean", "re"):
        pat = rf"^{rule}\s*[:=]" if rule == "NAME" else rf"^{rule}\s*:"
        s.check(bool(re.search(pat, text, re.M)), f"rule {rule}")
    s.check(all(f in text for f in ("-Wall", "-Wextra", "-Werror")), "flags -Wall -Wextra -Werror")

    def mk_(*a):
        return run("make", ["-C", Ctx.repo, *a], timeout=300)

    mk_("fclean")
    r = mk_()
    s.check(r.rc == 0 and os.path.isfile(Ctx.ps), "`make` builds the push_swap executable",
            (r.out + r.err)[-600:])
    warn = re.search(r"(warning|error):", r.out + r.err, re.I)
    s.check(not warn, "no warnings/errors during compilation", (r.out + r.err)[-600:])
    r2 = mk_()
    relink = re.search(r"\b(cc|gcc|clang|ar)\b", r2.out)
    s.check(not relink, "`make` a second time does not relink", r2.out[-400:])
    mk_("clean")
    s.check(os.path.isfile(Ctx.ps), "`make clean` keeps the executable")
    objs = [f for d, _, fs in os.walk(Ctx.repo) if ".git" not in d and "bonus" not in d
            for f in fs if f.endswith(".o")]
    s.check(not objs, "`make clean` removes object files", ", ".join(objs[:6]))
    mk_("fclean")
    s.check(not os.path.exists(Ctx.ps), "`make fclean` removes the executable")
    r = mk_("re")
    s.check(r.rc == 0 and os.path.isfile(Ctx.ps), "`make re` rebuilds the executable")


def sec_errors():
    s = section("Error management", need=3, note="(at least 3/4 required)")
    r = run(Ctx.ps, ["1", "a", "3"])
    s.check(r.err == "Error\n" and r.out == "" and not r.crashed, "non-numeric parameter -> 'Error\\n' on stderr",
            f"stdout={r.out!r} stderr={r.err!r} rc={r.rc}")
    r = run(Ctx.ps, ["3", "1", "2", "3"])
    s.check(r.err == "Error\n" and r.out == "" and not r.crashed, "duplicate -> 'Error\\n' on stderr",
            f"stdout={r.out!r} stderr={r.err!r} rc={r.rc}")
    r = run(Ctx.ps, ["1", "2", "2147483648"])
    s.check(r.err == "Error\n" and r.out == "" and not r.crashed, "number > MAXINT -> 'Error\\n' on stderr",
            f"stdout={r.out!r} stderr={r.err!r} rc={r.rc}")
    r = run(Ctx.ps, [])
    s.check(r.err == "" and r.out == "" and not r.crashed, "no parameters -> prints nothing",
            f"stdout={r.out!r} stderr={r.err!r} rc={r.rc}")
    # extra robustness (informational, not part of the 3/4 rule)
    extras = [(["-2147483649"], "< MININT"), ([""], "empty string"), (["1", "+"], "lone '+'"),
              (["--simple", "1", "x"], "flag + garbage"), (["1", "2", "1a"], "'1a'"),
              (["--bogus", "1", "2"], "unknown flag"), (["99999999999999999999"], "huge number")]
    bad = []
    for a, lbl in extras:
        r = run(Ctx.ps, a)
        if r.crashed or r.out != "" or r.err != "Error\n":
            bad.append(f"{lbl}: out={r.out!r} err={r.err!r} rc={r.rc}")
    s.info("extra edge cases (not graded): " + ("all handled" if not bad else f"{len(bad)} to review"))
    for b in bad:
        print(DIM(f"          {b}"))
    for a, lbl in [(["-2147483648", "5"], "INT_MIN (-2147483648) is a valid int"),
                   (["2147483647", "5"], "INT_MAX (2147483647) is a valid int"),
                   (["+3", "02", "1"], "'+3 02 1' (sign / leading zero)"),
                   (["-0", "1"], "'-0' (valid zero)")]:
        nums = [int(x) for x in a]
        r = run(Ctx.ps, a)
        good = not r.crashed and r.rc == 0 and simulate(nums, r.ops)[0]
        if good:
            s.info(f"valid input accepted: {lbl}")
        else:
            s.warn(f"valid input REJECTED / not sorted: {lbl}  (stderr={r.err.strip()!r})",
                   "An evaluator may try INT_MIN / INT_MAX - worth fixing.")


def sec_strategy_flags():
    s = section("Strategy selection - basic tests", need=3, note="(at least 3/5 required)")
    for f in ("--simple", "--medium", "--complex", "--adaptive"):
        ok, n, d = sort_and_verify(["5", "4", "3", "2", "1"], [f])
        s.check(ok, f"./push_swap {f} 5 4 3 2 1  ({n} ops)", d)
    # default == adaptive
    a = run(Ctx.ps, ["--adaptive", "5", "4", "3", "2", "1"])
    d = run(Ctx.ps, ["5", "4", "3", "2", "1"])
    same = a.out == d.out and not d.crashed
    # stronger: compare on a larger input too
    big = [str(x) for x in rand_list(100, 500)]
    a2, d2 = run(Ctx.ps, ["--adaptive"] + big), run(Ctx.ps, big)
    s.check(same and a2.out == d2.out, "no flag defaults to --adaptive behaviour (same output)")


def sec_identity():
    s = section("Identity test - already sorted inputs", need=3, note="(at least 3/4 required)")
    for args in (["42"], ["2", "3"], ["0", "1", "2", "3"], [str(i) for i in range(10)]):
        r = run(Ctx.ps, args)
        s.check(r.out == "" and not r.crashed and r.rc == 0, f"./push_swap {' '.join(args)}  -> no output",
                f"output={r.out[:80]!r} rc={r.rc}")
    for f in ("--simple", "--medium", "--complex"):
        r = run(Ctx.ps, [f] + [str(i) for i in range(10)])
        if r.out != "":
            s.info(f"{f} on sorted input outputs {len(r.ops)} ops (should be 0)")


def sec_three():
    s = section("Small inputs (3 numbers)", note="(op limit checked on --complex only: <=3 good, <=5 acceptable)")
    worst = 0
    for p in itertools.permutations([0, 1, 2]):
        args = [str(x) for x in p]
        ok, n, d = sort_and_verify(args, ["--complex"])
        worst = max(worst, n)
        s.check(ok and n <= 5, f"--complex {' '.join(args)}  -> {n} ops" + ("" if n <= 3 else " (acceptable)"),
                d or f"{n} ops > 5")
    s.info(f"worst case with --complex: {worst} ops  ({'good' if worst <= 3 else 'acceptable' if worst <= 5 else 'too many'})")
    for f in ("--simple", "--medium", "--adaptive", None):
        for arg in ("2 1 0", "0 2 1", "1 0 2"):
            ok, n, d = sort_and_verify(arg.split(), [f] if f else [])
            s.check(ok, f"{f or '(default)'} {arg} sorts correctly ({n} ops, not limited)", d)


def sec_five():
    s = section("Medium inputs (5 numbers)", note="(op limit checked on --complex only: <=12 good, <=15 acceptable)")
    for arg in ("1 5 2 4 3", "5 1 4 2 3", "3 5 1 4 2"):
        ok, n, d = sort_and_verify(arg.split(), ["--complex"])
        s.check(ok and n <= 15, f"--complex {arg} -> {n} ops" + (" (good)" if n <= 12 else " (acceptable)" if n <= 15 else ""),
                d or f"{n} ops > 15")
    worst, tot, bad = 0, 0, []
    for p in itertools.permutations([1, 2, 3, 4, 5]):
        ok, n, d = sort_and_verify([str(x) for x in p], ["--complex"], want_checker=False)
        worst = max(worst, n)
        tot += n
        if not ok:
            s.check(False, f"--complex permutation {p} sorted correctly", d)
        elif n > 15:
            bad.append(f"{p}: {n} ops")
    msg = f"--complex on all 120 permutations of 5 (stricter than the scale): worst {worst} ops, avg {tot / 120:.1f}"
    if bad:
        s.warn(f"{len(bad)}/120 permutations need more than 15 ops - {msg}", "\n".join(bad[:5]))
    else:
        s.info(msg + " - all <= 15")
    for f in ("--simple", "--medium", "--adaptive", None):
        for arg in ("1 5 2 4 3", "5 1 4 2 3", "3 5 1 4 2"):
            ok, n, d = sort_and_verify(arg.split(), [f] if f else [])
            s.check(ok, f"{f or '(default)'} {arg} sorts correctly ({n} ops, not limited)", d)


def parse_bench(err):
    return err


def sec_bench():
    s = section("Benchmark mode and disorder", graded=False,
                note="(not a failing requirement, but should be implemented)")
    r = run(Ctx.ps, ["--bench", "--simple", "5", "4", "3", "2", "1"])
    ok, why = simulate([5, 4, 3, 2, 1], r.ops)
    s.check(ok and not r.crashed, "--bench --simple 5 4 3 2 1: sorting instructions still on stdout", why)
    err = r.err
    low = err.lower()
    has_dis = "disorder" in low and re.search(r"\d+(\.\d+)?\s*%", err) is not None
    s.check(has_dis, "bench (stderr) shows disorder percentage", err)
    s.check("simple" in low and re.search(r"o\(", low) is not None, "bench shows strategy name and complexity class", err)
    m = re.search(r"total[_ ]?ops?\D*(\d+)", low)
    s.check(bool(m) and int(m.group(1)) == len(r.ops), f"bench shows correct total operations ({len(r.ops)})", err)
    names = ["sa", "sb", "ss", "pa", "pb", "ra", "rb", "rr", "rra", "rrb", "rrr"]
    counts = {n: len([o for o in r.ops if o == n]) for n in names}
    found = True
    for n, v in counts.items():
        mm = re.search(rf"(?<![a-z]){n}\s*:?\s*(\d+)", low)
        if not mm or int(mm.group(1)) != v:
            found = False
    s.check(found, "bench shows per-operation counts and they match stdout", f"expected {counts}\n{err}")
    s.check("bench" not in r.out.lower() and "disorder" not in r.out.lower(), "bench output not mixed into stdout")

    def disorder_of(args):
        rr = run(Ctx.ps, ["--bench"] + [str(x) for x in args])
        mm = re.search(r"disorder\D*?(\d+(?:\.\d+)?)\s*%", rr.err, re.I)
        return float(mm.group(1)) if mm else None

    d0 = disorder_of([1, 2, 3, 4, 5])
    d1 = disorder_of([5, 4, 3, 2, 1])
    s.check(d0 is not None and d0 < 1.0, f"disorder of sorted input ~0.00%  (got {d0})")
    s.check(d1 is not None and d1 > 99.0, f"disorder of reversed input ~100.00%  (got {d1})")
    def expected(args):
        n = len(args)
        inv = sum(1 for i in range(n) for j in range(i + 1, n) if args[i] > args[j])
        return 100.0 * inv / (n * (n - 1) / 2)

    bad = []
    cases = [[2, 1, 3, 4, 5], [1, 2, 3, 5, 4], [3, 1, 2], [2, 1], rand_list(10, 50), rand_list(50, 200)]
    for args in cases:
        got, exp = disorder_of(args), expected(args)
        if got is None or abs(got - exp) > 0.01:
            bad.append(f"{args if len(args) < 8 else str(len(args)) + ' random numbers'}: got {got}%, expected {exp:.2f}%")
    s.check(not bad, "disorder = inversions / total pairs (subject formula) on 6 inputs", "\n".join(bad))
    s.info("default (no flag) strategy shown by bench on 50 random numbers: " +
           (run(Ctx.ps, ["--bench"] + [str(x) for x in rand_list(50, 200)]).err.splitlines() or ["", ""])[1])
    for flags in (["--simple", "--bench"], ["--bench", "--complex"]):
        r = run(Ctx.ps, flags + ["3", "2", "1"])
        s.check("[bench]" in r.err or "disorder" in r.err.lower(), f"flags in any order work: {' '.join(flags)} 3 2 1")


def tier(n, excellent, good, ok):
    return "excellent" if n < excellent else "good" if n < good else "pass" if n < ok else "FAIL"


def sec_large(n, hi, runs, excellent, good, limit, flags=()):
    title = f"{'Large' if n == 100 else 'Very large'} inputs ({n} numbers)"
    s = section(title, note=f"(op limit checked on --complex only: <{limit} pass, <{good} good, <{excellent} excellent)")
    for i in range(runs):
        args = rand_list(n, hi)
        ok, cnt, d = sort_and_verify([str(x) for x in args], flags)
        s.check(ok and cnt < limit, f"run {i + 1}: --complex, {n} random numbers -> {cnt} ops [{tier(cnt, excellent, good, limit)}]",
                d or f"{cnt} ops >= {limit}")
        for f in ("--medium", "--adaptive") + (("--simple",) if n == 100 else ()):
            ok2, c2, d2 = sort_and_verify([str(x) for x in args], [f], want_checker=False)
            s.check(ok2, f"run {i + 1}: {f} sorts correctly ({c2} ops, not limited)", d2)
    # extra stress shapes (beyond the scale -> warnings, not failures)
    shapes = [("reversed", list(range(n, 0, -1)))]
    alm = list(range(1, n + 1)); alm[0], alm[-1] = alm[-1], alm[0]
    shapes.append(("sorted but first/last swapped", alm))
    shapes.append(("with negative numbers", [x - n // 2 for x in rand_list(n, hi)]))
    ext = random.sample(range(-2147483647, 2147483647), n - 2) + [-2147483648, 2147483647]
    shapes.append(("with INT_MIN/INT_MAX", ext))
    for lbl, args in shapes:
        ok, cnt, d = sort_and_verify([str(x) for x in args], flags)
        if not ok:
            s.warn(f"[extra] {lbl}: {d}")
        elif cnt >= limit:
            s.warn(f"[extra] {lbl}: sorted but {cnt} ops (>= {limit})")
        else:
            s.info(f"[extra] {lbl}: {cnt} ops [{tier(cnt, excellent, good, limit)}]")


def sec_strategies_50():
    s = section("Strategy flags testing (50 numbers)", need=None,
                note="(correctness only; op counts are informational)")
    args = [str(x) for x in rand_list(50, 200)]
    res = {}
    for f in ("--simple", "--medium", "--complex", "--adaptive", None):
        flags = [f] if f else []
        ok, n, d = sort_and_verify(args, flags)
        res[f] = n
        s.check(ok, f"{f or '(no flag)'}: sorted correctly with {n} ops", d)
    s.info(f"--complex ({res['--complex']}) vs --simple ({res['--simple']}) ops - informational, not limited")
    s.check(res["--adaptive"] == res[None], "adaptive == default")
    print(CYAN("  [i]    summary on 100 and 500 numbers (info only):"))
    for n, hi in ((100, 500), (500, 1000)):
        a = [str(x) for x in rand_list(n, hi)]
        row = []
        for f in ("--simple", "--medium", "--complex", "--adaptive"):
            ok, cnt, d = sort_and_verify(a, [f], want_checker=False)
            row.append(f"{f[2:]}={cnt}{'' if ok else '(KO)'}")
        print(CYAN(f"           n={n}: " + "  ".join(row)))


def mk(*a):
    return run("make", ["-C", Ctx.repo, *a], timeout=300)


def instrumented_build(s, tmp, target):
    """Copy the project to tmp and build it with valgrind-friendly flags or ASan.
    Returns (dst, wrap) where wrap(binary_name, args, stdin) runs the instrumented binary."""
    dst = os.path.join(tmp, "repo")
    here = os.path.dirname(os.path.abspath(__file__))

    def _ignore(d, names):  # skip .git and this tester folder when it lives inside the project
        return [n for n in names if n == ".git" or os.path.abspath(os.path.join(d, n)) == here]
    shutil.copytree(Ctx.repo, dst, ignore=_ignore)
    vg = shutil.which("valgrind")
    subprocess.run(["make", "-C", dst, "fclean"], capture_output=True)
    # override CC (not CFLAGS): CFLAGS on the command line would also override
    # the project's sub-Makefiles (e.g. ft_printf) and break their -I flags
    if vg:
        s.info("using valgrind")
        cc = "cc -g"
    else:
        s.info("valgrind not found -> building a copy with AddressSanitizer/LeakSanitizer")
        cc = "cc -fsanitize=address,undefined -fno-omit-frame-pointer -g"
        canary = os.path.join(tmp, "leak.c")
        open(canary, "w").write("#include <stdlib.h>\nint main(void){volatile char *p=malloc(10);p=0;return 0;}\n")
        subprocess.run(["cc", "-fsanitize=address", "-g", canary, "-o", canary[:-2]], capture_output=True)
        if "LeakSanitizer" not in run(canary[:-2], []).err:
            s.warn("LeakSanitizer does not work in this environment (canary leak not detected) - "
                   "use valgrind/leaks manually")
        os.environ["ASAN_OPTIONS"] = "detect_leaks=1"
    r = subprocess.run(["make", "-C", dst, f"CC={cc}"] + ([target] if target else []),
                       capture_output=True, text=True)

    def wrap(binary, args, stdin=None):
        path = os.path.join(dst, binary)
        if vg:
            return run(vg, ["--leak-check=full", "--error-exitcode=42", "-q", path] + args, timeout=300, stdin=stdin)
        return run(path, args, timeout=300, stdin=stdin)
    return dst, wrap, r


def mem_bad(r):
    return r.crashed or r.rc == 42 or "LeakSanitizer" in r.err or "AddressSanitizer" in r.err \
        or "runtime error" in r.err or "definitely lost" in r.err


def sec_memory():
    s = section("Memory leaks / crashes", note="(any leak or crash -> final grade 0)")
    tmp = tempfile.mkdtemp(prefix="ps_asan_")
    try:
        dst, wrap, r = instrumented_build(s, tmp, "")
        if not os.path.isfile(os.path.join(dst, "push_swap")):
            s.check(False, "could build an instrumented copy", (r.stdout + r.stderr)[-500:])
            return
        cases = [
            ("no arguments", []),
            ("non-numeric", ["1", "a"]),
            ("duplicate", ["1", "2", "1"]),
            ("overflow", ["2147483648"]),
            ("1 number", ["1"]),
            ("sorted", ["1", "2", "3"]),
            ("quoted arg", ["3 2 1"]),
            ("flag only", ["--simple"]),
            ("error after valid values", ["3", "2", "1", "x"]),
        ]
        for f in ("--simple", "--medium", "--complex", "--adaptive", "--bench"):
            cases.append((f"{f} 5 numbers", [f] + [str(x) for x in rand_list(5, 20)]))
            cases.append((f"{f} 100 numbers", [f] + [str(x) for x in rand_list(100, 300)]))
        cases.append(("default 500 numbers", [str(x) for x in rand_list(500, 1000)]))
        for lbl, args in cases:
            r = wrap("push_swap", args)
            s.check(not mem_bad(r), f"no leak/crash: {lbl}", r.err[:700])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------- #
#  BONUS: the checker
# --------------------------------------------------------------------------- #
OPS_LIST = ["sa", "sb", "ss", "pa", "pb", "ra", "rb", "rr", "rra", "rrb", "rrr"]


def chk(args, stdin=""):
    return run(Ctx.mychecker, [str(x) for x in args], stdin=stdin, timeout=60)


def ops_text(ops):
    return "\n".join(ops) + "\n" if ops else ""


def is_err(r):
    return r.err == "Error\n" and r.out == "" and not r.crashed


def is_verdict(r, v):
    return r.out == v + "\n" and r.err == "" and not r.crashed


def show(r):
    return f"stdout={r.out!r} stderr={r.err!r} rc={r.rc}" + (" (timeout)" if r.timeout else "")


def solve_ops(nums):
    """Independent solver (selection sort) used to build valid sorting instructions."""
    a, ops = list(nums), []
    for _ in range(len(nums)):
        i = a.index(min(a))
        if i <= len(a) // 2:
            ops += ["ra"] * i
            a = a[i:] + a[:i]
        else:
            k = len(a) - i
            ops += ["rra"] * k
            a = a[-k:] + a[:-k]
        ops.append("pb")
        a.pop(0)
    return ops + ["pa"] * len(nums)


def random_ko_case():
    while True:
        n = random.randint(3, 10)
        nums = random.sample(range(-20, 40), n)
        ops = [random.choice(OPS_LIST) for _ in range(random.randint(1, 10))]
        if not simulate(nums, ops)[0]:
            return nums, ops


def stops_alone(cmd, args, wait=3):
    """Runs cmd with stdin left OPEN: a checker without arguments must stop by itself."""
    p = subprocess.Popen([cmd] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    try:
        p.wait(timeout=wait)
        stopped = True
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        stopped = False
    out, err = p.stdout.read(), p.stderr.read()
    p.stdin.close()
    return stopped, out, err


def sec_bonus_build():
    s = section("Bonus: Makefile / compilation")
    text = open(os.path.join(Ctx.repo, "Makefile"), errors="replace").read()
    s.check(bool(re.search(r"^bonus\s*:", text, re.M)), "Makefile has a `bonus` rule")
    mk("fclean")
    mk()                                   # push_swap is needed for the pipeline tests
    r = mk("bonus")
    s.check(r.rc == 0 and os.path.isfile(Ctx.mychecker), "`make bonus` builds the `checker` executable",
            (r.out + r.err)[-600:])
    s.check(not re.search(r"(warning|error):", r.out + r.err, re.I), "no warnings/errors compiling the bonus",
            (r.out + r.err)[-600:])
    r2 = mk("bonus")
    s.check(not re.search(r"\b(cc|gcc|clang|ar)\b", r2.out), "`make bonus` a second time does not relink", r2.out[-400:])
    bonus_files = [f for d, _, fs in os.walk(Ctx.repo) if ".git" not in d for f in fs
                   if f.endswith(("_bonus.c", "_bonus.h"))]
    s.check(bool(bonus_files), "bonus sources use the *_bonus.c / *_bonus.h naming", "no *_bonus.[ch] file found")
    mk("fclean")
    s.check(not os.path.exists(Ctx.mychecker), "`make fclean` removes the checker")
    mk()
    mk("bonus")
    s.check(os.path.isfile(Ctx.mychecker), "checker rebuilt for the tests")


def sec_bonus_errors():
    s = section("Bonus: checker - error management", note="(every check must pass)")
    for args, lbl in ((["1", "a", "3"], "non numeric parameter"), (["3", "1", "2", "3"], "duplicate"),
                      (["1", "2", "2147483648"], "number > MAXINT")):
        r = chk(args)
        s.check(is_err(r), f"{lbl} -> 'Error\\n' on stderr, nothing on stdout", show(r))
    stopped, out, err = stops_alone(Ctx.mychecker, [])
    s.check(stopped and out == "" and err == "", "no parameters -> prints nothing and gives the prompt back",
            ("did not stop (it waits for input)" if not stopped else f"stdout={out!r} stderr={err!r}"))
    for ins, lbl in (("sc\n", "non-existent action 'sc'"), ("sa\nxx\nra\n", "bad action after valid ones"),
                     ("SA\n", "upper-case 'SA'")):
        r = chk(["3", "2", "1"], ins)
        s.check(is_err(r), f"{lbl} -> Error", show(r))
    for ins, lbl in ((" sa\n", "space before"), ("sa \n", "space after"), (" sa \n", "spaces before and after"),
                     ("sa\t\n", "tab after")):
        r = chk(["3", "2", "1"], ins)
        s.check(is_err(r), f"action with {lbl} -> Error", show(r))
    # extras (not part of the scale)
    r = chk(["", "1"])
    (s.info if is_err(r) else s.warn)(f"subject example `./checker \"\" 1` -> Error: " + ("ok" if is_err(r) else show(r)))
    r = chk(["-2147483648", "5"], "")
    (s.info if is_verdict(r, "KO") else s.warn)("INT_MIN (-2147483648) accepted as a valid number" if is_verdict(r, "KO")
                                                 else f"INT_MIN rejected/odd: {show(r)}")
    r = chk(["3", "2", "1"], "sa\nra")
    s.info("last instruction without trailing '\\n' (" + show(r) + ")")


def sec_bonus_false():
    s = section("Bonus: checker - false tests (must say KO)", note="(every check must pass)")
    r = chk("0 9 1 8 2 7 3 6 4 5".split(), "sa\npb\nrrr\n")
    s.check(is_verdict(r, "KO"), "./checker 0 9 1 8 2 7 3 6 4 5  with [sa, pb, rrr] -> KO", show(r))
    bad = []
    for _ in range(40):
        nums, ops = random_ko_case()
        r = chk(nums, ops_text(ops))
        if not is_verdict(r, "KO"):
            bad.append(f"{nums} + {ops} -> {show(r)}")
    s.check(not bad, "40 random lists + random instructions that do not sort -> KO", "\n".join(bad[:4]))
    bad = []
    for _ in range(30):
        n = random.randint(3, 12)
        nums = random.sample(range(-50, 50), n)
        ops = solve_ops(nums)[:-1]                # forget the last pa: not sorted / b not empty
        if simulate(nums, ops)[0]:
            continue
        r = chk(nums, ops_text(ops))
        if not is_verdict(r, "KO"):
            bad.append(f"{nums} -> {show(r)}")
    s.check(not bad, "30 almost-right solutions (last instruction missing) -> KO", "\n".join(bad[:4]))
    r = chk(["1", "2", "3"], "pb\n")
    s.check(is_verdict(r, "KO"), "stack a sorted but stack b NOT empty -> KO", show(r))
    r = chk(["2", "1", "3"], "")
    s.check(is_verdict(r, "KO"), "unsorted list and no instruction -> KO", show(r))
    r = chk(["3", "2", "1"], "sa\nrra\npb\n")
    s.check(is_verdict(r, "KO"), "subject example `./checker 3 2 1 0` style: unfinished work -> KO", show(r))


def sec_bonus_right():
    s = section("Bonus: checker - right tests (must say OK)", note="(every check must pass)")
    r = chk(["0", "1", "2"], "")
    s.check(is_verdict(r, "OK"), "./checker 0 1 2 + CTRL+D without instruction -> OK", show(r))
    r = chk("0 9 1 8 2".split(), ops_text("pb ra pb ra sa ra pa pa".split()))
    s.check(is_verdict(r, "OK"), "./checker 0 9 1 8 2  with [pb, ra, pb, ra, sa, ra, pa, pa] -> OK", show(r))
    r = chk("3 2 1 0".split(), ops_text("rra pb sa rra pa".split()))
    s.check(is_verdict(r, "OK"), "subject example: ./checker 3 2 1 0 with [rra, pb, sa, rra, pa] -> OK", show(r))
    bad = []
    for _ in range(40):
        n = random.randint(1, 30)
        nums = random.sample(range(-100, 100), n)
        ops = solve_ops(nums)
        r = chk(nums, ops_text(ops))
        if not is_verdict(r, "OK"):
            bad.append(f"{nums} -> {show(r)}")
    s.check(not bad, "40 random lists (negatives included) with a valid sorting list -> OK", "\n".join(bad[:4]))
    # --- with the student's own push_swap
    if not os.path.isfile(Ctx.ps):
        s.skip("push_swap | checker", "push_swap executable missing")
        return
    for n, hi, flags in ((3, 10, ()), (5, 20, ()), (100, 500, ()), (100, 500, ("--complex",)),
                         (100, 500, ("--simple",)), (100, 500, ("--medium",)), (500, 1000, ())):
        args = [str(x) for x in rand_list(n, hi)]
        p = run(Ctx.ps, list(flags) + args)
        r = chk(args, p.out)
        label = f"push_swap {' '.join(flags) or '(default)'} on {n} numbers | checker -> OK ({len(p.ops)} ops)"
        s.check(not p.crashed and is_verdict(r, "OK"), label, show(r))
    args = [str(i) for i in range(10)]
    s.check(is_verdict(chk(args, run(Ctx.ps, args).out), "OK"), "push_swap on a sorted list (no output) | checker -> OK")


def sec_bonus_diff():
    s = section("Bonus: checker - differential test", graded=False,
                note="(random instruction lists, including edge cases on empty stacks; checker vs simulator)")
    mism, offi = [], []
    for _ in range(300):
        n = random.randint(1, 6)
        nums = random.sample(range(-9, 10), n)
        ops = [random.choice(OPS_LIST) for _ in range(random.randint(0, 12))]
        if random.random() < 0.3:
            ops = solve_ops(nums)[:random.randint(0, 2 * n)] + ops[:3]
        exp = "OK" if simulate(nums, ops)[0] else "KO"
        r = chk(nums, ops_text(ops))
        if not is_verdict(r, exp):
            mism.append(f"{nums} + {ops}: expected {exp}, got {show(r)}")
        if Ctx.checker:
            o = run(Ctx.checker, [str(x) for x in nums], stdin=ops_text(ops))
            if (o.out + o.err).strip() != r.out.strip() and r.out != "":
                offi.append(f"{nums} + {ops}: official={o.out.strip() or o.err.strip()!r} yours={r.out.strip()!r}")
    s.check(not mism, "300 random cases: verdict matches the simulator", "\n".join(mism[:4]))
    if Ctx.checker:
        s.check(not offi, "300 random cases: verdict matches the official checker", "\n".join(offi[:4]))


def sec_bonus_memory():
    s = section("Bonus: checker - memory leaks / crashes", note="(any leak or crash -> final grade 0)")
    tmp = tempfile.mkdtemp(prefix="ps_asan_")
    try:
        dst, wrap, r = instrumented_build(s, tmp, "bonus")
        if not os.path.isfile(os.path.join(dst, "checker")):
            s.check(False, "could build an instrumented copy of the checker", (r.stdout + r.stderr)[-500:])
            return
        big = [str(x) for x in rand_list(100, 300)]
        big2 = [str(x) for x in rand_list(500, 1000)]
        ops_big = run(Ctx.ps, ["--simple"] + big).out if os.path.isfile(Ctx.ps) else ""
        ops_big2 = run(Ctx.ps, big2).out if os.path.isfile(Ctx.ps) else ""
        cases = [
            ("no arguments", [], ""),
            ("non-numeric", ["1", "a"], ""),
            ("duplicate", ["1", "2", "1"], ""),
            ("overflow", ["2147483648"], ""),
            ("empty-string argument", ["", "1"], ""),
            ("unknown action", ["3", "2", "1"], "sc\n"),
            ("action with spaces", ["3", "2", "1"], " sa \n"),
            ("error after valid actions", ["3", "2", "1"], "sa\nrra\nxx\n"),
            ("already sorted, no instruction", ["0", "1", "2"], ""),
            ("scale example OK", "0 9 1 8 2".split(), ops_text("pb ra pb ra sa ra pa pa".split())),
            ("scale example KO", "0 9 1 8 2 7 3 6 4 5".split(), "sa\npb\nrrr\n"),
            ("ops on empty stacks", ["1", "2"], "pa\nrb\nrrb\nsb\nss\nrr\nrrr\n"),
            ("100 numbers, ~7000 instructions", big, ops_big),
            ("500 numbers, default push_swap", big2, ops_big2),
        ]
        for lbl, args, ins in cases:
            r = wrap("checker", args, ins)
            s.check(not mem_bad(r), f"no leak/crash: {lbl}", r.err[:700])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------- #
CLEANUP = {"enabled": False}


def cleanup():
    """Leave the project clean: run `make fclean` once the tests are over, then verify."""
    if not CLEANUP["enabled"]:
        return
    if not Ctx.repo or not os.path.isfile(os.path.join(Ctx.repo, "Makefile")):
        return
    r = run("make", ["-C", Ctx.repo, "fclean"], timeout=120)
    here = os.path.dirname(os.path.abspath(__file__))
    left = []
    for d, dirs, files in os.walk(Ctx.repo):
        dirs[:] = [x for x in dirs if x != ".git" and os.path.abspath(os.path.join(d, x)) != here]
        for f in files:
            if f.endswith((".o", ".a")) or (d == Ctx.repo and f in ("push_swap", "checker")):
                left.append(os.path.relpath(os.path.join(d, f), Ctx.repo))
    if r.rc != 0:
        print(YELLOW("final `make fclean` FAILED (exit %s):" % r.rc))
        print(DIM("  " + (r.err or r.out).strip().replace("\n", "\n  ")[-400:]))
    elif left:
        print(YELLOW("final `make fclean` ran, but YOUR fclean left these files behind (evaluators will notice):"))
        for f in left[:10]:
            print(YELLOW(f"  {f}"))


def main():
    global VERBOSE
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--mode", choices=["m", "b", "a"], default="m")
    ap.add_argument("--checker")
    ap.add_argument("--no-make", action="store_true")
    ap.add_argument("--no-memory", action="store_true")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--seed", type=int)
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    VERBOSE = a.v
    seed = a.seed if a.seed is not None else random.randrange(1 << 30)
    random.seed(seed)

    Ctx.repo = os.path.abspath(a.repo)
    Ctx.ps = os.path.join(Ctx.repo, "push_swap")
    Ctx.mychecker = os.path.join(Ctx.repo, "checker")
    CLEANUP["enabled"] = not (a.keep or a.no_make)
    if a.checker:
        Ctx.checker = os.path.abspath(a.checker)
    else:
        here = os.path.dirname(os.path.abspath(__file__))
        for d in (Ctx.repo, here, os.getcwd()):
            for n in ("checker_linux", "checker_Mac", "checker_mac"):
                p = os.path.join(d, n)
                if os.path.isfile(p) and os.access(p, os.X_OK):
                    Ctx.checker = p
                    break
            if Ctx.checker:
                break

    names = {"m": "mandatory", "b": "bonus only", "a": "mandatory + bonus"}
    print(BOLD("push_swap tester") + f"  mode={names[a.mode]}  repo={Ctx.repo}  seed={seed}")
    print(f"official checker: {Ctx.checker or 'not provided (using built-in simulator)'}")
    if a.mode == "b":
        print(DIM("(the bonus is only graded if the mandatory part is perfect - `make a` tests both)"))

    sec_norminette(a.mode)

    if a.mode in ("m", "a"):
        PART["v"] = "m"
        if not a.no_make:
            sec_make()
        if not os.path.isfile(Ctx.ps):
            print(RED("\npush_swap executable not found - cannot continue (evaluation stops)."))
            sys.exit(1)
        sec_errors()
        sec_strategy_flags()
        sec_identity()
        sec_three()
        sec_five()
        sec_bench()
        sec_large(100, 500, 3, 700, 1500, 2000, flags=("--complex",))
        sec_strategies_50()
        sec_large(500, 1000, 2, 5500, 8000, 12000, flags=("--complex",))
        if not a.no_memory:
            sec_memory()

    if a.mode in ("b", "a"):
        PART["v"] = "b"
        if not a.no_make:
            sec_bonus_build()
        if not os.path.isfile(Ctx.mychecker):
            print(RED("\nchecker executable not found (`make bonus` failed?) - bonus tests stop here."))
        else:
            sec_bonus_errors()
            sec_bonus_false()
            sec_bonus_right()
            sec_bonus_diff()
            if not a.no_memory:
                sec_bonus_memory()

    # ------------------------------ summary -------------------------------- #
    print()
    print(BOLD("=" * 60))
    print(BOLD("SUMMARY"))
    fails = {"m": 0, "b": 0}
    if a.mode in ("b", "a") and not os.path.isfile(Ctx.mychecker):
        fails["b"] += 1
    for sc in SECTIONS:
        passed, oks, n, need = sc.result()
        if sc.skipped:
            print(f" {YELLOW('SKIP')}  {sc.name:<48} (run manually)")
            continue
        tag = GREEN("PASS") if passed else (RED("FAIL") if sc.graded else YELLOW("WARN"))
        if not passed and sc.graded:
            fails[sc.part] += 1
        extra = f"  +{sc.warnings} warning(s)" if sc.warnings else ""
        print(f" {tag}  {sc.name:<48} {oks}/{n}" + (f" (need {need})" if need != n else "") + extra)
    print(BOLD("=" * 60))
    total = fails["m"] + fails["b"]
    print(GREEN("Everything the scale checks passed.") if not total else
          RED(f"{total} graded section(s) failed - see [FAIL] lines above (re-run with -v for details)."))
    if a.mode == "a" and fails["m"]:
        print(YELLOW("The mandatory part is not perfect: the bonus would NOT be evaluated."))
    print(DIM(f"Replay this exact run with: --seed {seed}"))
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    try:
        main()
    finally:          # also runs on sys.exit(), early stops and Ctrl+C
        cleanup()
