const availabilityNames={'IR-R':'Injured reserve (provider code IR-R, return unconfirmed)',IR:'Injured reserve',SUS:'Suspended',PUP:'Physically unable to perform',NFI:'Non-football injury or illness',RES:'Reserve (reason unconfirmed)',INA:'Inactive for the roster week',OUT:'Out',DOUB:'Doubtful',QUES:'Questionable',UNK:'Unverified designation'};
const leagueTime=t=>t?new Date(t*1000).toLocaleString():'unavailable';
function badge(p){
 if(!p?.status)return '';
 const label=availabilityNames[p.status]+' · '+(p.manual?'Commissioner':p.injury_source|| (p.report_week?'Report week '+p.report_week:'Roster'))+' · Updated '+leagueTime(p.status_at);
 return `<span class="availability ${esc(p.status)}" title="${esc(label)}" aria-label="${esc(label)}">${esc(p.status)}</span>`;
}
const statusNote='<details><summary>Availability and scoring guide</summary><p>'+Object.entries(availabilityNames).map(([k,v])=>badge({status:k})+' '+v).join(' ')+'</p><p>Roster-based IR, PUP and IR-R labels may be inferred from reserve codes. IR-R does not guarantee a return. Inactive players may return in a later week. Reports may be delayed. No label does not guarantee participation. All listed players remain selectable. Check before final submission. * Partial scores use only reported statistics.</p></details>';
const scoreText=n=>n==null?'—':fmt(n);
function researchRow(p){
 const weeks=[...(p.weekly||[])].sort((a,b)=>a.week-b.week);
 const scores=weeks.map(w=>w.points).filter(n=>n!=null);
 const recent=n=>scores.length?sum(scores.slice(-n))/Math.min(n,scores.length):null;
 const avg=p.reference_ppg;
 return {...p,weeks,metrics:[p.reference_games,avg,recent(3),recent(5),scores.length?Math.max(...scores):null,scores.length?Math.min(...scores):null,avg==null?null:avg*1.25]};
}
const metrics=['Games','Avg','Last 3','Last 5','High','Low','Power avg'];
function breakdown(p,w){
 const rows=Object.entries(w.values);
 function line([key,value]){
  const weight=p.weights?.[key];
  return '<div>'+esc(statLabel(key))+' · '+esc(value)+(weight==null?'':' × '+esc(weight)+' = <strong>'+fmt(Number(value)*weight)+'</strong>')+'</div>';
 }
 const zeroes=rows.filter(([,v])=>Number(v)===0);
 return '<details><summary>Breakdown</summary>'+rows.filter(([,v])=>Number(v)!==0).map(line).join('')+
  (zeroes.length?'<details><summary>Show all statistics</summary>'+zeroes.map(line).join('')+'</details>':'')+
  (w.missing.length?'<p>Unavailable · '+w.missing.map(k=>esc(statLabel(k))).join(', ')+'</p>':'')+
  '<p>Standard '+scoreText(w.points)+(w.missing.length?'*':'')+' · Power '+(w.points==null?'—':fmt(w.points*1.25))+'</p></details>';
}
function profile(players){
 const box=document.createElement('dialog');
 box.className='league-profile';
 box.innerHTML='<form method="dialog"><button>Close</button></form><h2>Regular season</h2>'+
 table(['Player',...metrics],players.map(p=>[esc(p.name)+badge(p),...p.metrics.map(scoreText)]))+
 players.map(p=>{
  const peak=Math.max(1,...p.weeks.map(w=>Math.abs(w.points)));
  return `<h3>${esc(p.name)} · ${esc(p.team)} · ${esc((p.positions||[p.pos]).join('/'))}${badge(p)}</h3>
   <p>Availability updated ${leagueTime(p.status_at)} · Stats imported ${leagueTime(p.research_at)}</p>`+
   (p.injury_source?'<p><strong>BALLDONTLIE · '+leagueTime(p.status_at)+'</strong> '+esc(p.injury_comment||'')+'</p>':'')+
   (p.weeks.length?'<div class="league-chart" aria-hidden="true">'+p.weeks.map(w=>
    `<div title="${scoreText(w.points)}" style="height:${Math.max(1,100*Math.abs(w.points)/peak)}%;background:${w.points<0?'#b21c2d':'#275481'}"><small>${esc(w.week)}</small></div>`).join('')+'</div>'+
   table(['Week','Team','Opponent','Points','Power','Reported stats'],p.weeks.map(w=>[
    esc(w.week),esc(w.team)||'—',esc(w.opponent)||'—',scoreText(w.points)+(w.missing.length?'*':''),w.points==null?'—':fmt(w.points*1.25),
    breakdown(p,w)])):'<p>No weekly records available.</p>');
 }).join('')+statusNote;
 document.body.append(box);
 box.onclose=()=>box.remove();
 box.showModal();
}
async function study(y){
 const {players}=await api('/api/research/'+y);
 return POOLS[y].map(p=>researchRow({...p,...(Object.hasOwn(players,p.id)?players[p.id]:{})}));
}
async function research(root,y,preview=null){
 root.innerHTML='<h2>Player research</h2><p>Loading player records…</p>';
 const players=preview?preview.players.map(researchRow):await study(y);
 if(!root.isConnected)return;
 const chosen=new Set();
 let sort=1, direction=-1;
 const filter=(id,title,list)=>`<select aria-label="${title}" id="${id}"><option value="">All ${title}</option>${list.map(v=>'<option>'+esc(v)+'</option>').join('')}</select>`;
 root.innerHTML=`<h2>Player research · ${esc(y)}</h2><section class="panel">
 ${preview?'<p><strong>Historical preview · 2026 default scoring</strong> · Week 18 rosters · '+preview.warnings+' roster warnings · No competition changes</p>':''}
 ${preview?.forced_coverage?'<p>Forced fumbles · Player weeks with an event '+esc(preview.forced_coverage.positive)+' · Reported zero '+esc(preview.forced_coverage.zero)+' · Missing '+esc(preview.forced_coverage.missing)+'</p>':''}
 ${preview?'<details><summary>Roster warning breakdown</summary>'+Object.entries(preview.warning_counts||{}).map(([k,n])=>esc(k)+' · '+n).join('<br>')+table(['Group','Player','Team','Reason'],(preview.warning_rows||[]).map(w=>[esc(w.group),esc(w.name||w.id),esc(w.team),esc(w.reason)]))+'</details>':''}
 <p>Regular season under this competition’s rules. Averages use recorded games, including partial scores (*). Missing weeks are excluded. Power average adds 25%.</p>${statusNote}
 <div class="league-tools"><input id="look" type="search" placeholder="Search players">
 ${filter('teamFilter','teams',[...new Set(players.map(p=>p.team))].sort())}
 ${filter('posFilter','positions',[...OFF,...DEF])}${filter('sideFilter','units',['Offense','Defense'])}
 ${filter('confFilter','conferences',['AFC','NFC'])}
 <label>Minimum games <input type="number" id="minGames" value="0" min="0" max="18" step="1"></label> <label><input id="healthy" type="checkbox"> Hide flagged players</label></div>
 <div class="league-tools"><button id="compare">Compare</button><button id="resetStudy">Reset</button><span id="found"></span></div></section><div id="studyRows" class="research-grid"></div>`;
 function draw(){
  const list=players.filter(p=>(p.reference_games??0)>=Number($('minGames').value)&&p.name.toLowerCase().includes($('look').value.trim().toLowerCase())&&
   (!$('teamFilter').value||$('teamFilter').value===p.team)&&
   (!$('confFilter').value||$('confFilter').value===conf(p.team))&&(!$('healthy').checked||!p.status)&&
   (p.positions||[p.pos]).some(pos=>(!$('posFilter').value||$('posFilter').value===pos)&&
    (!$('sideFilter').value||$('sideFilter').value===(OFF.includes(pos)?'Offense':'Defense'))));
  list.sort((a,b)=>{
   const x=a.metrics[sort],z=b.metrics[sort];
   if(sort===-1)return direction*a.name.localeCompare(b.name);
   return (x==null)-(z==null)||direction*(x-z)||a.name.localeCompare(b.name);
  });
  $('found').textContent=list.length+' players';
  $('compare').disabled=chosen.size<2;
  $('compare').textContent='Compare ('+chosen.size+'/4)';
  $('studyRows').innerHTML=table(['Pick',...['Player',...metrics].map((m,i)=>`<button data-sort="${i-1}">${m}${sort===i-1?direction>0?' ↑':' ↓':''}</button>`)],list.map((p,i)=>[
    `<input aria-label="Compare ${esc(p.name)}" type="checkbox" data-index="${i}" ${chosen.has(p)?'checked':chosen.size>=4?'disabled':''}>`,
    `<button data-profile="${i}">${esc(p.name)}${badge(p)}${p.partial?'*':''}</button> ${esc(p.team)} · ${esc((p.positions||[p.pos]).join('/'))}`,...p.metrics.map((v,j)=>j?scoreText(v):esc(v??'—'))]));
  $('studyRows').onclick=e=>{
   const d=e.target.closest('button,input')?.dataset;
   if(!d)return;
   if(d.profile!=null)return profile([list[d.profile]]);
   if(d.sort!=null){direction=sort===+d.sort?-direction:-1;sort=+d.sort}
   if(d.index!=null){const p=list[d.index];chosen.has(p)?chosen.delete(p):chosen.add(p)}
   draw();
  };
 }
 root.querySelector('section').oninput=draw;
 $('compare').onclick=()=>profile([...chosen]);
 $('resetStudy').onclick=preview?()=>research(root,y,preview):render;
 draw();
}

