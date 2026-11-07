#!/usr/bin/env python3
"""Read-only, separate structure/maintenance/persistence status; never asserts backups from Git HEAD alone."""
import argparse,json,subprocess,sys
from pathlib import Path
from render import load_report,view_doctor,rules_heads,sheet_rules,topics,supersession_map,open_directions
from catalog import catalog_for

p=argparse.ArgumentParser(description=__doc__); p.add_argument('root'); p.add_argument('--json',action='store_true'); p.add_argument('--probe-remotes',action='store_true'); args=p.parse_args()
root=Path(args.root).resolve(); frags,problems=load_report(root/'fragments'); doctor=view_doctor(frags,problems)
heads=rules_heads(frags); catalog=catalog_for(frags,heads[0]) if len(heads)==1 else None
superseded=supersession_map(frags); directory,_=topics(frags)
by_title={}
for f in frags:
 if f.kind in {'decision','assessment','correction'} and f.id not in superseded:
  title=str(f.get('summary','')).strip()
  if title: by_title.setdefault(title,[]).append(f.id)
duplicates=[{'title':k,'ids':v} for k,v in by_title.items() if len(v)>1]
missing=sum(not r.get('source_refs') or r.get('source_quality','').endswith('reason-unverified') for r in catalog['rules']) if catalog else None
citations_superseded=[r['id'] for r in catalog['rules'] if any(ref in superseded for ref in r.get('source_refs',[]))] if catalog else []
maintenance={'open_directions':[{'id':f.id,'summary':f.get('summary','')} for f in open_directions(frags)],
 'topics':len(directory),'singleton_topics':sum(n==1 for _,n in directory),'duplicate_titles_for_review':duplicates,
 'rule_catalog_present':bool(catalog),'rules_missing_reason_evidence':missing,'rule_ids_citing_superseded':citations_superseded,
 'rules_unverified':sum(not r.get('last_verified') for r in catalog['rules']) if catalog else None}
def git(*argv):
 try:
  r=subprocess.run(['git','-C',str(root),*argv],capture_output=True,text=True,timeout=10)
  return r.stdout.strip() if r.returncode==0 else None
 except (OSError,subprocess.SubprocessError): return None
status=git('status','--porcelain=v1','--untracked-files=all')
remotes=git('remote')
head=git('rev-parse','HEAD')
remote_status=[]
for name in (remotes or '').splitlines():
 entry={'name':name,'synchronization':'not probed'}
 if args.probe_remotes:
  value=git('ls-remote',name,'HEAD')
  remote_hash=value.split()[0] if value else None
  entry.update(remote_head=remote_hash,synchronization=('unknown' if not remote_hash or not head else 'head matches' if head==remote_hash else 'head differs'))
 remote_status.append(entry)
checks=[f for f in frags if f.get('event')=='backup-restore-check']
last=checks[-1] if checks else None
persist={'git_available':status is not None,'uncommitted_entries':len(status.splitlines()) if status is not None and status else (0 if status=='' else None),
 'untracked_entries':sum(x.startswith('?? ') for x in status.splitlines()) if status is not None else None,
 'last_commit':git('log','-1','--format=%H %cI %s'),'remotes':remote_status,
 'last_restore_check':{'time':last.time,'id':last.id,'summary':last.get('summary',''),'scope':last.get('backup_scope','')} if last else None,
 'note':'HEAD comparison never covers untracked files or proves a usable backup; local transcripts are separate.'}
result={'structure':doctor,'maintenance':maintenance,'persistence':persist}
if args.json: print(json.dumps(result,ensure_ascii=False,indent=2))
else:
 print(f"Structure: {doctor['fragments']} fragments; {len(doctor['problems'])} problems")
 print(f"Maintenance: {maintenance['topics']} topics, {maintenance['singleton_topics']} singleton topics, {len(duplicates)} duplicate-title groups for review; {missing if missing is not None else 'unknown'} rules without verified reason evidence")
 print(f"Persistence: {persist['uncommitted_entries']} uncommitted entries, {persist['untracked_entries']} untracked, {len(remote_status)} remotes; last restore: {persist['last_restore_check'] or 'not recorded'}")
 for remote in remote_status: print(f"  {remote['name']}: {remote['synchronization']}")
 print('  '+persist['note'])
