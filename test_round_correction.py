import pytest
from staging import populate
from lifecycle import LifecycleStore

def test_round_correction(tmp_path):
 db=tmp_path/'test.db'; populate(db); s=LifecycleStore(db); y='2099'
 try:
  s.close(y); s.reveal(y)
  p=s.public(y)[0]['picks']['BUF-O']; g='TEST-DIV-001'
  s.record(y,g,'WC','BUF','DEN',p,{'rushing_yards':100})
  before=s.standings(y)
  with pytest.raises(ValueError): s.record(y,g,'DIV','BUF','DEN',p,{'rushing_yards':100})
  s.record(y,g,'DIV','BUF','DEN',p,{'rushing_yards':100},allow_round_change=True)
  after=s.standings(y)
  assert any(x['rounds']['WC']>0 for x in before)
  for a,b in zip(after,before):
   assert a['name']==b['name'] and a['total']==b['total']
   assert a['rounds']['DIV']==b['rounds']['WC'] and a['rounds']['WC']==0
  with pytest.raises(ValueError): s.record(y,g,'DIV','DEN','BUF',p,{},allow_round_change=True)
 finally: s.db.close()
