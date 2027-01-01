/* ROSTER_START */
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
 box.innerHTML='<button type="button" data-close>Close</button><h2>Regular season</h2>'+
 table(['Player',...metrics],players.map(p=>[esc(p.name)+badge(p),...p.metrics.map(scoreText)]))+
 players.map(p=>{
  const peak=Math.max(1,...p.weeks.map(w=>Math.abs(w.points)));
  return `<h3>${esc(p.name)} · ${esc(p.team)} · ${esc((p.positions||[p.pos]).join('/'))}${badge(p)}</h3>
   ${p.practiceSeason?'<p>'+esc(p.practiceSeason)+' regular season · 2026 scoring</p>':`<p>Availability updated ${leagueTime(p.status_at)} · Stats imported ${leagueTime(p.research_at)}</p>`}`+
   (p.injury_source?'<p><strong>BALLDONTLIE · '+leagueTime(p.status_at)+'</strong> '+esc(p.injury_comment||'')+'</p>':'')+
   (p.weeks.length?'<div class="league-chart" aria-hidden="true">'+p.weeks.map(w=>
    `<div title="${scoreText(w.points)}" style="height:${Math.max(1,100*Math.abs(w.points)/peak)}%;background:${w.points<0?'#b21c2d':'#275481'}"><small>${esc(w.week)}</small></div>`).join('')+'</div>'+
   table(['Week','Team','Opponent','Points','Power','Reported stats'],p.weeks.map(w=>[
    esc(w.week),esc(w.team)||'—',esc(w.opponent)||'—',scoreText(w.points)+(w.missing.length?'*':''),w.points==null?'—':fmt(w.points*1.25),
    breakdown(p,w)])):'<p>No weekly records available.</p>');
 }).join('')+statusNote;
 document.body.append(box);
 box.querySelector('[data-close]').onclick=()=>box.close();
 box.onclose=()=>box.remove();
 box.showModal();
}
function addWeeklyButtons(pool,load){
 for(const el of document.querySelectorAll('select[data-slot]')){
  const p=pool.find(p=>p.id===el.value);
  if(!p)continue;
  el.parentElement.querySelector('strong').insertAdjacentHTML('beforeend',badge(p));
  const btn=document.createElement('button');
  btn.type='button';btn.textContent='Weekly scores · '+p.name;
  btn.onclick=async()=>{
   try{
    btn.disabled=true;btn.textContent="Loading weekly scores…";
    const list=await load();
    if(!btn.isConnected)return;
    const player=list.find(x=>x.id===p.id);
    if(!player)throw Error('Missing player');
    btn.textContent='Weekly scores · '+p.name;
    profile([player]);
   }catch(e){btn.textContent='Retry weekly scores · '+p.name}
   finally{btn.disabled=false}
  };
  const group=document.createElement('div');
  el.parentElement.before(group);group.append(el.parentElement,btn);
 }
}
/* ROSTER_END */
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
 if(official.submitted&&(!practicing||injuryPractice)){
  const section=document.createElement('section');
  $('main').prepend(section);
  insurancePanel(section,y,false);
 }
 const pool=POOLS[y],picks=official.submitted?official.receipt?.picks:draft(y).picks;
 const flags=pool.filter(p=>p.status&&Object.values(picks||{}).includes(p.id));
 const note=document.createElement('section');
 note.className='panel';
 note.innerHTML='<button type="button">Research players</button>'+statusNote+
  (flags.length?'<p role="status">Check availability · '+flags.map(p=>esc(p.name)+badge(p)).join(' · ')+'</p>':'');
 note.querySelector('button').onclick=()=>go('Research');
 $('main').prepend(note);
 addWeeklyButtons(pool,()=>study(y));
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
  box.append(practice,commissionerPractice(),postgamePractice());
  const rehearsal=$('postgamePractice');
  if(rehearsal&&$('gamePublicationPanel')){
   const shortcut=document.createElement('button');
   shortcut.type='button';
   shortcut.textContent='Open Postgame Publication Rehearsal';
   shortcut.onclick=()=>{rehearsal.scrollIntoView();rehearsal.querySelector('button').focus({preventScroll:true})};
   $('gamePublicationPanel').querySelector('h2').after(shortcut);
  }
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

