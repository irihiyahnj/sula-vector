"""Release completeness, staging and failure recovery (temporary projects only)."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
TOOLS=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(TOOLS))
import upgrade

class ReleaseTests(unittest.TestCase):
 def setUp(self):
  self.temp=Path(tempfile.mkdtemp()).resolve(); self.source=self.temp/'source'; shutil.copytree(TOOLS,self.source,ignore=shutil.ignore_patterns('__pycache__','evaluation'))
  self.root=self.temp/'project'; (self.root/'fragments').mkdir(parents=True); (self.root/'tools'/'sula_vector').mkdir(parents=True)
  (self.root/'tools'/'sula_vector'/'custom.txt').write_text('preserve')
 def tearDown(self): shutil.rmtree(self.temp)
 def test_manifest_rejects_missing_and_modified_files_before_install(self):
  upgrade.verify_release(self.source)
  (self.source/'tests'/'test_recall.py').unlink()
  with self.assertRaisesRegex(ValueError,'missing or mismatched'): upgrade.verify_release(self.source)
  self.assertEqual((self.root/'tools'/'sula_vector'/'custom.txt').read_text(),'preserve')
 def test_staging_activation_and_rollback_preserve_local_extras(self):
  manifest=upgrade.verify_release(self.source); stage=upgrade.stage_release(self.root,self.source,manifest)
  self.assertFalse((self.root/'tools'/'sula_vector'/'render.py').exists())
  backup=upgrade.activate(self.root,stage)
  self.assertTrue((self.root/'tools'/'sula_vector'/'tests'/'test_recall.py').is_file())
  self.assertEqual((self.root/'tools'/'sula_vector'/'custom.txt').read_text(),'preserve')
  replacement=upgrade.rollback(self.root,backup)
  self.assertFalse((self.root/'tools'/'sula_vector'/'render.py').exists())
  self.assertTrue((replacement/'render.py').is_file())
 def test_interrupted_switch_restores_previous_tree(self):
  manifest=upgrade.verify_release(self.source); stage=upgrade.stage_release(self.root,self.source,manifest)
  original=os.rename
  def fail_on_second(src,dst):
   if Path(src)==stage: raise OSError('injected interruption')
   return original(src,dst)
  with patch('upgrade.os.rename',side_effect=fail_on_second):
   with self.assertRaisesRegex(OSError,'injected'): upgrade.activate(self.root,stage)
  self.assertEqual((self.root/'tools'/'sula_vector'/'custom.txt').read_text(),'preserve')
 def test_unknown_tool_change_is_a_conflict(self):
  (self.root/'tools'/'sula_vector'/'render.py').write_text('local patch')
  self.assertIn('render.py',upgrade.incompatible_files(self.root,upgrade.verify_release(self.source)))
 def test_release_requires_a_pinned_ref(self):
  r=subprocess.run([sys.executable,str(TOOLS/'upgrade.py'),'--project-root',str(self.root)],capture_output=True,text=True)
  self.assertNotEqual(r.returncode,0); self.assertIn('--ref is required',r.stderr)
 def test_pinned_multi_project_failure_rolls_back_first_project(self):
  canonical=self.temp/'canonical'; (canonical/'tools').mkdir(parents=True)
  shutil.copytree(self.source,canonical/'tools'/'sula_vector')
  def git(*args): return subprocess.run(['git','-C',str(canonical),*args],check=True,capture_output=True,text=True)
  git('init','-q'); git('add','tools'); git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-qm','release')
  commit=git('rev-parse','HEAD').stdout.strip()
  second=self.temp/'second'; (second/'fragments').mkdir(parents=True); (second/'tools'/'sula_vector').mkdir(parents=True)
  (second/'tools'/'sula_vector'/'custom.txt').write_text('second')
  args=['upgrade.py','--canonical',str(canonical),'--ref',commit,'--project-root',str(self.root),'--project-root',str(second)]
  original=upgrade.activate; calls=[]
  def fail_second(root,stage):
   calls.append(root)
   if len(calls)==2: raise OSError('injected second-project failure')
   return original(root,stage)
  with patch('sys.argv',args), patch('upgrade.activate',side_effect=fail_second):
   self.assertEqual(upgrade.main(),2)
  self.assertEqual(len(calls),2)
  self.assertEqual((self.root/'tools'/'sula_vector'/'custom.txt').read_text(),'preserve')
  self.assertEqual((second/'tools'/'sula_vector'/'custom.txt').read_text(),'second')
  self.assertFalse((self.root/'tools'/'sula_vector'/'render.py').exists())
if __name__=='__main__': unittest.main()
