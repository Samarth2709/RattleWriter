"""Build and replay trusted pilot originals. Never run generated candidates here."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from build_original import build

ROOT = Path(__file__).resolve().parent


def execute(exe, args):
    return subprocess.check_output([exe, *map(str, args)], text=True, timeout=5).strip()


def matches(name, args, expected, actual):
    if name == '002_binary_search':
        key, *keys = args
        try:
            index = int(actual)
        except ValueError:
            return False
        return (index == -1 and key not in keys) or (0 <= index < len(keys) and keys[index] == key)
    return actual == expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', nargs='?', help='ID prefix such as 003')
    parser.add_argument('--public-only', action='store_true')
    parser.add_argument('--export', type=Path, help='Copy one public case to a fresh directory')
    opts = parser.parse_args()
    entries = [json.loads(x) for x in (ROOT/'dataset/manifest.jsonl').read_text().splitlines()]
    selected = [e for e in entries if e['id'].startswith(opts.case or '')]
    if not selected or (opts.export and len(selected) != 1):
        parser.error('select a valid case (exactly one for export)')
    total = 0
    for entry in selected:
        name = entry['id']
        case = ROOT/'dataset/development'/name
        meta = json.loads((case/'metadata.json').read_text())
        hashes = {str(p.relative_to(case/'source')): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (case/'source').rglob('*') if p.is_file()}
        if meta != dict(entry, sha256=hashes):
            raise ValueError(f'{name} source or metadata mismatch')
        if opts.export:
            opts.export.mkdir()
            shutil.copytree(case/'source', opts.export/'source')
            for file in ['metadata.json', 'public.json', 'runner.c' if entry['language']=='C' else 'runner.rs']:
                shutil.copyfile(case/file, opts.export/file)
            shutil.copyfile(ROOT/'build_original.py', opts.export/'build_original.py')
            return
        files = [case/'public.json']
        if not opts.public_only:
            files.append(ROOT/'evaluation'/name/'hidden.json')
        with tempfile.TemporaryDirectory() as tmp:
            exe = build(case, meta, Path(tmp))
            count = 0
            for file in files:
                rows = json.loads(file.read_text())
                if not rows:
                    raise ValueError(f'empty suite {file}')
                for row in rows:
                    actual = execute(exe, row['args'])
                    if not matches(name, row['args'], row['expected'], actual):
                        raise ValueError(f"{name} {row['label']}: {actual!r} != {row['expected']!r}")
                    count += 1
            print(name, count, 'passed')
            total += count
    print(len(selected), 'components,', total, 'cases passed')


if __name__ == '__main__':
    main()