function leagueChat(root,season){
 const token=adminKey||inviteToken;
 root.className='panel league-chat';
 root.innerHTML='<h2>League chat</h2>';
 if(!token){root.append('Use your private invitation or connect as commissioner.');return}
 root.insertAdjacentHTML('beforeend',`<div class="league-tools" id="rooms"></div>
 <form hidden><div id="answer"></div><textarea maxlength="1500" rows="3" required placeholder="Write to your league" aria-label="Message"></textarea><button>Send</button></form>
 <p role="status" id="chatInfo"></p><div id="thread"></div>`);
 const form=root.querySelector('form'),input=form.querySelector('textarea');
 let channel='general',parent=null,busy=false,before=null;
 function reply(m){
  parent=m?.id??null;
  $('answer').textContent=m?'Replying to '+m.name+' ':'';
  if(m){
   const cancel=document.createElement('button');
   cancel.type='button';cancel.textContent='Cancel reply';cancel.onclick=()=>reply(null);
   $('answer').append(cancel);input.focus();
  }
 }
 async function run(action='read',extra={}){
  if(busy||!root.isConnected)return;
  busy=true;
  try{
   const r=await api('/api/league/chat',{season,channel,action,before,...extra},token);
   if(!root.isConnected)return;
   if(action==='send'){input.value='';reply(null)}
   const key='league-read-'+r.reader+'-';
   let lastRead={};
   try{
    if(!before&&!document.hidden)localStorage.setItem(key+channel,r.latest[channel]||0);
    for(const c of ['general','announcements'])lastRead[c]=Number(localStorage.getItem(key+c));
   }catch{}
   showUnread(r);
   $('rooms').innerHTML=['general','announcements'].map((c,i)=>
    `<button data-room="${c}" aria-pressed="${c===channel}">${i?'Announcements':'General'}${r.latest[c]>lastRead[c]?' • New':''}</button>`).join('');
   form.hidden=!!before||r.archived||(!r.admin&&channel==='announcements');
   $('chatInfo').textContent=before?'Reading older messages':r.archived?'Archived · read only':form.hidden?'Only the commissioner can post announcements.':'Private to this season · Newest first';
   const items=r.messages.map(m=>`<article class="${m.pinned?'chat-pin':''}"><strong>${m.admin?'★ Commissioner':esc(m.name)+' · Participant'}</strong> · ${leagueTime(m.at)} ${m.pinned?' · 📌 Pinned':''}
    ${m.reply?'<blockquote><strong>'+esc(m.reply_name)+'</strong><br>'+esc(m.reply)+'</blockquote>':''}<p>${esc(m.body)}</p>
    <div class="league-tools" data-id="${m.id}">${['👍','😂','🏈'].map(icon=>`<button data-emoji="${icon}" ${r.archived?'disabled':''}>${icon} ${m.reactions[icon]||''}</button>`).join('')}
    ${!form.hidden?'<button data-do="reply">Reply</button>':''}
    ${r.admin&&!r.archived?`<button data-do="pin">${m.pinned?'Unpin':'Pin'}</button><button data-do="remove">Remove</button>`:''}</div></article>`).join('');
   const html=(before?'<button data-do="latest">Latest</button>':'')+(items||'<p>No messages here yet.</p>')+(r.cursor?'<button data-do="older">Older messages</button>':'');
   if($('thread').innerHTML!==html)$('thread').innerHTML=html;
   $('thread').onclick=e=>{
    if(busy)return;
    const b=e.target.closest('button');
    if(!b)return;
    const id=Number(b.parentElement.dataset.id),act=b.dataset.do;
    if(act==='latest'||act==='older'){before=act==='latest'?null:r.cursor;run();return}
    if(act==='reply'){reply(r.messages.find(m=>m.id===id));return}
    if(act==='remove'&&!confirm('Remove this message for everyone?'))return;
    run(act||'react',{id,emoji:b.dataset.emoji});
   };
  }catch(e){if(root.isConnected)$('chatInfo').textContent=e.message}
  finally{busy=false}
 }
 $('rooms').onclick=e=>{
  const c=e.target.dataset.room;
  if(!busy&&c&&c!==channel&&(!input.value||confirm('Discard unsent message?'))){
   channel=c;before=null;reply(null);input.value='';form.hidden=true;$('thread').replaceChildren();run();
  }
 };
 form.onsubmit=async e=>{
  e.preventDefault();
  if(busy||form.hidden)return;
  input.readOnly=true;before=null;
  await run('send',{body:input.value,id:parent});
  input.readOnly=false;
 };
 run();
 const timer=setInterval(()=>{
  if(!root.isConnected)clearInterval(timer);
  else if(!document.hidden&&!before)run();
 },15000);
}

