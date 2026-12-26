"""Exercise the standings renderer with fictional picks, independent of the database."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node required for standings rendering")
class StandingsPicks(unittest.TestCase):
    def test_confirmed_results_and_corrections(self):
        html = Path(__file__).with_name("production.html").read_text()
        renderer = html[html.index("function playoffPicks("):html.index("function standingsBoard(")]
        subprocess.run(["node", "-"], input=renderer + """
const assert = require('node:assert/strict');
const esc = s=>s.replaceAll('<','&lt;');
const OFF = ['QB','RB','WR','TE'];
const conf = t=>['BUF','KC'].includes(t)?'AFC':'NFC';
const entry = {predictions:['BUF','SEA'],players:[
  ['BUF','QB'],['SEA','DB'],['KC','DL'],['PHI','WR']
].map(([team,pos])=>({team,pos,name:'<'+pos,kind:'power'}))};
entry.players.push({team:'BUF',pos:'QB',name:'Standard',kind:'standard'});
const game = {round:'CONF',home:'SEA',away:'PHI',home_score:10,away_score:20};
for(const status of ['scheduled','live','halftime','reported','unknown']){
  assert.doesNotMatch(playoffPicks([{...game,status}],[])(entry).join(''),/eliminated|finalist/);
}
const final = {...game,status:'final'};
const [teams,players] = playoffPicks([final],[])(entry);
assert.match(teams,/eliminated[^>]*><span>SEA/);
assert.match(players,/eliminated[^>]*><span>&lt;DB/);
assert.doesNotMatch(players,/Standard/);
assert.match(players,/&lt;WR.*&lt;DB.*&lt;QB.*&lt;DL/);
const corrected = {...final,home_score:24};
const sb = {...final,round:'SB',away:'BUF'};
const [picks,power] = playoffPicks([corrected,sb],['BUF','SEA'])(entry);
assert.equal(picks.match(/board-pick finalist/g).length,2);
assert.doesNotMatch(picks,/eliminated/);
assert.match(power,/eliminated[^>]*><span>&lt;WR/);
assert.match(power,/finalist[^>]*><span>&lt;DB/);
""", text=True, check=True)
