import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('sync_reviewed', Path(__file__).with_name('sync-reviewed-tex.py'))
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class ReviewedSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = self.root / 'target'
        self.target.mkdir()
        (self.target / 'A123').mkdir()
        self.config = {'target': str(self.target), 'pdf_roots': [str(self.root / 'pdf')],
                       'inventory': str(self.root / 'inventory.json'),
                       'snapshots': str(self.root / 'snapshots'), 'aliases': {}, 'split_counts': {}}
        self.projects = {}

    def pdf(self, stem, unit='U1', batch='A123'):
        p = self.root / 'pdf' / unit / batch / (stem + '.pdf')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'pdf-' + stem.encode())

    def tex(self, name, unit='U1', folder='已审核/A123 张三', content=b'reviewed'):
        path = folder + '/' + name
        p = self.root / 'snapshots' / unit / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        entry = {'path': path, 'oid': hashlib.sha1(b'blob ' + str(len(content)).encode() + b'\0' + content).hexdigest()}
        self.projects.setdefault(unit, {'unit': unit, 'commit': 'snapshot', 'files': []})['files'].append(entry)

    def plan(self):
        Path(self.config['inventory']).write_text(json.dumps(list(self.projects.values())))
        return sync.build_plan(self.config)

    def test_cross_unit_completeness_and_decorated_names(self):
        self.pdf('scan_001')
        self.pdf('scan_002', 'U3')
        self.tex('已审核，scan_001.optimized.tex')
        self.assertFalse(self.plan()['batches'][0]['complete'])
        self.tex('已审核scan_002 李四.tex', 'U3')
        plan = self.plan()
        self.assertTrue(plan['batches'][0]['complete'])
        self.assertEqual(sync.apply_plan(plan)['copied'], 2)
        self.assertEqual(sync.apply_plan(plan)['copied'], 0)
        self.assertEqual({p.name for p in (self.target / 'A123').iterdir()}, {'scan_001.tex', 'scan_002.tex'})

    def test_equal_count_with_wrong_identity_is_blocked(self):
        self.pdf('scan_001')
        self.pdf('scan_002')
        self.tex('scan_001.tex')
        self.tex('scan_0010.tex')
        b = self.plan()['batches'][0]
        self.assertFalse(b['complete'])
        self.assertEqual(b['reviewed_pdf_count'], 1)
        self.assertTrue(b['issues'])

    def test_split_parts_must_be_complete(self):
        self.pdf('scan')
        self.config['split_counts'] = {'scan': 2}
        self.tex('scan_part1.tex')
        self.tex('已审核scan_part2.tex', folder='待审核/A123')
        self.assertFalse(self.plan()['batches'][0]['complete'])
        self.tex('scan_part2.tex')
        b = self.plan()['batches'][0]
        self.assertTrue(b['complete'])
        self.assertEqual((b['pdf_count'], b['tex_count']), (1, 2))

    def test_explicit_review_confirmation_is_scoped_to_project_and_file(self):
        self.pdf('scan')
        self.tex('scan.tex', folder='待审核/A123')
        self.assertFalse(self.plan()['batches'][0]['complete'])
        self.config['reviewed_files'] = {'U3': ['待审核/A123/scan.tex']}
        self.assertFalse(self.plan()['batches'][0]['complete'])
        self.config['reviewed_files'] = {'U1': ['待审核/A123/scan.tex']}
        plan = self.plan()
        self.assertTrue(plan['batches'][0]['complete'])
        self.assertEqual(plan['batches'][0]['files'][0]['review_basis'], 'user_confirmation')
        self.assertEqual(plan['batches'][0]['files'][0]['overleaf_path'], '待审核/A123/scan.tex')
        self.pdf('other')
        self.tex('other.tex', folder='待审核/A123')
        self.assertFalse(self.plan()['batches'][0]['complete'])

    def test_alias_is_explicit_and_numbered_suffix_stays_distinct(self):
        (self.target / 'A123-01').mkdir()
        self.pdf('scan', batch='A132')
        self.tex('scan.tex')
        self.assertFalse(self.plan()['batches'][0]['complete'])
        self.config['aliases'] = {'A132': 'A123'}
        self.assertTrue(self.plan()['batches'][0]['complete'])
        self.assertEqual(sync.match_batch('A123-01 张三', {'A123', 'A123-01'}, {}), 'A123-01')
        self.assertIsNone(sync.match_batch('A123-01', {'A123'}, {}))

    def test_snapshot_and_destination_changes_are_detected(self):
        self.pdf('scan')
        self.tex('scan.tex')
        plan = self.plan()
        dest = self.target / 'A123' / 'scan.tex'
        dest.write_bytes(b'local correction')
        with self.assertRaises(ValueError):
            sync.apply_plan(plan)
        self.assertEqual(dest.read_bytes(), b'local correction')
        self.assertFalse(self.plan()['batches'][0]['complete'])
        source = Path(plan['batches'][0]['files'][0]['source'])
        source.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.plan()

    def test_conflicting_reviewed_versions_are_not_chosen_arbitrarily(self):
        self.pdf('scan')
        self.tex('scan.tex', content=b'one')
        self.tex('已审核scan.tex', content=b'two')
        b = self.plan()['batches'][0]
        self.assertFalse(b['complete'])
        self.assertEqual(b['issues'][0]['kind'], 'conflicting_versions')


if __name__ == '__main__':
    unittest.main()