const originalLeagueRender=render;
render=function(){
 const y=$('year').value;
 if(y&&['Research','League chat'].includes(page)){
  ++requestVersion;++adminVersion;
  $('nav').innerHTML=mainNavigation();
  const root=document.createElement('div');
  $('main').replaceChildren(root);
  if(page==='Research')research(root,y).catch(e=>root.textContent=e.message);
  else leagueChat(root,y);
  return;
 }
 originalLeagueRender();
 if(page!=='Submit entry'||!official||official.season!==y)return;
 const pool=POOLS[y],picks=official.submitted?official.receipt?.picks:draft(y).picks;
 const flags=pool.filter(p=>p.status&&Object.values(picks||{}).includes(p.id));
 const note=document.createElement('section');
 note.className='panel';
 note.innerHTML='<button type="button">Research players</button>'+statusNote+
  (flags.length?'<p role="status">Check availability · '+flags.map(p=>esc(p.name)+badge(p)).join(' · ')+'</p>':'');
 note.querySelector('button').onclick=()=>go('Research');
 $('main').prepend(note);
 for(const el of document.querySelectorAll('select[data-slot]')){
  const p=pool.find(p=>p.id===el.value);
  if(!p)continue;
  el.parentElement.querySelector('strong').insertAdjacentHTML('beforeend',badge(p));
  const btn=document.createElement('button');
  btn.type='button';btn.textContent='Weekly scores · '+p.name;
  btn.onclick=async()=>{
   try{
    const list=await study(y);
    if(btn.isConnected)profile(list.filter(x=>x.id===p.id));
   }catch(e){btn.textContent=e.message}
  };
  const group=document.createElement('div');
  el.parentElement.before(group);group.append(el.parentElement,btn);
 }
};

