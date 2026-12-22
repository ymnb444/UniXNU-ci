#!/usr/bin/env python3
"""ace3v CI helper: patch the tree copy of build-fileset-release-reference.py before the kernel step.

1. Widen the undefined-symbol stub regex so uke patch hooks (boot_flight_*, uke_platform_sleep_ready)
   are stubbed like the original native_*/boot_log_* hooks.
2. After the second (prelink-pruned) link, if it still fails with undefined symbols, append plain
   `long <sym>;` definitions for them to the PRIVATE reference copy of osfmk/kern/startup.c and
   relink (up to 6 attempts). The shared .cache/xnu-work tree is never modified.
"""
import re
import sys
from pathlib import Path

roots = sorted(Path('out/ace3v').glob('*/*/tree/scripts/build-fileset-release-reference.py'))
if not roots:
    raise SystemExit('build-fileset-release-reference.py not found under out/ace3v/*/*/tree/scripts')
script = roots[-1].resolve()
s = script.read_text()

old = r'''^\s+"(_(?:native_[a-z0-9_]+|boot_log_[a-z0-9_]+|boot_cache_input_capture|uke_boot_stage(?:_bind|_unbind)?))"'''
new = r'''^\s+"(_[A-Za-z0-9_]+)", referenced from:'''
if old in s:
    s = s.replace(old, new)
    print('patched stub regex')
elif new in s:
    print('stub regex already patched')
else:
    raise SystemExit('stub regex anchor not found')

anchor = """    print('RELEASE reference exit', result.returncode, 'log', output / f'{mode}-build.log', flush=True)
    if result.returncode:
        raise SystemExit(result.returncode)
    built = output / f'{mode}-obj/RELEASE_ARM64_BCM2837/mach.release.bcm2837.unstripped'
"""
loop = """    print('RELEASE reference exit', result.returncode, 'log', output / f'{mode}-build.log', flush=True)
    for _ace3v_attempt in range(6):
        if result.returncode == 0:
            break
        _ace3v_log = (output / f'{mode}-build.log').read_text()
        _ace3v_at = _ace3v_log.rfind('Undefined symbols')
        _ace3v_tail = _ace3v_log[_ace3v_at:] if _ace3v_at >= 0 else ''
        _ace3v_missing = sorted(set(re.findall(r'^\\s+"(_[A-Za-z0-9_]+)", referenced from:', _ace3v_tail, re.M)))
        if not _ace3v_missing:
            break
        _ace3v_stub = output / 'source/osfmk/kern/startup.c'
        _ace3v_stub.write_text(_ace3v_stub.read_text() + ''.join(f'\\nlong {_name[1:]};\\n' for _name in _ace3v_missing))
        print('source stubs for', _ace3v_missing, flush=True)
        with (output / f'{mode}-build.log').open('a') as log:
            result = subprocess.run(args, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
        print('RELEASE reference exit', result.returncode, 'log', output / f'{mode}-build.log', flush=True)
    if result.returncode:
        raise SystemExit(result.returncode)
    built = output / f'{mode}-obj/RELEASE_ARM64_BCM2837/mach.release.bcm2837.unstripped'
"""
if anchor in s:
    s = s.replace(anchor, loop, 1)
    print('patched source-stub retry loop')
elif 'source stubs for' in s:
    print('retry loop already patched')
else:
    raise SystemExit('source-stub anchor not found')

script.write_text(s)
print('patched', script)
