import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from .prepare_bundle import prepare
from .evidence import EvidenceError

class BundlePreparationTests(unittest.TestCase):
    def test_prepare_and_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'agent'; root.mkdir()
            archive=Path(temp)/'bundle.zip'
            with ZipFile(archive,'w') as z:
                z.writestr('b_reproduction/experiment_manifest.json','{}')
            result=prepare(root,archive)
            self.assertTrue((result/'experiment_manifest.json').exists())
            self.assertEqual(prepare(root,archive),result)

    def test_reject_path_traversal_before_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'agent'; root.mkdir()
            archive=Path(temp)/'bundle.zip'
            with ZipFile(archive,'w') as z:
                z.writestr('b_reproduction/experiment_manifest.json','{}')
                z.writestr('../outside.txt','must not be written')
            with self.assertRaisesRegex(EvidenceError,'Unsafe'):
                prepare(root,archive)
            self.assertFalse((Path(temp)/'outside.txt').exists())
            self.assertFalse((root/'b_reproduction').exists())
