import unittest
from bdl_adapter import Client
class TeamTest(unittest.TestCase):
    def test_resolution(self):
        c=Client(key='test')
        c.page=lambda p,e: {'data':[{'id':1,'abbreviation':'JAC'},{'id':2,'abbreviation':'BUF'}],'meta':{}}
        self.assertEqual(c.team_ids(['JAX','BUF']),{'JAX':'1','BUF':'2'})
        with self.assertRaises(ValueError): c.team_ids(['SEA'])
        c.page=lambda p,e: {'data':[{'id':1,'abbreviation':'JAC'},{'id':2,'abbreviation':'JAX'}],'meta':{}}
        with self.assertRaises(ValueError): c.team_ids(['JAX'])
