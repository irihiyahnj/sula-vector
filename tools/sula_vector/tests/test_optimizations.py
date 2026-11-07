"""Failure-injection and compatibility checks for the 2026-11 reliability changes."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
TOOLS=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(TOOLS))
from append import append_fragment,publish
from catalog import rule_hash
from render import Fragment,load_report,view_doctor,render_for_agent,rules_heads
from turn import ensure_local_only,redact

class OptimizationTests(unittest.TestCase):
 def setUp(self):
  self.root=Path(tempfile.mkdtemp()).resolve(); self.fragments=self.root/'fragments'; self.fragments.mkdir()
 def tearDown(self): shutil.rmtree(self.root)
 def call(self,name,*args,stdin=None):
  return subprocess.run([sys.executable,str(TOOLS/name),str(self.root),*args],input=stdin,capture_output=True,text=True)
 def git(self,*args): return subprocess.run(['git','-C',str(self.root),*args],capture_output=True,text=True)
 def test_transcript_secret_short_values_and_local_permissions(self):
  text='密码是 736201，口令：abc，password=1234 token=xy max_tokens=1024'
  redacted,count=redact(text)
  for value in ['736201','abc','1234','token=xy']: self.assertNotIn(value,redacted)
  self.assertIn('max_tokens=1024',redacted); self.assertEqual(count,4)
  self.git('init','-q')
  r=subprocess.run([sys.executable,str(TOOLS/'turn.py'),str(self.root)],input='## User\nhi\n## Reply\nhello',
                   capture_output=True,text=True,preexec_fn=lambda:os.umask(0))
  self.assertEqual(r.returncode,0,r.stderr)
  f=next(self.fragments.glob('*--transcript-*')); self.assertEqual(f.stat().st_mode & 0o777,0o600)
 def test_git_missing_timeout_and_reverse_ignore_fail_closed(self):
  target=self.fragments/'2026-01-01T00-00-00Z--transcript-a.md'
  with patch('turn.shutil.which',return_value=None):
   with self.assertRaisesRegex(RuntimeError,'git is unavailable'): ensure_local_only(self.root,target)
  self.git('init','-q')
  with patch('turn.subprocess.run',side_effect=subprocess.TimeoutExpired('git',30)):
   with self.assertRaisesRegex(RuntimeError,'cannot confirm'): ensure_local_only(self.root,target)
  (self.root/'.gitignore').write_text('fragments/*--transcript-*\n!fragments/*\n')
  self.assertNotEqual(self.call('turn.py',stdin='secret').returncode,0)
  self.assertFalse(list(self.fragments.glob('*--transcript-*')))
 def test_actual_target_not_a_hypothetical_probe_controls_ignore(self):
  self.git('init','-q')
  from datetime import datetime,timezone
  year=datetime.now(timezone.utc).strftime('%Y')
  (self.root/'.gitignore').write_text('fragments/*--transcript-*\n!fragments/'+year+'-*--transcript-*\n')
  r=self.call('turn.py',stdin='local only')
  self.assertNotEqual(r.returncode,0); self.assertIn('would track',r.stderr)
  self.assertFalse(list(self.fragments.glob('*--transcript-*')))
 def test_existing_tracked_transcript_prevents_recording(self):
  self.git('init','-q')
  target=self.fragments/'2026-01-01T00-00-00Z--transcript-legacy.md'
  target.write_text('---\nkind: transcript\n---\nold\n'); self.git('add','-f',str(target))
  r=self.call('turn.py',stdin='new'); self.assertNotEqual(r.returncode,0); self.assertIn('already tracked',r.stderr)
 def test_v2_metadata_and_body_integrity_and_legacy_scalars(self):
  f=append_fragment(self.fragments,'fact',{'kind':'fact','summary':'before'},'line one\n\n  line two\n')
  frags,issues=load_report(self.fragments); self.assertEqual(issues,[]); self.assertEqual(frags[0].body,'line one\n\n  line two\n')
  f.write_text(f.read_text().replace('summary: before','summary: after'))
  frags,issues=load_report(self.fragments); self.assertFalse(frags); self.assertEqual(issues[0].code,'incomplete-fragment')
  f.unlink()
  old=self.fragments/'2026-01-01T00-00-00Z--legacy.md'; old.write_text('---\nkind: fact\nrefs: symbolic:one\ntags: abc\n---\nold\n')
  frags,issues=load_report(self.fragments); self.assertEqual(frags[0].refs,['symbolic:one']); self.assertEqual(frags[0].tags,['abc'])
  with self.assertRaises(ValueError): append_fragment(self.fragments,'bad',{'kind':'fact','refs':'abc'},'body')
  with self.assertRaises(ValueError): append_fragment(self.fragments,'bad',{'kind':'fact','sha256':'forged'},'body')
 def test_invalid_v2_schema_and_reference_cycle_are_diagnosed(self):
  bad=self.fragments/'2026-01-01T00-00-00Z--bad.md'; publish(bad,'---\nkind: fact\nrefs: wrong\n---\nbody\n')
  frags,problems=load_report(self.fragments); self.assertEqual(problems[0].code,'invalid-metadata')
  a=Fragment(id='a',time='',kind='fact',refs=['b']); b=Fragment(id='b',time='',kind='fact',refs=['a'])
  self.assertIn('reference-cycle',view_doctor([a,b],[])['by_code'])
 def test_rule_concurrency_and_expected_head_conflicts(self):
  sheet=self.root/'sheet'; sheet.write_text('## A\n- first\n- second\n')
  self.assertEqual(self.call('rules.py','set','--from',str(sheet),'--why','initial').returncode,0)
  head=rules_heads(load_report(self.fragments)[0])[0].id
  def add(n): return self.call('rules.py','add','--section','A','--why','concurrent',f'new {n}')
  with ThreadPoolExecutor(max_workers=8) as pool: results=list(pool.map(add,range(8)))
  self.assertTrue(all(x.returncode==0 for x in results),[x.stderr for x in results])
  [current]=rules_heads(load_report(self.fragments)[0]); self.assertTrue(all(f'- new {i}' in current.body for i in range(8)))
  r=self.call('rules.py','edit','--match','first','--expect-head',head,'--why','stale','changed')
  self.assertNotEqual(r.returncode,0); self.assertIn('head conflict',r.stderr)
  self.assertTrue(view_doctor(*load_report(self.fragments))['ok'])
 def test_safe_multiline_inputs_and_idempotent_note_and_turn(self):
  session='2026-01-01T00:00:00Z#'+str(uuid4()); turn=str(uuid4()); body='中\n`do not execute` $HOME\n'
  args=('--kind','decision','--session',session,'--turn-id',turn,'--idempotency-key','op1')
  a=self.call('note.py',*args,stdin=body); b=self.call('note.py',*args,stdin=body)
  self.assertEqual(a.returncode,0,a.stderr); self.assertIn('already recorded',b.stdout)
  self.assertEqual(len(list(self.fragments.glob('*--decision-*'))),1)
  self.assertEqual(load_report(self.fragments)[0][0].body,body)
  self.assertNotEqual(self.call('note.py',*args,stdin='different').returncode,0)
  a=self.call('turn.py','--since',session,'--turn-id',turn,stdin=body)
  b=self.call('turn.py','--since',session,'--turn-id',turn,stdin=body)
  self.assertEqual(a.returncode,0,a.stderr); self.assertIn('already recorded',b.stdout)
  self.assertEqual(len(list(self.fragments.glob('*--transcript-*'))),1)
  self.assertNotEqual(self.call('turn.py','--since',session,'--turn-id',turn,stdin='different').returncode,0)
 def test_scope_safe_fallback_and_catalog_selection(self):
  body='## Scope\n- always\n- storage only\n'; head=append_fragment(self.fragments,'rules',{'kind':'rules'},body)
  catalog={'version':1,'rules':[{'id':'a','text_hash':rule_hash('- always'),'scope':['core'],'source_refs':[]}, {'id':'b','text_hash':rule_hash('- storage only'),'scope':['storage'],'source_refs':[]}]}
  fs,_=load_report(self.fragments); self.assertIn('storage only',render_for_agent(fs,scopes=['desktop']))
  append_fragment(self.fragments,'annotation',{'kind':'annotation','refs':[head.stem],'rule_catalog_for':head.stem},json.dumps(catalog))
  fs,_=load_report(self.fragments)
  self.assertIn('storage only',render_for_agent(fs,scopes=['unknown']))
  # core is always retained; the requested known scope is included.
  self.assertIn('always',render_for_agent(fs,scopes=['storage']))
 def test_recall_pagination_and_combined_filters(self):
  for n in range(45): append_fragment(self.fragments,'decision',{'kind':'decision','summary':f'item {n}','topic':['sample']},'shared body')
  def query(offset):
   return subprocess.run([sys.executable,str(TOOLS/'skills/recall.py'),'--project-root',str(self.root),'--topic','sample','--kind','decision','--limit','20','--offset',str(offset),'--json','shared'],capture_output=True,text=True)
  pages=[json.loads(query(i).stdout) for i in (0,20,40)]; ids=[item['id'] for page in pages for item in page['items']]
  self.assertEqual([p['shown'] for p in pages],[20,20,5]); self.assertEqual(len(set(ids)),45); self.assertEqual(pages[0]['total'],45); self.assertIsNone(pages[-1]['next_offset'])

if __name__=='__main__': unittest.main()
