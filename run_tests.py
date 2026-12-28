"""Runs every test, one process per part: python run_tests.py [flight landing lost debris doctor planets]

Each folder is a set of scripts with its own fetch.py and run.py, so they cannot share one pytest process.
"""
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent
PARTS = ['flight', 'landing', 'lost', 'debris', 'doctor', 'planets']


def run(part):
    start = time.perf_counter()
    if part == 'flight':
        command = ['node', '--test', '--test-reporter=tap', *(f'lab/flight/{n}.test.mjs' for n in ('climb', 'jet', 'rocket', 'tunnel'))]
    else:
        command = [sys.executable, '-m', 'pytest', f'lab/{part}', '-q', '-rs', '-p', 'no:cacheprovider']
    r = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding='utf8', errors='replace')
    text = r.stdout + r.stderr
    if part == 'flight':
        short = ', '.join(f'{n} {k}' for k, n in re.findall(r'^# (tests|pass|fail|skipped) (\d+)', text, re.M))
    else:
        short = '\n  '.join([text.strip().splitlines()[-1], *re.findall(r'^SKIPPED .*', text, re.M)])
    return part, r.returncode, short, text, time.perf_counter() - start


if __name__ == '__main__':
    failed = 0
    with ThreadPoolExecutor(3) as pool:
        for part, code, short, text, took in pool.map(run, sys.argv[1:] or PARTS):
            print(f'{"FAIL" if code else "ok  "} {part} ({took:.0f} s): {short}', flush=True)
            if code:
                failed = 1
                print(text)
    sys.exit(failed)