const previousInfoAdmin=loadAdmin;
loadAdmin=async function(){
 await previousInfoAdmin();
 if(page!=='Commissioner'||!adminKey||!$('statFields')||$('infoPanel'))return;
 const season=$('year').value,box=document.createElement('section');
 box.className='panel';box.id='infoPanel';
 $('adminBody').append(box);
 box.innerHTML=`<h2>Availability and research</h2>
 <p>Refresh regular-season scores or latest-week injury reports from nflverse. Preview compares current injuries with the latest league-wide nflverse roster without saving. Applying a complete feed replaces prior BALLDONTLIE reports for the current competition. Missing matches fall back to roster or nflverse reports. Verify reports before relying on them. Manual designations take priority.</p>
 <div class="league-tools"><button data-task="research">Refresh weekly scores</button><button data-task="injuries">Refresh nflverse injuries</button>
 <button data-task="injury-preview">Preview BALLDONTLIE matches</button>
 <button data-task="bdl-injuries">Apply BALLDONTLIE injuries</button>
 <button data-task="injury-review">Last saved injury report</button></div><div id="injuryReview"></div>
 <div class="league-tools"><input type="search" id="infoSearch" placeholder="Team or player"><select id="infoPlayer" aria-label="Player"></select>
 <select id="infoCode" aria-label="Designation"><option value="auto">Use provider</option><option value="">Clear flag manually</option>${Object.keys(availabilityNames).filter(c=>c!=='UNK').map(c=>'<option>'+c+'</option>').join('')}</select>
 <button data-task="status">Save availability</button></div><p id="infoCurrent"></p><p id="infoResult" role="status"></p>`;
 function show(){
  const p=POOLS[season].find(p=>p.id===$('infoPlayer').value);
  $('infoCurrent').textContent=p?(p.status||'No flag')+' · '+(p.manual?'Manual':'Provider')+' · Updated '+leagueTime(p.status_at):'No matching player';
  $('infoCode').value=p?.manual?p.status:'auto';
 }
 function fill(){
  $('infoPlayer').replaceChildren(...POOLS[season].filter(p=>(p.team+' '+p.name).toLowerCase().includes($('infoSearch').value.toLowerCase())).map(p=>new Option(p.team+' · '+p.name+' · '+p.pos,p.id)));
  show();
 }
 if(/*REHEARSAL_ENABLED*/true){
  const button=document.createElement('button');
  const practice=document.createElement('section');
  practice.innerHTML='<h3>Participant entry rehearsal</h3><p>Use the 2025 playoff teams and Week 18 rosters with 2026 scoring. Two private links share a practice chat. Drafts, submissions and messages are isolated and expire after two hours or a server restart.</p><button type="button">Start entry rehearsal</button><div role="status"></div>';
  const launch=practice.querySelector('button'), links=practice.lastElementChild;
  launch.onclick=async()=>{
   launch.disabled=true;
   links.textContent='Loading historical players and weekly scores…';
   try{
    const r=await api('/api/admin/entry-rehearsal',{},adminKey);
    links.textContent=r.players+' players · Expires '+leagueTime(r.deadline)+' · Keep this page open or save both links privately.';
    for(const invite of r.invitations){
     const line=document.createElement('p'),link=document.createElement('a');
     link.href='/#practice='+encodeURIComponent(invite.token);
     link.target='_blank';link.rel='noopener noreferrer';
     link.textContent='Open as '+invite.name;
     line.append(link);links.append(line);
    }
    launch.hidden=true;
   }catch(e){links.textContent=e.message;launch.disabled=false}
  };
  box.append(practice,commissionerPractice());
  button.textContent='Preview 2025 players with 2026 scoring';
  button.onclick=async()=>{
   box.inert=true;$('infoResult').textContent='Loading historical rosters and scores…';
   try{
    const data=await api('/api/admin/research-preview',{},adminKey);
    if(!box.isConnected)return;
    $('infoResult').textContent='';
    const modal=document.createElement('dialog');
    modal.className='league-profile history-study';
    modal.innerHTML='<form method="dialog"><button>Close preview</button></form><div></div>';
    modal.onclose=()=>modal.remove();
    document.body.append(modal);
    modal.showModal();
    await research(modal.lastElementChild,'2025',data);
   }catch(e){if(box.isConnected)$('infoResult').textContent=e.message}
   finally{box.inert=false}
  };
  box.append(button);
 }
 $('infoSearch').oninput=fill;$('infoPlayer').onchange=show;fill();
 box.onclick=async e=>{
  const action=e.target.dataset.task;
  if(!action)return;
  if(action==='bdl-injuries'&&!confirm('Replace current BALLDONTLIE reports for '+season+'? Manual flags stay in effect.'))return;
  const player=$('infoPlayer').value,code=$('infoCode').value;
  box.inert=true;$('infoResult').textContent='Updating…';
  try{
   const r=await api('/api/admin/player-info',{season,action,player,code:code==='auto'?null:code},adminKey);
   if(['injury-preview','injury-review','bdl-injuries'].includes(action)){
    if(action==='bdl-injuries')POOLS[season]=await api('/api/pool/'+season);
    if(!box.isConnected)return;
    show();
    $('infoResult').textContent='';
    const panel=$('injuryReview');
    if(!r.matches){panel.textContent='No saved injury report.';return}
    renderInjuryReview(panel,r);
    return;
   }
   POOLS[season]=await api('/api/pool/'+season);
   if(box.isConnected){show();$('infoResult').textContent='Updated '+r.updated+(r.week?' · Week '+r.week:'')+(r.retained!=null?' · Retained '+r.retained:'')}
  }catch(e){if(box.isConnected)$('infoResult').textContent=e.message}
  finally{box.inert=false}
 };
};