function postgamePractice(){
 const box=document.createElement('section');
 box.id='postgamePractice';
 box.innerHTML=`<h3>Postgame Publication Rehearsal</h3>
 <p>Practice only · Baltimore 17, Buffalo 21. Each step replays the same fictional game in a temporary database. No competition data changes.</p>
 <button type="button" data-start>Start Postgame Publication Rehearsal</button>
 <p role="status"></p><div data-report></div>
 <div data-controls hidden>
 <p>The fictional gamebook confirms three solo tackles and one forced fumble for the Buffalo linebacker. All other players have no scoring plays in this exercise.</p>
 <button type="button" data-choice="supplement">Use nflverse (3)</button>
 <button type="button" data-choice="live">Use Live Count (4)</button>
 <fieldset class="coverage-form" disabled><legend>Practice Coverage Review</legend>
 <label><input type="checkbox" required> I checked the fictional gamebook and missing records.</label>
 <label>Practice review reason (required)<input type="text" required maxlength="1000"></label>
 </fieldset>
 <p role="status" data-guide></p><button type="button" data-publish disabled>Publish Practice Scores</button></div>
 <div data-result aria-live="polite"></div>`;
 const get=s=>box.querySelector(s);
 const start=get('[data-start]'),status=get('[role=status]'),controls=get('[data-controls]');
 const report=get('[data-report]'),result=get('[data-result]'),publish=get('[data-publish]');
 const coverage=get('[type=checkbox]'),reason=get('[type=text]'),fields=get('fieldset');
 let ready=false,busy=false,choice;
 function sync(){
  box.querySelectorAll('button').forEach(b=>b.disabled=busy);
  fields.disabled=busy||!ready;
  get('[data-guide]').textContent=busy?'':ready?coverageHint(coverage,reason,'Publish Practice Scores'):'Choose a tackle count above to unlock the coverage review.';
  publish.disabled=busy||!ready||!coverage.checked||!reason.value.trim();
 }
 coverage.onchange=reason.oninput=sync;
 async function step(selected,commit=false){
  if(busy)return;
  busy=true;
  if(!commit){
   ready=false;
   coverage.checked=false;
   reason.value='';
   result.replaceChildren();
   controls.hidden=true;
   report.replaceChildren();
  }
  sync();
  status.textContent='Checking practice records…';
  try{
   const d=await api('/api/admin/postgame-rehearsal',commit?
    {action:'publish',choice:selected,confirmed:true,coverage:coverage.checked,reason:reason.value.trim()}:
    {action:'preview',choice:selected},adminKey);
   if(d.official!==false||!d.blocked||d.repeated!==0)throw Error('Practice checks failed. Restart the rehearsal.');
   start.textContent='Restart Rehearsal';
   choice=selected;
   if(commit){
    ready=false;
    controls.hidden=true;
    report.replaceChildren();
    status.textContent='Practice scores published. Repeating publication changed '+d.repeat_publication+' records.';
    const prior=new Map(d.before.map(p=>[p.name,p.total]));
    result.innerHTML='<h4>Practice Standings</h4>'+table(['Rank','Participant','Pick','Before','After'],
     d.after.map(p=>[p.rank,esc(p.name),p.name==='Jo'?'Power ×1.25':'Standard',fmt(prior.get(p.name)),fmt(p.total)]));
   }else{
    status.textContent=(choice?'Selected '+(choice==='live'?'live (4)':'nflverse (3)')+'. ':'')+'Postgame verification added one forced fumble. No practice scores published yet.';
    report.innerHTML=publicationReport(d.plan,'Practice · BAL at BUF',true);
    controls.hidden=false;
    ready=!!choice&&d.plan.ready;
   }
  }catch(e){status.textContent=e.message}
  finally{busy=false;sync()}
 }
 start.onclick=()=>step(null);
 for(const button of box.querySelectorAll('[data-choice]'))button.onclick=()=>step(button.dataset.choice);
 publish.onclick=()=>{if(!publish.disabled&&confirm('Publish scores for Jo and Lee in this rehearsal only?'))step(choice,true)};
 return box;
}

