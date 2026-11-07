#!/usr/bin/env python3
"""Generate the release's file inventory; invoke before committing/tagging a release."""
import argparse,hashlib,json,subprocess
from pathlib import Path
p=argparse.ArgumentParser(); p.add_argument('--canonical-git',required=True); p.add_argument('--base-root',action='append',default=[]); a=p.parse_args()
root=Path(__file__).resolve().parent
paths=sorted(p for p in root.rglob('*') if p.is_file() and not p.is_symlink() and p.name!='release-manifest.json' and '__pycache__' not in p.parts and 'evaluation' not in p.parts and p.suffix!='.pyc')
files={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}; bases={}
for name in files:
 hashes=set()
 for ref in ('sula-vector-v1.0.0','sula-vector-v1.0.1','sula-vector-v1.0.2','sula-vector-v1.0.3',
             'sula-vector-v1.0.4','v1.1.0','v1.1.2','v1.1.3','v1.2.0','v1.3.0','v1.4.0','v1.5.0','v1.6.0'):
  r=subprocess.run(['git','-C',a.canonical_git,'show',f'{ref}:tools/sula_vector/{name}'],capture_output=True)
  if r.returncode==0: hashes.add(hashlib.sha256(r.stdout).hexdigest())
 for base in a.base_root:
  path=Path(base)/'tools/sula_vector'/name
  if path.is_file() and not path.is_symlink(): hashes.add(hashlib.sha256(path.read_bytes()).hexdigest())
 if hashes: bases[name]=sorted(hashes)
obj={'manifest_version':1,'tool_version':'1.7.0','convention_version':'1.5','files':files,'compatible_bases':bases}
(root/'release-manifest.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
print('release files',len(files),'with known base hashes',len(bases))