// Refresh labels without changing a participant's draft or submission.
async function syncAvailability(){
 const y=$('year').value;
 if(document.hidden||!y||page!=='Submit entry'||!official||official.season!==y)return;
 try{
  const fresh=await api('/api/pool/'+y);
  if(page!=='Submit entry'||$('year').value!==y)return;
  const prior=new Map(POOLS[y].map(p=>[p.id,p]));
  if(fresh.some(p=>p.status!==prior.get(p.id)?.status||p.reference_ppg!==prior.get(p.id)?.reference_ppg)){
   POOLS[y]=fresh;
   render();
  }
 }catch{
  const box=document.querySelector('#main details');
  if(box)box.querySelector('summary').textContent='Availability update failed. Check again before submitting.';
 }
}
window.addEventListener('focus',syncAvailability);
setInterval(syncAvailability,60000);

function showUnread(report){
 const badge=$('chatNew');
 if(!badge)return;
 try{
  badge.hidden=!Object.entries(report.latest).some(([room,id])=>
   id>Number(localStorage.getItem('league-read-'+report.reader+'-'+room)));
 }catch{badge.hidden=true}
}
let lastChatCheck=null;
async function checkUnread(){
 const token=adminKey||inviteToken, season=$('year').value;
 if(!token||!season||document.hidden||page==='League chat'){lastChatCheck=null;return}
 const now=Date.now();
 if(lastChatCheck?.admin===!!adminKey&&lastChatCheck.season===season&&now-lastChatCheck.at<15000){
  if(lastChatCheck.report)showUnread(lastChatCheck.report);
  return;
 }
 const check=lastChatCheck={admin:!!adminKey,season,at:now};
 try{
  const report=await api('/api/league/chat',{season,action:'latest'},token);
  if(check===lastChatCheck&&token===(adminKey||inviteToken)&&season===$('year').value&&page!=='League chat'){
   check.report=report;
   showUnread(report);
  }
 }catch{if(check===lastChatCheck&&$('chatNew'))$('chatNew').hidden=true}
}
new MutationObserver(checkUnread).observe($('nav'),{childList:true});
setInterval(checkUnread,15000);
document.addEventListener('visibilitychange',checkUnread);