function commissionerPractice(){
 const box=document.createElement('section');
 box.innerHTML='<h3>Commissioner rehearsal</h3><p>Walk through the 2025 playoffs with 2026 scoring and 12 generated entries. This simulation uses recorded postseason players and runs entirely outside your competition. Leaving this page resets the walkthrough.</p><button type="button">Start commissioner rehearsal</button><p>The full rehearsal adds fictional injury absences to the historical games. Both walkthroughs simulate commissioner approval of defensive and special teams touchdowns.</p><button type="button">Start Full Playoff Rehearsal</button><div aria-live="polite"></div>';
 const [start,full]=box.querySelectorAll('button'), view=box.lastElementChild;
 const launch=async injuries=>{
  start.disabled=full.disabled=true;
  view.textContent='Checking 13 game results and recalculating scores…';
  try{
   const report=await api('/api/admin/commissioner-rehearsal',{injuries},adminKey);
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
     const drill=report.practice;
     if(drill && step===3)h+='<p><strong>Practice late scratch</strong> · Replay 03 replaced '+esc(drill.scratch)+' with '+esc(drill.swap)+' for the rest of the playoffs.</p>';
     if(drill && step===4)h+='<p><strong>Practice injury</strong> · '+esc(drill.original)+' is out. Replay 01 received '+fmt(drill.credit)+' points automatically, half of his '+fmt(drill.average)+' regular-season average. Replay 02 chose '+esc(drill.sub)+' for this game.</p>';
     if(drill && step===5)h+='<p>'+esc(drill.original)+' returns to both rosters this round.</p>';
     if(played.length){
      h+=table(['Round','Weekly Winner(s)','Points'],played.map((key,i)=>{
       const leaders=state.standings.filter(x=>x.round_ranks[key]===1);
       return [labels[i+3],leaders.map(x=>esc(x.name)).join(', '),fmt(leaders[0].rounds[key])];
      }));
      const leaders=state.standings.filter(x=>x.rank===1);
      h+='<p><strong>Overall Lead</strong> · '+leaders.map(x=>esc(x.name)).join(', ')+' · '+fmt(leaders[0].total)+' points</p>';
      h+='<p><strong>Eliminated Teams</strong> · '+state.eliminated.map(esc).join(', ')+'</p>';
     }
     if(step>=6)h+='<p>Correct predictions add 25% of that team’s Super Bowl player points, including Power Player boosts. This bonus only affects overall standings. Replay 01 picked both finalists.</p>';
     h+=standingsBoard(state.entries,null,true,playoffPicks(state.games,[]),false,played.length);
     if(played.length)h+=coverageGroups(report.coverage,played);
     h+='<label>Inspect roster <select>'+state.entries.map((e,i)=>'<option value="'+i+'">'+esc(e.name)+'</option>').join('')+'</select></label><div data-roster></div>';
    }
    view.innerHTML=h;
    const refresh=view.querySelector('[data-refresh-participation]');
    if(refresh)refresh.onclick=async()=>{
     refresh.disabled=true;
     const status=refresh.nextElementSibling;
     status.textContent='Checking completed games…';
     try{
      const games=report.coverage.games.map(({game,round,status,missing})=>({game,round,status,
       missing:missing.map(({id,name,position,team,entries_affected})=>({id,name,position,team,entries_affected}))}));
      const updated=await api('/api/admin/snap-review',{games},adminKey);
      Object.assign(report.coverage,updated);
      if(view.contains(refresh))show();
     }catch(e){status.textContent=e.message;refresh.disabled=false}
    };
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
       ...p.scores.map((v,i)=>i>=step-2?'—':p.insurance?.[keys[i]]?esc(p.insurance[keys[i]].label)+' · '+fmt(v):i===0&&bye(p.team)?'BYE':missing.has(keys[i]+'|'+p.id)?'Missing':fmt(v)),step>=6?fmt(p.bonus):'—']));
     };
     select.onchange();
    }
   }
   show();
   start.hidden=full.hidden=true;
  }catch(e){view.textContent=e.message;start.disabled=full.disabled=false}
 };
 start.onclick=()=>launch(false);
 full.onclick=()=>launch(true);
 return box;
}

