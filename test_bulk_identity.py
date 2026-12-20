import unittest,tempfile,os
from registry_workflow import approve_bulk,merged
class BulkIdentityTest(unittest.TestCase):
 def test_atomic(self):
  with tempfile.TemporaryDirectory() as d:
   p=os.path.join(d,'test.db'); a=dict(provider_id='1',reference_id='00-a'); b=dict(provider_id='2',reference_id='00-b')
   with self.assertRaises(ValueError): approve_bulk(p,[a],False)
   self.assertEqual(approve_bulk(p,[a],True)['new'],1)
   with self.assertRaises(ValueError): approve_bulk(p,[b,dict(provider_id='3',reference_id='00-a')],True)
   self.assertEqual(merged(p,{}),{'1':'00-a'})
   self.assertEqual(approve_bulk(p,[a,b],True)['new'],1)