function renderInjuryReview(panel,r){
 const groups=[
  ['Ambiguous player identity',r.review.filter(i=>i.group==='identity')],
  ['Conflicting designations or dates',r.review.filter(i=>i.group!=='identity')],
  ['Matched',Object.values(r.matches)],
  ['Confirmed reserve · roster only',r.confirmed||[]],
  ['Outdated temporary reports',r.expired||[]],
  ['Outside player pool',r.outside||[]]
 ];
 if(r.fallback?.length)groups.push(['Previous reports no longer matched',r.fallback]);
 const teams=[...new Set(groups.flatMap(([,items])=>items.map(i=>i.team)))].sort();
 panel.innerHTML='<p><strong>'+(r.preview?'Preview only · Week '+r.week:'Saved feed')+' · '+r.year+'</strong> · '+leagueTime(r.checked)+' · '+r.records+' reports · '+r.review.length+' to review'+(!r.outside?' · '+r.skipped+' outside scope':'')+'</p>'+
  '<div class="league-tools"><input type="search" aria-label="Search injury reports" placeholder="Search players"><select aria-label="Filter injury reports by team"><option value="">All teams</option>'+teams.map(t=>'<option>'+esc(t)+'</option>').join('')+'</select></div><div class="injury-groups"></div>';
 const codes=Object.entries(r.reserve_codes||{}).sort(([a],[b])=>a.localeCompare(b));
 if(codes.length){
  const lines=codes.map(([code,counts])=>'<article><strong>'+esc(code)+' · '+counts.roster+' roster records</strong><div>'+
    Object.entries(counts).filter(([k])=>k!=='roster').map(([k,n])=>esc(k)+' · '+n).join('<br>')+'</div></article>');
  panel.insertAdjacentHTML('afterbegin','<details><summary>Reserve code comparison · all teams</summary><p>nflverse codes alongside BALLDONTLIE reports. Older reports are withheld. These counts cannot establish official definitions.</p>'+lines.join('')+'</details>');
 }
 const search=panel.querySelector('input'),team=panel.querySelector('select'),body=panel.lastElementChild;
 const date=new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',year:'numeric'});
 function card(i){
  const stamp=Date.parse(i.date);
  const decision=[i.reason||i.status,i.reserve_code&&'nflverse '+i.reserve_code,i.method,i.roster_name&&i.roster_name!==i.name?'Roster · '+i.roster_name:''].filter(Boolean).join(' · ');
  return '<article><div><strong>'+esc(i.name)+'</strong> · '+esc(i.team)+'<br>'+esc(i.raw)+' · '+(Number.isFinite(stamp)?date.format(stamp):'Unknown date')+'</div><div>'+esc(decision)+(i.comment?'<br>'+esc(i.comment):'')+'</div></article>';
 }
 function draw(){
  const q=search.value.trim().toLowerCase();
  const opened=[...body.children].map(el=>el.open);
  body.innerHTML=groups.map(([label,items],index)=>{
   const list=items.filter(i=>(!team.value||i.team===team.value)&&[i.name,i.roster_name].some(n=>n?.toLowerCase().includes(q)));
   const reasons=new Map();
   for(const i of list)if(i.reason)reasons.set(i.reason,(reasons.get(i.reason)||0)+1);
   return '<details'+(opened[index]?' open':'')+'><summary>'+label+' ('+list.length+')</summary>'+
     [...reasons].map(([reason,n])=>'<div>'+esc(reason)+' · '+n+'</div>').join('')+list.map(card).join('')+'</details>';
  }).join('');
 }
 search.oninput=team.onchange=draw;
 draw();
}

