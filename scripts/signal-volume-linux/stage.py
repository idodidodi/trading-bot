"""Reproduce the reviewed Linux changes in a new staging directory only."""
import argparse
from pathlib import Path
import hashlib
import json
import shutil
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path, help='Copy of the running scanner source')
    parser.add_argument('output', type=Path, help='New empty release directory')
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    manifest = json.loads((here/'manifest.json').read_text())
    for name, entry in manifest.items():
        source = args.baseline/name
        digest = hashlib.sha256(source.read_bytes()).hexdigest() if source.exists() else None
        if digest != entry['before']:
            raise SystemExit(f'Source drift in {name}. Reconcile before staging.')
    args.output.mkdir()
    for name, entry in manifest.items():
        source = args.baseline if entry['before'] else here.parent.parent
        shutil.copyfile(source/name, args.output/name)
    subprocess.run(['patch', '-p1', '-F', '0', '-i', str(here/'scanner.patch')],
                   cwd=args.output, check=True)
    for name, entry in manifest.items():
        contents = (args.output/name).read_bytes()
        if hashlib.sha256(contents).hexdigest() != entry['after']:
            raise SystemExit('Unexpected staged file: '+name)
        compile(contents, name, 'exec')
    print(f'Verified {len(manifest)} staged source files.')


if __name__ == '__main__':
    main()
