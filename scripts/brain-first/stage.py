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


def stage(inputs, dest, package=ROOT):
    manifest = json.loads((package/'manifest.json').read_text())
    dest.mkdir()
    for rel, expected in manifest.items():
        area, name = rel.split('/')
        if inputs.get(area) is None:
            raise ValueError('Missing source directory: '+area)
        old = inputs[area]/name
        if sha(old) != expected['before']:
            raise ValueError('Changed source or unexpected file: '+rel)
        target = dest/rel
        target.parent.mkdir(exist_ok=True)
        if expected['before']:
            shutil.copyfile(old,target)
            subprocess.run(['patch','-s','-f','-p1','-i',str(package/(rel+'.patch'))],cwd=dest,check=True)
        else:
            shutil.copyfile(package/rel,target)
        if sha(target) != expected['after']:
            raise ValueError('Output mismatch: '+rel)
        if target.suffix=='.py':
            compile(target.read_text(),rel,'exec')
        else:
            subprocess.run(['node','--check',str(target)],check=True)
    print(f'Checked {len(manifest)} staged files')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package',type=Path,default=ROOT)
    for name in ('scanner','brain','companion','output'):
        parser.add_argument('--'+name,type=Path,required=name!='companion')
    args=vars(parser.parse_args())
    stage(args,args['output'],args['package'].resolve())