function commissionerPractice(){
 const box=document.createElement('section');
 box.innerHTML='<h3>Commissioner rehearsal</h3><p>Walk through the 2025 playoffs with 2026 scoring and 12 generated entries. This simulation uses recorded postseason players and runs entirely outside your competition. Leaving this page resets the walkthrough.</p><button type="button">Start commissioner rehearsal</button><div aria-live="polite"></div>';
 const start=box.querySelector('button'), view=box.lastElementChild;
 start.onclick=async()=>{
  start.disabled=true;
  view.textContent='Checking 13 game results and recalculating scores…';
  try{
   const report=await api('/api/admin/commissioner-rehearsal',{},adminKey);
   const actions=['Close practice entries','Reveal practice rosters','Publish Wild Card','Publish Divisional','Publish Conference Championships','Publish Super Bowl','Declare practice winner'];
   const labels=['Entries open','Entries closed · Rosters private','Rosters revealed','Wild Card','Divisional','Conference Championships','Super Bowl','Final standings'];
   const keys=['WC','DIV','CONF','SB'];
   let step=0, inspected=0;
   function show(){
    const state=report.stages[Math.min(step-2,4)];
    let h='<h4>Practice only · '+labels[step]+'</h4>';
    if(step<2)h+='<p>12 entries submitted · '+report.players+' eligible players · Rosters hidden</p>';
    if(step===7){
     const winners=state.standings.filter(x=>x.rank===1);
     h+='<h3>'+(winners.length>1?'Tied winners':'Winner')+' · '+winners.map(x=>esc(x.name)).join(' &amp; ')+' · '+fmt(winners[0].total)+' points</h3><p>All 13 results passed bracket checks. Final totals and bonuses match the independent calculation.</p>';

    }
    h+='<button type="button" data-next>'+(actions[step]||'Restart walkthrough')+'</button> ';
    if(step)h+='<button type="button" data-prev>Previous step</button>';
    if(state){
     const played=keys.slice(0,step-2);
     const current=state.games.filter(g=>g.round===played.at(-1));
     if(current.length)h+='<p>'+current.map(g=>esc(g.away)+' '+g.away_score+' – '+esc(g.home)+' '+g.home_score).join(' · ')+'</p>';
     if(step>=6)h+='<p>Correct predictions add 25% of that team’s Super Bowl player points, including Power Player boosts. Replay 01 picked both finalists.</p>';
     h+=standingsBoard(state.entries,null,true,playoffPicks(state.games,[]),false,played.length);
     if(played.length)h+=coverageGroups(report.coverage,played);
     h+='<label>Inspect roster <select>'+state.entries.map((e,i)=>'<option value="'+i+'">'+esc(e.name)+'</option>').join('')+'</select></label><div data-roster></div>';
    }
    view.innerHTML=h;
    bindSnapReview(view,report.coverage);
    view.querySelector('[data-next]').onclick=()=>{step=(step+1)%8;show()};
    if(step)view.querySelector('[data-prev]').onclick=()=>{step--;show()};
    if(state){
     const select=view.querySelector('select');
     select.selectedIndex=inspected;
     view.querySelectorAll('[data-inspect]').forEach(button=>button.onclick=()=>{
      select.selectedIndex=Number(button.dataset.inspect);
      select.onchange();
      select.focus();
      select.scrollIntoView({block:'center'});
     });
     select.onchange=()=>{
      inspected=select.selectedIndex;
      const players=state.entries[select.value].players;
      const bye=wildCardBye(state.games);
      const missing=new Set(report.coverage.games.flatMap(g=>g.missing.map(p=>g.round+'|'+p.id)));
      view.querySelector('[data-roster]').innerHTML=table(['Player','Team','Pos','Role',...keys,'Bonus'],players.map(p=>[
       esc(p.name),esc(p.team),esc(p.pos),p.kind==='power'?'Power ×1.25':'Standard',
       ...p.scores.map((v,i)=>i>=step-2?'—':i===0&&bye(p.team)?'BYE':missing.has(keys[i]+'|'+p.id)?'Missing':fmt(v)),step>=6?fmt(p.bonus):'—']));
     };
     select.onchange();
    }
   }
   show();
   start.hidden=true;
  }catch(e){view.textContent=e.message;start.disabled=false}
 };
 return box;
}

