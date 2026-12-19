"""Build a trusted original inside an exported case directory."""
import json
from pathlib import Path
import shutil
import subprocess


def build(case, meta, out):
    exe = out / 'original'
    def run(args):
        subprocess.run(args, cwd=case, check=True, timeout=90)

    if meta['language'] == 'C':
        sources = ['runner.c']
        if meta['id'] == '005_rle':
            sources.append('source/rle.c')
        run(['cc', '-std=gnu11', '-O1', '-ffp-contract=off', *sources, '-lm', '-o', exe])
    else:
        local = Path(__file__).resolve().parent / '.build/rust/bin/rustc'
        rustc = shutil.which('rustc') or (str(local) if local.is_file() else None)
        if not rustc:
            raise SystemExit('Rust cases require rustc on PATH (tested with 1.85.0)')
        flags = []
        if 'crate' in meta:
            name = meta['crate']
            lib = out / f'lib{name}.rlib'
            features = ['--cfg', 'feature="alloc"', '--cfg', 'feature="std"'] if name == 'base64' else []
            run([rustc, '--edition', meta['edition'], '--crate-type=rlib', '--crate-name',
                 name, 'source/src/lib.rs', *features, '-o', lib])
            flags = ['--extern', f'{name}={lib}']
        run([rustc, '--edition=2021', 'runner.rs', *flags, '-o', exe])
    return exe


if __name__ == '__main__':
    case = Path(__file__).resolve().parent
    build(case, json.loads((case/'metadata.json').read_text()), case)
