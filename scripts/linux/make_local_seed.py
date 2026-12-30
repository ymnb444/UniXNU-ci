#!/usr/bin/env python3
"""Package a self-contained local incremental build seed on a GitHub Linux runner.

Produces seed.tar.zst containing:
  - /opt/unixnu-linux (patched clang, cctools ld64/libtool, mig, iig, lzfse, ld64-lto, libdispatch)
  - host LLVM shared libraries & clang binaries (for iig / xnu-host-cc / ld64-lto)
  - /usr/bin/{xcrun,plutil,codesign} shims
  - work/ci/out/.../{tree/build,tree/.cache,kernel,payload} (warm objects, headers, fakeroot, LTO ref kernel)
  - work/ci/out/ipsw/23F84 (decompressed kernelcache + trust caches)

All tar member names are relative to / so `tar --zstd -xf seed.tar.zst -C /` restores
them into place on a fresh Ubuntu 26.04 WSL2 distro.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get('GITHUB_WORKSPACE', Path.cwd()))
OUT_TAR = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'seed.tar.zst'


def llvm_config():
    for name in ('llvm-config-21', 'llvm-config'):
        w = shutil.which(name)
        if w:
            return w
    raise SystemExit('llvm-config not found')


def size_of(path):
    p = Path(path)
    if p.is_symlink():
        return 0
    if p.is_file():
        return p.stat().st_size
    total = 0
    for f in p.rglob('*'):
        if f.is_file() and not f.is_symlink():
            total += f.stat().st_size
    return total


def main():
    lc = llvm_config()
    libdir = subprocess.check_output([lc, '--libdir'], text=True).strip()
    bindir = subprocess.check_output([lc, '--bindir'], text=True).strip()
    print(f'llvm-config={lc} libdir={libdir} bindir={bindir}', flush=True)

    works = sorted(ROOT.glob('out/ace3v/*/ace3v_ios26'))
    if not works:
        raise SystemExit('work dir out/ace3v/*/ace3v_ios26 not found')
    work = works[0]
    tree = work / 'tree'

    # Express work paths under /work/ci/out/... so local extraction lands at /work/ci/out/...
    rel_out = work.relative_to(ROOT)  # out/ace3v/ios-.../ace3v_ios26
    work_prefix = Path('work/ci')

    # Collect via tar --files-from with explicit paths (directories recursed by tar).
    entries = [
        Path('opt/unixnu-linux'),
        Path('usr/bin/xcrun'), Path('usr/bin/plutil'), Path('usr/bin/codesign'),
        work_prefix / rel_out / 'tree/build',
        work_prefix / rel_out / 'tree/.cache',
        work_prefix / rel_out / 'kernel',
        work_prefix / rel_out / 'payload/payload.img',
        work_prefix / rel_out / 'payload/payload.json',
        work_prefix / Path('out/ipsw/23F84'),
    ]

    # Host LLVM shared libs and clang binaries under their real absolute paths (relative to /).
    llvm_files = []
    lp = Path(libdir)
    if lp.is_dir():
        for f in sorted(lp.glob('*.so*')):
            llvm_files.append(f.relative_to('/') if not str(f).startswith('/') else f.relative_to('/'))
    # Also check /usr/lib/x86_64-linux-gnu for libLLVM / libclang shared objects
    syslib = Path('/usr/lib/x86_64-linux-gnu')
    if syslib.is_dir():
        for pat in ('libLLVM*.so*', 'libclang*.so*'):
            for f in sorted(syslib.glob(pat)):
                llvm_files.append(f.relative_to('/'))
    bp = Path(bindir)
    for name in ('clang', 'clang++'):
        b = bp / name
        if b.exists():
            llvm_files.append(Path(str(b).lstrip('/')))
            real = b.resolve()
            if real.exists():
                llvm_files.append(real.relative_to('/'))

    # Verify seed-critical files exist before packing
    must = [
        Path('opt/unixnu-linux/llvm/bin/clang'),
        Path('opt/unixnu-linux/CommandLineTools/usr/bin/ld'),
        Path('opt/unixnu-linux/CommandLineTools/usr/libexec/migcom'),
        Path('opt/unixnu-linux/XcodeDefault.xctoolchain/usr/bin/iig'),
        work_prefix / rel_out / 'tree/build',
        work_prefix / rel_out / 'tree/.cache/xnu-work',
        work_prefix / rel_out / 'tree/.cache/fakeroot',
        work_prefix / rel_out / 'kernel/kernel.macho',
        work_prefix / rel_out / 'payload/payload.img',
        work_prefix / Path('out/ipsw/23F84/kernelcache.decompressed'),
    ]
    missing = []
    for m in must:
        # check against real CI location
        s = str(m)
        real = Path(s.replace('work/ci/', str(ROOT) + '/', 1)) if s.startswith('work/ci/') else Path('/') / s
        if not real.exists():
            missing.append(str(real))
    if missing:
        raise SystemExit('Missing seed inputs: ' + ', '.join(missing))

    all_entries = [str(e) for e in entries] + sorted({str(e) for e in llvm_files})
    list_file = ROOT / 'seed-files.txt'
    list_file.write_text('\n'.join(all_entries) + '\n')

    print('Component sizes (MB):', flush=True)
    for e in entries:
        real = Path(str(e).replace('work/ci/', str(ROOT) + '/', 1)) if str(e).startswith('work/ci/') else Path('/') / str(e)
        print(f'  {size_of(real)/1e6:8.1f} MB  {e}', flush=True)
    print(f'  plus {len(llvm_files)} llvm lib/bin entries', flush=True)

    tar_cmd = ['tar', '--zstd', '-cf', str(OUT_TAR), '--exclude=__pycache__',
               '--exclude=*.pyc', '-C', '/', '--files-from', str(list_file)]
    # tar needs paths relative to -C / without leading ./
    print('+ ' + ' '.join(tar_cmd), flush=True)
    subprocess.run(tar_cmd, check=True)
    print(f'seed.tar.zst size: {OUT_TAR.stat().st_size/1e6:.1f} MB', flush=True)
    meta = {
        'work_rel': str(rel_out),
        'llvm_libdir': libdir,
        'llvm_bindir': bindir,
        'llvm_config': lc,
        'size_mb': round(OUT_TAR.stat().st_size / 1e6, 1),
    }
    (OUT_TAR.parent / 'seed.meta.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta, indent=2), flush=True)


if __name__ == '__main__':
    main()