function wildCardBye(games){
 const wc=(games||[]).filter(g=>g.round==='WC');
 const teams=new Set(wc.flatMap(g=>[g.home,g.away]));
 return team=>wc.length===6&&teams.size===12&&!teams.has(team);
}

function coverageGroups(data,played){
 const games=data.games.filter(g=>!played||played.includes(g.round));
 const rows=games.flatMap(g=>g.missing.map(p=>({...p,game:g.game})));
 if(!rows.length)return '<p>No missing player records for these games.</p>';
 const groups=['Participation unverified','Participated with missing statistics','Confirmed inactive','Unselected players'].map(title=>({title,rows:[]}));
 for(const p of rows){
  const participated=p.snaps?.some(n=>n>0);
  const conflict=(p.inactive&&participated)||p.note?.includes('nonzero');
  const index=!p.entries_affected?3:conflict?0:p.inactive?2:participated?1:0;
  let evidence=p.inactive?'nflverse roster · Inactive':'No verified snap record';
  if(p.snaps){
   const [o,d,s]=p.snaps;
   evidence=(p.inactive?evidence+' · ':'')+p.source+' · '+(participated?o+' offense, '+d+' defense, '+s+' special teams':'0 snaps reported');
  }
  if(p.note)evidence+=' · '+p.note;
  if(conflict)evidence='Conflict · Review required · '+evidence;
  groups[index].rows.push({...p,evidence});
 }
 let h='<h4>Missing player records · '+rows.length+'</h4>';
 if(played)h+='<button type="button" data-refresh-participation>Refresh participation</button> <span role="status"></span>';
 h+='<p>Each row covers one player in one game. Participation checks use nflverse first and BALLDONTLIE when game data is unavailable. These checks leave scores and manual corrections unchanged.</p>';
 for(const issue of data.issues||[]){
  if(!played||!/^\d{4}_/.test(issue)||games.some(g=>issue.startsWith(g.game+' · ')))h+='<p role="status">'+esc(issue)+'</p>';
 }
 for(const {title,rows:group} of groups){
  group.sort((a,b)=>b.entries_affected-a.entries_affected);
  h+='<details><summary>'+title+' ('+group.length+')</summary>'+
   (group.length?table(['Game','Player','Team','Position','Entries affected','Evidence'],group.map(p=>[
    esc(p.game),esc(p.name),esc(p.team),esc(p.position),esc(p.entries_affected),esc(p.evidence)])):'<p>No records in this group.</p>')+'</details>';
 }
 return h;
}

