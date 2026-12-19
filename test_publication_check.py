import unittest
from publication_check import run
class PublicationCheck(unittest.TestCase):
 def test_lifecycle(self):
  result=run(); self.assertTrue(result['passed'],result)
