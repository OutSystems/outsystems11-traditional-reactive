"""Runs the test suite with one process per test class, several at a time. The result is the same as
`python -m unittest discover -s tests`; only the wall time differs (each test works in its own temp folder, so modules do not
share state). Splitting by class, not by module, keeps the largest module (test_t2r_tools, over 300 tests) from setting the wall time.

Run from the skill folder:  python tests/run_parallel.py [-j N] [pattern ...]
  -j N       processes at a time (default: the number of CPUs)
  pattern    only the test modules whose file name contains one of these (default: every tests/test_*.py)
Exit code 0 when every class passed, else 1. A failing class's output is printed in full; the passing ones are counted.
"""
import os, re, subprocess, sys, time, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUMMARY = re.compile(r"^Ran (\d+) tests? in ([\d.]+)s", re.M)


def run_job(job):
    name, n = job
    t = time.perf_counter()
    r = subprocess.run([sys.executable, "-m", "unittest", name], cwd=HERE, capture_output=True, text=True)
    out = r.stdout + r.stderr
    m = SUMMARY.search(out)
    return name, r.returncode, int(m.group(1)) if m else 0, time.perf_counter() - t, out


def classes(mods):
    """(<module>.<class>, its number of tests) for every test class of the modules; a module that cannot be loaded is one job, so
    its import error is reported."""
    sys.path.insert(0, str(HERE))
    jobs = []
    for m in mods:
        try:
            suite = unittest.defaultTestLoader.loadTestsFromName(m.stem)
        except Exception:
            jobs.append((m.stem, 1))
            continue
        count = {}
        stack = [suite]
        while stack:
            s = stack.pop()
            if isinstance(s, unittest.TestSuite):
                stack.extend(s)
            elif type(s).__module__ == m.stem:
                k = f"{m.stem}.{type(s).__name__}"
                count[k] = count.get(k, 0) + 1
            else:   # a failed import or load shows as a test of another module: run the module itself
                count[m.stem] = count.get(m.stem, 0) + 1
        jobs += sorted(count.items())
    return jobs


def main(argv):
    jobs = os.cpu_count() or 4
    if "-j" in argv:
        i = argv.index("-j")
        jobs, argv = int(argv[i + 1]), argv[:i] + argv[i + 2:]
    mods = sorted(HERE.glob("test_*.py"))
    if argv:
        mods = [m for m in mods if any(p in m.name for p in argv)]
    work = classes(mods)
    work.sort(key=lambda j: -j[1])   # the biggest classes first, so the last one to finish is a short one
    t0, failed, total = time.perf_counter(), [], 0
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for name, rc, n, secs, out in pool.map(run_job, work):
            total += n
            if rc != 0:
                failed.append(name)
                print(f"FAILED {name} ({n} tests, {secs:.0f}s)\n{out}", flush=True)
    print(f"\n{total} tests in {len(mods)} modules ({len(work)} classes), {time.perf_counter() - t0:.0f}s with {jobs} processes; "
          + (f"FAILED: {', '.join(failed)}" if failed else "all passed"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
