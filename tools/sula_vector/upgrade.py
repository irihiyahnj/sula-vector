#!/usr/bin/env python3
"""Pinned, manifest-verified, staged Sula tooling updates with retained rollback copies."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, sys, tarfile, tempfile
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from uuid import uuid4
from coordination import project_lock

MANIFEST='release-manifest.json'
REQUIRED={'AGENTS.md','README.md','RELEASE-NOTES.md','append.py','capture.py','catalog.py',
          'coordination.py','migrate.py','note.py','render.py','rules.py','session.py','status.py',
          'turn.py','upgrade.py','update-from-canonical.sh','skills/recall.py','skills/witness.py',
          'skills/verifier-shell.py','tests/test_sula_vector.py','tests/test_reliability.py',
          'tests/test_recall.py','tests/test_rules.py','tests/test_turn.py','tests/test_optimizations.py','tests/test_release.py'}

def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def verify_release(source):
    source=Path(source); manifest_path=source/MANIFEST
    try: obj=json.loads(manifest_path.read_text(encoding='utf-8'))
    except (OSError,ValueError) as exc: raise ValueError(f'missing or invalid release manifest: {exc}')
    files=obj.get('files')
    if obj.get('manifest_version')!=1 or not obj.get('tool_version') or not obj.get('convention_version') or not isinstance(files,dict):
        raise ValueError('invalid release manifest fields')
    if not REQUIRED.issubset(files): raise ValueError('release manifest lacks required files: '+', '.join(sorted(REQUIRED-set(files))))
    for name,expected in files.items():
        rel=PurePosixPath(name)
        if rel.is_absolute() or '..' in rel.parts or not rel.parts or not isinstance(expected,str): raise ValueError(f'unsafe manifest path: {name}')
        path=source.joinpath(*rel.parts)
        if not path.is_file() or path.is_symlink() or digest(path)!=expected: raise ValueError(f'missing or mismatched release file: {name}')
    return obj

def stage_release(root,source,manifest,require_fragments=True):
    root=Path(root).resolve(); target=root/'tools/sula_vector'
    if (require_fragments and not (root/'fragments').is_dir()) or not target.is_dir() or target.is_symlink(): raise ValueError(f'not a writable project instance: {root}')
    stage=target.parent/('.sula-vector-stage-'+uuid4().hex)
    shutil.copytree(target,stage,symlinks=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    try:
        for name in [*manifest['files'],MANIFEST]:
            rel=PurePosixPath(name); dst=stage.joinpath(*rel.parts)
            for parent in (dst,*dst.parents):
                if parent==stage.parent: break
                if parent.is_symlink(): raise ValueError(f'symlink in target path: {name}')
            dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(Path(source).joinpath(*rel.parts),dst)
        verify_release(stage)
        return stage
    except BaseException:
        shutil.rmtree(stage,ignore_errors=True); raise

def activate(root,stage):
    target=Path(root)/'tools/sula_vector'; backup_parent=target.parent/'.sula-vector-backups'; backup_parent.mkdir(mode=0o700,exist_ok=True)
    backup=backup_parent/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid4().hex)
    os.rename(target,backup)
    try:
        os.rename(stage,target)
    except BaseException:
        os.rename(backup,target)
        raise
    return backup

def rollback(root,backup):
    root=Path(root).resolve(); target=root/'tools/sula_vector'; backup=Path(backup).resolve()
    allowed=(target.parent/'.sula-vector-backups').resolve()
    if backup.parent!=allowed or not backup.is_dir(): raise ValueError(f'invalid backup for {root}')
    failed=allowed/('rollback-replaced-'+uuid4().hex)
    if target.exists(): os.rename(target,failed)
    try: os.rename(backup,target)
    except BaseException:
        if failed.exists(): os.rename(failed,target)
        raise
    return failed

def dirty_target(root):
    try:
        proc=subprocess.run(['git','-C',str(root),'status','--porcelain=v1','--untracked-files=all','--','tools/sula_vector'],capture_output=True,text=True,timeout=15)
    except (OSError,subprocess.SubprocessError) as exc: raise ValueError(f'cannot inspect Git state: {exc}')
    # A non-Git project is supported, but an actual Git failure is not silently called clean.
    if proc.returncode and any((Path(root)/p).exists() for p in ['.git']): raise ValueError('cannot inspect Git worktree')
    return bool(proc.stdout.strip()) if proc.returncode==0 else False

def incompatible_files(root, manifest):
    """Do not overwrite unknown local implementations even when committed."""
    target = Path(root) / 'tools/sula_vector'
    bases = manifest.get('compatible_bases', {})
    conflicts = []
    for name, new_hash in manifest['files'].items():
        path = target.joinpath(*PurePosixPath(name).parts)
        if not path.exists():
            continue
        if not path.is_file() or path.is_symlink():
            conflicts.append(name)
            continue
        actual = digest(path)
        if actual != new_hash and actual not in bases.get(name, []):
            conflicts.append(name)
    return conflicts

def export_revision(canonical,ref,temp):
    source=Path(canonical)
    if not source.is_dir():
        checkout=Path(temp)/'clone'
        subprocess.run(['git','clone','--no-checkout',canonical,str(checkout)],check=True,capture_output=True)
        source=checkout
    revision=subprocess.run(['git','-C',str(source),'rev-parse','--verify',ref+'^{commit}'],check=True,capture_output=True,text=True).stdout.strip()
    archive=Path(temp)/'release.tar'
    with archive.open('wb') as out: subprocess.run(['git','-C',str(source),'archive','--format=tar',revision,'tools/sula_vector'],check=True,stdout=out)
    destination=Path(temp)/'export'; destination.mkdir()
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            name=PurePosixPath(member.name)
            if name.is_absolute() or '..' in name.parts or not (member.isfile() or member.isdir()): raise ValueError('unsafe archive member')
        tar.extractall(destination)
    return revision,destination/'tools/sula_vector'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',action='append',required=True); p.add_argument('--canonical',default='https://github.com/irihiyahnj/sula-vector.git')
    p.add_argument('--ref',help='required fixed tag or commit'); p.add_argument('--check',action='store_true')
    p.add_argument('--rollback',metavar='BACKUP',help='restore a specific backup (one project only)')
    args=p.parse_args(); roots=sorted({str(Path(x).resolve()) for x in args.project_root})
    if args.rollback and len(roots)!=1: p.error('--rollback needs exactly one project')
    if not args.rollback and not args.ref: p.error('--ref is required (tag or commit)')
    try:
        with ExitStack() as locks:
            for root in roots: locks.enter_context(project_lock(Path(root),'upgrade'))
            if args.rollback:
                replacement=rollback(roots[0],args.rollback); print(f'ROLLBACK {roots[0]} (replaced version retained at {replacement})'); return 0
            with tempfile.TemporaryDirectory(prefix='sula-release-') as temp:
                revision,source=export_revision(args.canonical,args.ref,temp); manifest=verify_release(source)
                print(f"release {manifest['tool_version']} convention {manifest['convention_version']} commit {revision}")
                blocked=[root for root in roots if dirty_target(root)]
                if blocked:
                    for root in blocked: print(f'BLOCKED uncommitted tooling changes: {root}',file=sys.stderr)
                    return 2
                conflicts = [(root,incompatible_files(root,manifest)) for root in roots]
                conflicts = [(root,files) for root,files in conflicts if files]
                if conflicts:
                    for root,files in conflicts:
                        print(f"BLOCKED unknown tooling modifications: {root}: {', '.join(files)}",file=sys.stderr)
                    return 2
                staged=[]; activated=[]
                try:
                    for root in roots:
                        stage=stage_release(root,source,manifest); staged.append((root,stage)); print(f'PREPARED {root}')
                    if args.check: return 0
                    for root,stage in staged:
                        backup=activate(root,stage); activated.append((root,backup)); print(f'UPDATED {root} backup={backup}')
                    return 0
                except BaseException:
                    for root,backup in reversed(activated):
                        try: rollback(root,backup); print(f'ROLLED BACK {root}',file=sys.stderr)
                        except Exception as exc: print(f'ROLLBACK FAILED {root}: {exc}',file=sys.stderr)
                    raise
                finally:
                    for _,stage in staged:
                        if stage.exists(): shutil.rmtree(stage,ignore_errors=True)
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        print(f'upgrade failed: {exc}',file=sys.stderr); return 2

if __name__=='__main__': raise SystemExit(main())
