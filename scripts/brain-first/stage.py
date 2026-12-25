"""Build a separate Linux candidate from pinned inputs. Never install or restart."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def stage(inputs, dest):
    manifest = json.loads((ROOT/'manifest.json').read_text())
    dest.mkdir()
    for rel, expected in manifest.items():
        area, name = rel.split('/')
        old = inputs[area]/name
        if sha(old) != expected['before']:
            raise ValueError('Changed source or unexpected file: '+rel)
        target = dest/rel
        target.parent.mkdir(exist_ok=True)
        if expected['before']:
            shutil.copyfile(old,target)
            subprocess.run(['patch','-s','-f','-p1','-i',str(ROOT/(rel+'.patch'))],cwd=dest,check=True)
        else:
            shutil.copyfile(ROOT/rel,target)
        if sha(target) != expected['after']:
            raise ValueError('Output mismatch: '+rel)
        if target.suffix=='.py':
            compile(target.read_text(),rel,'exec')
        else:
            subprocess.run(['node','--check',str(target)],check=True)
    print(f'Checked {len(manifest)} staged files')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('scanner','brain','companion','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=vars(parser.parse_args())
    stage(args,args['output'])
