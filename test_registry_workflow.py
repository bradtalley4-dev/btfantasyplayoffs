import tempfile, unittest
from pathlib import Path
from registry_workflow import approve, merged
class RegistryWorkflow(unittest.TestCase):
    def test_reuse_and_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'db'
            with self.assertRaises(ValueError): approve(path,'123','00-123',False)
            approve(path,'123','00-123',True)
            self.assertEqual(merged(path,{'456':'00-456'}),{'123':'00-123','456':'00-456'})
            with self.assertRaises(ValueError): merged(path,{'123':'00-456'})
            with self.assertRaises(ValueError): merged(path,{'456':'00-123'})
            self.assertEqual(merged(path,{}),{'123':'00-123'})
