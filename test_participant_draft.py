import unittest,time
from lifecycle import LifecycleStore
class DraftTest(unittest.TestCase):
 def test_recovery(self):
  s=LifecycleStore(':memory:'); teams='BUF BAL CIN CLE DEN HOU KC PHI DAL NYG SEA SF LAR DET'.split(); s.create('2025',time.time()+3600,teams,[dict(id='p',name='Player',team='BUF',pos='QB')]); a=s.invite('2025','A'); b=s.invite('2025','B')
  self.assertEqual(s.save_draft(a,{'BUF-O':'p'},{'AFC':'BUF'},0)['revision'],1)
  self.assertEqual(s.read_draft(a)['picks'],{'BUF-O':'p'}); self.assertEqual(s.read_draft(b)['picks'],{}); self.assertEqual(s.public('2025'),[])
  with self.assertRaises(PermissionError): s.read_draft('bad')
  with self.assertRaises(ValueError): s.save_draft(a,{}, {},0)
  with self.assertRaises(ValueError): s.save_draft(a,{'bad':'p'}, {},1)
  s.close('2025')
  with self.assertRaises(ValueError): s.save_draft(a,{}, {},1)
  s.db.close()