// Submitted entries stay locked. Only game-specific decisions use this endpoint.
async function insurancePanel(root,season,admin,session=null){
 const endpoint=session?'/api/admin/injury-rehearsal':admin?'/api/admin/insurance':'/api/insurance';
 const token=admin?adminKey:inviteToken;
 const request=body=>api(endpoint,{season,session,...body},token);
 root.className='panel insurance';
 root.innerHTML='<h2>Injury Insurance</h2><p role="status"></p><div class="decisions"></div>';
 const message=root.querySelector('p'), body=root.querySelector('.decisions');
 const when=t=>new Date(t*1000).toLocaleString();
 const seconds=el=>Math.floor(Date.parse(el.value)/1000);
 const local=t=>new Date(t*1000-new Date(t*1000).getTimezoneOffset()*60000).toISOString().slice(0,16);
 const option=(v,text)=>'<option value="'+esc(v)+'">'+esc(text)+'</option>';
 let busy=false;
 async function refresh(notice=''){
  message.textContent='Checking decisions…';
  try{
   const data=await request({action:'view'});
   if(!root.isConnected)return;
   if(!admin&&official?.receipt&&official.season===season){
    official.receipt.picks=data.picks;
    const receipt=$('main').querySelector('.receipt');
    if(receipt)receipt.outerHTML=receiptPage(season);
   }
   const players=data.players;
   const label=id=>players[id]?players[id].name+' · '+players[id].team+' '+players[id].pos:id;
   const previous=body.querySelector('[data-game]')?.value;
   body.innerHTML='<button type="button" class="reload">Refresh decisions</button>';
   body.querySelector('button').onclick=()=>refresh();
   message.textContent=notice||(!data.writable?'Changes are closed.':!data.games.length?'No available game decisions.':'');
   const noticeArea=admin&&!session?$('injuryNotice'):null;
   noticeArea?.replaceChildren();
   if(!data.games.length)return;
   const pending=g=>g.affected.reduce((n,a)=>n+a.entries.filter(e=>e.choice.state==='requested').length,0);
   const games=data.games.sort((a,b)=>pending(b)-pending(a)||Number(b.opened)-Number(a.opened)||
    (a.kickoff||Infinity)-(b.kickoff||Infinity));
   body.insertAdjacentHTML('beforeend','<label>Game <select data-game>'+games.map(g=>option(g.game,
    g.round+' · '+g.away+' at '+g.home+(pending(g)?' · '+pending(g)+' pending':''))).join('')+'</select></label><div class="match"></div>');
   const picker=body.querySelector('select');
   games.forEach((game,i)=>picker.options[i].classList.toggle('request-pending',pending(game)>0));
   if(games.some(g=>g.game===previous))picker.value=previous;
   function draw(){
    const g=games.find(x=>x.game===picker.value), wc=g.round==='WC';
    picker.classList.toggle('request-pending',pending(g)>0);
    const section=body.querySelector('.match');
    const base={game:g.game,kickoff:g.kickoff};
    const submit=async(payload,question)=>{
     if(busy||!confirm(question))return;
     busy=true;
     try{
      await request({...base,...payload,confirmed:true});
      await refresh('Saved. Check the updated decision below.');
     }catch(e){message.textContent=e.message;message.scrollIntoView({block:'nearest'});}
     finally{busy=false;}
    };
    section.innerHTML='<p><strong>'+(g.kickoff?'Scheduled kickoff · '+esc(when(g.kickoff)):'Kickoff required')+'</strong> · '+esc(g.status)+' · Times shown in '+esc(Intl.DateTimeFormat().resolvedOptions().timeZone)+'</p>';
    if(admin&&data.writable&&g.status==='scheduled'&&(!g.kickoff||g.opened)){
     section.insertAdjacentHTML('beforeend','<details><summary>Verify scheduled kickoff</summary><label>Local time <input type="datetime-local" value="'+(g.kickoff?local(g.kickoff):'')+'"></label><button>Set kickoff</button><p>Check the official schedule. The time locks with the first request or approval.</p></details>');
     section.querySelector('button').onclick=()=>{
      const kickoff=seconds(section.querySelector('input'));
      if(!Number.isFinite(kickoff))return alert('Enter kickoff');
      submit({action:'kickoff',kickoff},'Confirm scheduled kickoff '+when(kickoff)+'?');
     };
    }
    if(admin&&wc)section.insertAdjacentHTML('beforeend','<p>Process timely requests even after kickoff. Verify the official OUT announcement and original receipt time. No changes based on performance.</p>');
    section.insertAdjacentHTML('beforeend','<p>'+(wc?
     'Wild Card swaps are permanent. Late scratches qualify. Your pick must be officially ruled OUT and your request received before scheduled kickoff. Commissioner approval is required. No automatic credit.' :
     'For an approved injury, choose a teammate by kickoff or receive half your player’s regular-season average. If unavailable, the position average applies. This applies for one round. Power and prediction bonuses still apply.')+'</p><p>Same team and offensive position, or any defender on that team. No duplicate picks.</p>');
    for(const h of g.history)section.insertAdjacentHTML('beforeend','<p class="'+(h.state==='approved'?'request-approved':'')+'">'+esc(h.name+' · '+h.state+' · '+label(h.player)+' → '+label(h.target)+' · '+when(h.at))+'</p>');
    if(!wc&&!data.closed){section.insertAdjacentHTML('beforeend','<p>Close entries before approving injuries.</p>');return;}
    if(!data.writable||!g.kickoff)return;
    if(admin&&wc){
     const people=[...new Set(g.affected.flatMap(a=>a.entries.map(e=>e.name)))].sort();
     section.insertAdjacentHTML('beforeend','<label>Participant <select class="person"><option value="">Pending requests</option>'+people.map(n=>option(n,n)).join('')+'</select></label><p>For a phone, email or text request, select the participant above.</p>');
    }
    const cards=document.createElement('div');
    section.append(cards);
    const person=section.querySelector('.person');
    function renderCards(){
     cards.replaceChildren();
     const ordered=[...g.affected].sort((a,b)=>Number(!!b.grant)-Number(!!a.grant)||
      Number(!!players[b.player].status)-Number(!!players[a.player].status)||label(a.player).localeCompare(label(b.player)));
     for(const a of ordered){
      const player=a.player, who=label(player), status=players[player].status;
      if(admin&&!wc){
       const box=document.createElement('details');
       box.innerHTML='<summary>'+esc(who)+(status?' · '+esc(status):'')+' · '+a.entries.length+' affected'+(a.grant?' · Approved':'')+'</summary>';
       if(a.grant)box.querySelector('summary').classList.add('request-approved');
       box.insertAdjacentHTML('beforeend','<p>'+a.entries.map(e=>esc(e.name+' · '+(e.choice.target?label(e.choice.target):a.grant?'Credit':'Awaiting approval'))).join('<br>')+'</p>');
       if(a.grant)box.insertAdjacentHTML('beforeend','<p>Base credit '+esc(a.grant.credit)+' · '+esc(a.grant.basis)+'</p>');
       else if(g.opened){
        box.insertAdjacentHTML('beforeend','<label><input type="checkbox"> Officially out due to injury for this game</label><label><input type="checkbox"> Eligible at entry lock or returned to play since then</label><button>Approve for all affected entries</button>');
        box.querySelector('button').onclick=()=>{
         if(box.querySelectorAll(':checked').length!==2)return alert('Verify both conditions.');
         submit({action:'cover',player,injury_out:true,eligible_at_lock:true},'Approve '+who+' for '+a.entries.length+' entries this round?');
        };
       }
       cards.append(box);continue;
      }
      for(const e of a.entries){
       const c=e.choice, pending=c.state==='requested';
       if(person&&(person.value?person.value!==e.name:!pending))continue;
       const box=document.createElement('details');cards.append(box);
       box.open=pending||!!a.grant;
       box.innerHTML='<summary>'+esc(e.name+' · '+e.slot+' · '+who)+'</summary>';
       const payload={player,name:e.name,previous:c.at};
       if(pending||a.grant){
        const heading=box.querySelector('summary');
        heading.classList.add(pending?'request-pending':'request-approved');
        heading.textContent+=pending?' · Pending':' · Approved';
       }
       if(a.grant){
        const power=/^(AFC|NFC)-/.test(e.slot);
        box.insertAdjacentHTML('beforeend','<p>Default credit '+fmt(Number(a.grant.credit)*(power?1.25:1))+(power?' including Power boost':'')+' · 50% of '+esc(a.grant.basis)+' before bonuses</p>');
       }
       if(c.state)box.insertAdjacentHTML('beforeend','<p class="'+(pending?'request-pending':'')+'">'+esc((pending?'Pending approval':c.state)+' · '+(c.target?label(c.target):'Injury credit')+' · '+when(c.at))+'</p>');
       if(!admin&&!g.opened){box.insertAdjacentHTML('beforeend','<p>Choices closed.</p>');continue;}
       if(!admin||!pending){
        box.insertAdjacentHTML('beforeend','<label>Replacement <select class="target">'+option('',wc?'Choose player':'Accept credit')+e.options.sort((x,y)=>label(x).localeCompare(label(y))).map(i=>option(i,label(i))).join('')+'</select></label>');
        if(c.target)box.querySelector('.target').value=c.target;
       }
       if(admin){
        if(pending){
         box.insertAdjacentHTML('beforeend','<button class="decline">Decline request</button>');
         box.querySelector('.decline').onclick=()=>submit({...payload,target:c.target,source:'website',action:'decline'},'Decline this request?');
        }else{
         box.insertAdjacentHTML('beforeend','<label>Source <select class="source"><option value="text">Text</option><option value="email">Email</option><option value="call">Phone call</option></select></label><label>Received <input class="received" type="datetime-local" step="1"></label><label><input type="checkbox" class="verified"> I verified this exact request arrived before kickoff</label>');
        }
        box.insertAdjacentHTML('beforeend','<label>Official OUT announcement <input type="datetime-local" class="announced"></label><p>Both the OUT announcement and the request must precede scheduled kickoff · '+esc(when(g.kickoff))+'</p><label><input type="checkbox" class="inactive"> Original pick was officially inactive or ruled OUT as a late scratch</label><label><input type="checkbox" class="active"> Replacement was active for this game</label>');
       }
       box.insertAdjacentHTML('beforeend','<button class="save">'+(admin?'Approve permanent swap':wc?'Send swap request':'Save round choice')+'</button>');
       box.querySelector('.save').onclick=()=>{
        const el=cls=>box.querySelector('.'+cls);
        const target=admin&&pending?c.target:el('target').value||null;
        if(wc&&!target)return alert('Choose a replacement.');
        const extra=admin?{source:pending?'website':el('source').value,announced:seconds(el('announced')),
         inactive:el('inactive').checked,active:el('active').checked,received:pending?null:seconds(el('received')),
         verified_request:!!el('verified')?.checked}:{};
        submit({...payload,...extra,target,action:admin?'approve':wc?'request':'choose'},
         (admin?'Approve permanent swap':wc?'Request permanent swap':'Save for this round')+' for '+e.name+'?\n'+who+' → '+(target?label(target):'Injury credit'));
       };
      }
     }
     if(!cards.children.length)cards.textContent=person&&!person.value?'No pending requests.':'No eligible selections.';
    }
    if(person)person.onchange=renderCards;
    renderCards();
   }
   picker.onchange=draw;
   draw();
   const waiting=games.filter(g=>pending(g));
   if(admin&&waiting.length){
    const alert=document.createElement('div'),heading=document.createElement('strong');
    alert.className='request-alert';
    const count=waiting.reduce((n,g)=>n+pending(g),0);
    heading.textContent=(session?'Practice · ':'')+count+' pending injury '+(count===1?'request':'requests');
    alert.append(heading);
    for(const g of waiting){
     const jump=document.createElement('button');
     jump.type='button';
     jump.textContent='Review '+g.away+' at '+g.home+' ('+pending(g)+')';
     jump.onclick=()=>{
      if(!picker.isConnected||busy)return;
      picker.value=g.game;
      draw();
      const first=body.querySelector('summary.request-pending')||picker;
      first.focus({preventScroll:true});
      first.scrollIntoView({block:'center'});
     };
     alert.append(jump);
    }
    if(noticeArea)noticeArea.append(alert);
    else body.prepend(alert);
   }
  }catch(e){message.textContent=e.message;}
 }
 await refresh();
}

