import copy,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import auto_update as a
from activate_update import json_bytes
from persist_draft import manifest
from validate_data import read

class AutoTests(unittest.TestCase):
    def setUp(self):
        (ROOT/'private').mkdir(exist_ok=True);self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'private');self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.out=self.root/'run';self.store=Mock()
        self.d=read(ROOT/'examples/synthetic-dataset.json');self.d['datasetStatus']='draft';self.d['sources'][0]['provider']='F1DB';e=self.d['events'][0];e.update(status='scheduled',externalEventId='f1db:race-1',grandPrixKey='f1db:gp');e['sessions'][0].update(status='scheduled',results=[])
        self.raw=json_bytes(self.d);self.tag={'tag':'v2026.21.0','sha256':'a'*64};self.head='1'*40;self.store.load.return_value=(self.head,self.raw,manifest(self.raw,self.tag,None));self.store.save.return_value='2'*40
        self.oldpatch=patch.object(a,'approved_baseline',return_value=('3'*40,self.head,self.d,{}));self.oldpatch.start();self.addCleanup(self.oldpatch.stop)
        self.latest=patch.object(a,'latest',return_value=self.tag);self.mock_latest=self.latest.start();self.addCleanup(self.latest.stop)
    def test_same_tag_no_download_no_write(self):
        with patch.object(a,'prepare') as p,patch.object(a,'review') as r:
            result=a.run(self.store,self.out,persist=True);p.assert_not_called();r.assert_not_called();self.store.save.assert_not_called();self.assertEqual(result['status'],'NO_CHANGE')
    def test_regression_before_download(self):
        self.mock_latest.return_value={'tag':'v2026.20.0','sha256':'a'*64}
        with patch.object(a,'prepare') as p,self.assertRaises(ValueError):a.run(self.store,self.out);p.assert_not_called()
        self.store.save.assert_not_called()
    def test_same_tag_different_hash(self):
        self.mock_latest.return_value={'tag':self.tag['tag'],'sha256':'b'*64}
        with patch.object(a,'prepare') as p,self.assertRaises(ValueError):a.run(self.store,self.out)
        p.assert_not_called();self.store.save.assert_not_called()
    def test_source_unavailable(self):
        self.mock_latest.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):a.run(self.store,self.out)
        self.store.save.assert_not_called();self.assertEqual(read(self.out/'summary.json')['status'],'BLOCKED')
    def test_stale_parent(self):
        with self.assertRaises(ValueError):a.run(self.store,self.out,expected_parent='4'*40)
        self.mock_latest.assert_not_called();self.store.save.assert_not_called()
    def test_changed_asset_between_jobs(self):
        with self.assertRaises(ValueError):a.run(self.store,self.out,expected_tag='v2026.22.0')
        self.store.save.assert_not_called()
    def prepare_new(self):
        self.mock_latest.return_value={'tag':'v2026.22.0','sha256':'b'*64};new=copy.deepcopy(self.d);new['events'][0]['date']='2026-02-01';raw=json_bytes(new)
        def prepare(base,output,cache,**kw):
            output.mkdir();(output/'candidate.json').write_bytes(raw);return {'status':'draft_ready','publicationAuthorized':False,'candidateSha256':a.sha(raw),'release':{'result':'DOWNLOADED'}}
        return prepare
    def test_new_read_only_candidate(self):
        with patch.object(a,'prepare',side_effect=self.prepare_new()),patch.object(a,'review',return_value={'status':'BLOCKED','checks':[]}):
            r=a.run(self.store,self.out);self.assertEqual(r['status'],'DRAFT_REVIEW_REQUIRED');self.assertFalse(r['publicationAuthorized']);self.store.save.assert_not_called()
    def test_new_persist_draft_only(self):
        with patch.object(a,'prepare',side_effect=self.prepare_new()),patch.object(a,'review',return_value={'status':'BLOCKED','checks':[]}):
            r=a.run(self.store,self.out,persist=True);self.assertTrue(r['persisted']);self.assertFalse(self.store.save.call_args.args[1]['publicationAuthorized']);self.assertEqual(self.store.save.call_args.args[1]['independentVerification'],'pending')
    def test_partial_import_no_write(self):
        self.mock_latest.return_value={'tag':'v2026.22.0','sha256':'b'*64}
        with patch.object(a,'prepare',side_effect=ValueError('corrupt archive')),self.assertRaises(ValueError):a.run(self.store,self.out,persist=True)
        self.store.save.assert_not_called()
    def test_pending_draft_rechecked_without_download(self):
        with patch.object(a,'approved_baseline',return_value=('3'*40,'4'*40,self.d,{})),patch.object(a,'prepare') as p,patch.object(a,'review',return_value={'status':'BLOCKED','checks':[]}):
            r=a.run(self.store,self.out);p.assert_not_called();self.assertEqual(r['status'],'DRAFT_REVIEW_REQUIRED')
    def test_write_cli_refused_without_owner_switch(self):
        with patch.dict(os.environ,{'F1_DRAFT_PERSIST_ENABLED':'false'},clear=False),patch.object(sys,'argv',['auto_update.py','--output',str(self.out),'--persist-draft']),patch.object(a,'Store') as st:
            self.assertEqual(a.main(),1);st.assert_not_called()
if __name__=='__main__':unittest.main()
