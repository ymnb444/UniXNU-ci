#!/usr/bin/env python3
"""Package a warm local build seed from a real UniXNU-ci runner workspace.

Run on GitHub Linux runner AFTER kernel build + prelink + payload build so all
expected directories exist. Archive members are rooted so that extracting into
`/ ` in WSL2 restores:
  /opt/unixnu-linux/...                  (patched clang, cctools ld64, mig, iig)
  /usr/lib/... (LLVM shared libs)         (host shared libs for ld64-lto / clang)
  /work/ci/out/ace3v/.../{tree/build,tree/.cache,kernel,payload}
  /work/ci/out/ipsw/23F84
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(os.environ.get('GITHUB_WORKSPACE', Path.cwd())).resolve()
OUT_TAR = Path(os.path.abspath(os.sys.argv[1])) if len(os.sys.argv) > 1 else ROOT / 'seed.tar.zst'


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
    rel_out = work.relative_to(ROOT).as_posix()  # out/ace3v/ios-.../ace3v_ios26
    repo_prefix = str(ROOT).lstrip('/') + '/'    # home/runner/work/UniXNU-ci/UniXNU-ci/

    # Real filesystem paths (passed to tar -C /); work paths get mapped to work/ci/... via --transform.
    real_dirs_and_files = [
        Path('opt/unixnu-linux'),
        work / 'tree/build',
        work / 'tree/.cache',
        work / 'kernel',
        work / 'payload/payload.img',
        work / 'payload/payload.json',
        ROOT / 'out/ipsw/23F84',
    ]

    # Host LLVM shared libs and clang binaries (for iig / ld64-lto / host tools)
    llvm_files = set()
    lp = Path(libdir)
    if lp.is_dir():
        for f in sorted(lp.glob('*.so*')):
            llvm_files.add(str(f.resolve()).lstrip('/') if f.is_symlink() else str(f).lstrip('/'))
            llvm_files.add(str(f).lstrip('/'))
    syslib = Path('/usr/lib/x86_64-linux-gnu')
    if syslib.is_dir():
        for pat in ('libLLVM*.so*', 'libclang*.so*'):
            for f in sorted(syslib.glob(pat)):
                llvm_files.add(str(f).lstrip('/'))
                if f.is_symlink():
                    llvm_files.add(str(f.resolve()).lstrip('/'))
    bp = Path(bindir)
    for name in ('clang', 'clang++'):
        b = bp / name
        if b.exists():
            llvm_files.add(str(b).lstrip('/'))
            llvm_files.add(str(b.resolve()).lstrip('/'))

    must = [
        Path('/opt/unixnu-linux/llvm/bin/clang'),
        Path('/opt/unixnu-linux/CommandLineTools/usr/bin/ld'),
        Path('/opt/unixnu-linux/CommandLineTools/usr/libexec/migcom'),
        Path('/opt/unixnu-linux/XcodeDefault.xctoolchain/usr/bin/iig'),
        work / 'tree/build',
        work / 'tree/.cache/xnu-work',
        work / 'tree/.cache/fakeroot',
        work / 'kernel/kernel.macho',
        work / 'payload/payload.img',
        ROOT / 'out/ipsw/23F84/kernelcache.decompressed',
    ]
    missing = [str(p) for p in must if not p.exists()]
    if missing:
        raise SystemExit('Missing seed inputs: ' + ', '.join(missing))

    entries = []
    for p in real_dirs_and_files:
        rp = Path(p) if Path(p).is_absolute() else Path('/') / p
        assert rp.exists(), f'missing real path {rp}'
        entries.append(rp.relative_to('/').as_posix())

    all_entries = sorted(set(entries) | llvm_files)
    list_file = ROOT / 'seed-files.txt'
    list_file.write_text('\n'.join(all_entries) + '\n', encoding='utf-8')

    print('Component sizes (MB):', flush=True)
    for e in entries:
        print(f'  {size_of(Path("/") / e)/1e6:8.1f} MB  {e}', flush=True)
    print(f'  plus {len(llvm_files)} llvm lib/bin entries', flush=True)

    transform = f's|^{repo_prefix}|work/ci/|'
    tar_cmd = [
        'tar', '--zstd', '-cf', str(OUT_TAR),
        '--exclude=__pycache__', '--exclude=*.pyc',
        f'--transform={transform}',
        '-C', '/', '--files-from', str(list_file),
    ]
    print('+ ' + ' '.join(tar_cmd), flush=True)
    subprocess.run(tar_cmd, check=True)
    size_mb = round(OUT_TAR.stat().st_size / 1e6, 1)
    print(f'seed.tar.zst size: {size_mb} MB', flush=True)
    meta = {
        'work_rel': rel_out,
        'llvm_libdir': libdir,
        'llvm_bindir': bindir,
        'llvm_config': lc,
        'size_mb': size_mb,
    }
    (OUT_TAR.parent / 'seed.meta.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta, indent=2), flush=True)


if __name__ == '__main__':
    main()