const beforeInsuranceAdmin=loadAdmin;
loadAdmin=async function(){
 await beforeInsuranceAdmin();
 if(page!=='Commissioner'||!adminKey||!$('statFields')||$('insuranceAdmin'))return;
 const root=document.createElement('section');root.id='insuranceAdmin';
 $('adminBody').append(root);
 await insurancePanel(root,$('year').value,true);
};

const beforeInjuryDemo=loadAdmin;
loadAdmin=async function(){
 await beforeInjuryDemo();
 if(!/*REHEARSAL_ENABLED*/true||page!=='Commissioner'||!adminKey||!$('adminBody')||$('injuryDemo'))return;
 const demo=document.createElement('section');
 demo.id='injuryDemo';demo.className='panel';
 demo.innerHTML='<h2>Injury rehearsal</h2><p>Two fictional participants in a temporary competition. Links expire in two hours or on server restart. Keep this commissioner tab open.</p><button type="button">Start injury rehearsal</button><div role="status"></div>';
 $('adminBody').append(demo);
 const launch=demo.querySelector('button'),status=demo.lastElementChild;
 launch.onclick=async()=>{
  launch.disabled=true;
  const route='/api/admin/injury-rehearsal';
  try{
   const data=await api(route,{action:'start'},adminKey);
   const session=data.invitations[0].token;
   status.textContent='Private practice links · ';
   for(const person of data.invitations){
    const link=document.createElement('a');
    link.href='/#practice='+encodeURIComponent(person.token)+'&injury=1';
    link.target='_blank';link.rel='noopener noreferrer';link.textContent='Open '+person.name;
    status.append(link,'  ');
   }
   const guide=document.createElement('div');
   guide.innerHTML=`<ol>
    <li>Open Jo. Under WC request BUF DL → BUF DB before kickoff (30 minutes). Return here and refresh decisions.</li>
    <li>Approve the pending request. For this practice game use an OUT announcement ten minutes before kickoff and confirm both player eligibility checks.</li>
    <li>Select Lee under WC and record a text or call for BUF QB → Backup QB. Use the actual practice request time.</li>
    <li>Select DIV and approve BUF LB, the defensive Power Player, for both entries. Open Lee and choose BUF DB. Leave Jo on the automatic credit.</li>
    <li>Finish to simulate kickoff and score both games. Following these steps gives Jo 52.50 and Lee 33.00.</li></ol>`;
   const root=document.createElement('section'),finish=document.createElement('button'),result=document.createElement('div');
   demo.append(guide,root,finish,result);
   finish.textContent='Finish rehearsal and show scores';
   finish.onclick=async()=>{
    if(!confirm('Close both practice games now and score fictional entries?'))return;
    finish.disabled=true;
    try{
     const scores=await api(route,{action:'finish',session,confirmed:true},adminKey);
     result.innerHTML='<h3>Rehearsal scores</h3>'+table(['Name','Wild Card','Divisional','Total'],scores.entries.map(e=>[esc(e.name),fmt(e.rounds.WC),fmt(e.rounds.DIV),fmt(e.total)]));
     root.replaceChildren();
    }catch(e){result.textContent=e.message;finish.disabled=false;}
   };
   await insurancePanel(root,'2026',true,session);
  }catch(e){status.textContent=e.message;launch.disabled=false;}
 };
};