function coverageGroups(data,played){
 const rows=data.games.filter(g=>!played||played.includes(g.round))
  .flatMap(g=>g.missing.map(p=>({...p,game:g.game})));
 if(!rows.length)return '<p>No missing player records for these games.</p>';
 const review=rows.filter(p=>p.entries_affected&&!p.inactive);
 const inactive=rows.filter(p=>p.inactive);
 const other=rows.filter(p=>!p.entries_affected&&!p.inactive);
 let h='<h4>Missing player records · '+rows.length+'</h4><p>Each row covers one player in one game. A missing record does not establish zero points.</p>';
 if(data.roster_checked===false)h+='<p>Postseason roster data unavailable. Inactive status could not be checked.</p>';
 for(const [title,group] of [['Selected · Review needed',review],['Listed inactive by nflverse',inactive],['Unselected',other]]){
  if(!group.length)continue;
  group.sort((a,b)=>b.entries_affected-a.entries_affected);
  h+='<details><summary>'+title+' ('+group.length+')</summary>';
  if(group===review){
   h+='<p>Check BALLDONTLIE participation by game. Snaps alone cannot establish a fantasy score.</p>';
   for(const game of new Set(group.map(p=>p.game))){
    h+='<button type="button" data-snaps="'+esc(game)+'">Check snaps · '+esc(game)+'</button> <span role="status"></span> ';
   }
  }
  h+=
   table(['Game','Player','Team','Position','Entries affected',...(group===review?['Participation']:[])],group.map(p=>[
    esc(p.game),esc(p.name),esc(p.team),esc(p.position),esc(p.entries_affected),
    ...(group===review?['<span data-evidence="'+esc(p.game+'|'+p.id)+'">'+esc(p.snapNote||'Unchecked')+'</span>']:[])]))+'</details>';
 }
 return h;
}

function wildCardBye(games){
 const wc=(games||[]).filter(g=>g.round==='WC');
 const teams=new Set(wc.flatMap(g=>[g.home,g.away]));
 return team=>wc.length===6&&teams.size===12&&!teams.has(team);
}

function bindSnapReview(root,data){
 for(const button of root.querySelectorAll('[data-snaps]')){
  const game=button.dataset.snaps;
  const players=data.games.find(g=>g.game===game).missing;
  const status=button.nextElementSibling;
  button.onclick=async()=>{
   button.disabled=true;
   status.textContent='Checking…';
   try{
    const report=await api('/api/admin/snap-review',{game,players:players.map(({team,name,position})=>({team,name,position}))},adminKey);
    const notes=new Map();
    players.forEach((p,i)=>{
     const counts=report.results[i];
     p.snapNote=!counts?'Unverified · Review needed':counts.every(v=>v===0)?'0 snaps reported':
      'Played · '+counts[0]+' offense, '+counts[1]+' defense, '+counts[2]+' special teams';
     if(counts)p.snapNote+=' · '+report.notes[i];
     notes.set(game+'|'+p.id,p.snapNote);
    });
    for(const cell of root.querySelectorAll('[data-evidence]')){
     if(notes.has(cell.dataset.evidence))cell.textContent=notes.get(cell.dataset.evidence);
    }
    status.textContent=report.source==='unavailable'?'BALLDONTLIE returned no rows · nflverse unavailable':
     report.source==='nflverse'?'BALLDONTLIE returned no rows · '+report.records+' nflverse rows · '+report.results.filter(Boolean).length+' matched':
     report.records+' BALLDONTLIE rows'+(report.fields.length?' · No verified matches. Fields received · '+report.fields.join(', '):'');
   }catch(e){status.textContent='Check failed · '+e.message+' · Existing results unchanged'}
   finally{button.disabled=false}
  };
 }
}
