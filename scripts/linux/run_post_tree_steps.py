#!/usr/bin/env python3
"""Apply the CI post-tree patch/anchor steps to an assembled tree (idempotent).

Usage: python3 scripts/linux/run_post_tree_steps.py [WORKSPACE_ROOT]
WORKSPACE_ROOT must contain device/ and out/ (same layout as GitHub workspace).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEPS_FILE = HERE / 'post_tree_steps.json'


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    env = dict(os.environ, UNIXNU_DEVICE=os.environ.get('UNIXNU_DEVICE', str(root / 'device')))
    items = json.loads(STEPS_FILE.read_text(encoding='utf-8'))
    for item in items:
        name = item['name']
        print(f'=== post-tree step: {name} ===', flush=True)
        r = subprocess.run(['bash', '-c', 'set -euo pipefail\n' + item['script']], cwd=str(root), env=env)
        if r.returncode != 0:
            print(f'Step failed: {name} rc={r.returncode}', file=sys.stderr)
            sys.exit(r.returncode)
    print('All post-tree steps applied.', flush=True)


if __name__ == '__main__':
    main()