// A one-game diagnostic only. Candidate IDs never enter the identity registry.
function offerCandidateComparison(out,report,year,game){
 if(!/*REHEARSAL_ENABLED*/true)return;
 const rows=report.mapping_suggestions||[];
 if(!rows.length)return;
 const ids=Object.fromEntries(rows.map(p=>[p.provider_id,p.reference_id]));
 if(Object.keys(ids).length!==rows.length||new Set(Object.values(ids)).size!==rows.length)return;
 const panel=document.createElement('section');
 panel.innerHTML='<h3>Candidate scoring comparison</h3><p>Review the suggested IDs for '+esc(game)+'. This test saves no identities, scores or review records.</p>'+
  '<details><summary>Review '+rows.length+' candidates</summary>'+table(['Team','Name','Provider','Reference'],rows.map(p=>[p.team,p.name,p.provider_id,p.reference_id].map(esc)))+'</details>'+
  '<button>Compare '+rows.length+' candidates</button><pre style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>';
 out.before(panel);
 const button=panel.querySelector('button'),result=panel.querySelector('pre');
 button.onclick=async()=>{
  if(!confirm('Compare '+rows.length+' suggested mappings for '+game+' for diagnostic purposes only?'))return;
  button.disabled=true;result.textContent='Comparing…';
  try{
   const d=await api('/api/admin/provider-compare',{year,game,player_map:ids,provider_game:'',reuse_approved:false,stage_review:false},adminKey);
   const total=field=>Object.values(d.categories).reduce((n,c)=>n+(c[field]||0),0);
   result.textContent=[d.reference_game,(d.counts.matched||0)+' matched of '+rows.length+' candidates',
    total('equal')+' equal · '+total('different')+' different · '+total('unavailable')+' unavailable',
    d.missing_nonzero_reference.length+' missing nonzero statistics among mapped players',
    ...(d.position_conflicts||[]).map(p=>p.name+' ('+p.team+') · provider '+p.provider+' · reference '+p.reference+' · scoring '+p.scoring_position),
    'Unverified historical diagnostic',JSON.stringify(d,null,2)].join('\n');
  }catch(e){result.textContent=e.message}
  finally{button.disabled=false}
 };
 return panel;
}
