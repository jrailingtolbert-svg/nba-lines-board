/* PULSE NBA-style NFL props view. Presentation and strictly historical display only. */
((root)=>{
'use strict';
const MARKETS={
 passingyards:['Passing Yards','Passing','passing_yards'], passingattempts:['Passing Attempts','Passing','attempts'],passingcompletions:['Passing Completions','Passing','completions'],
 rushingyards:['Rushing Yards','Rushing','rushing_yards'],rushingattempts:['Rushing Attempts','Rushing','carries'],
 receivingyards:['Receiving Yards','Receiving','receiving_yards'],receptions:['Receptions','Receiving','receptions'],targets:['Targets','Receiving','targets']
};
const K={player_pass_yds:'passingyards',player_rush_yds:'rushingyards',player_reception_yds:'receivingyards',player_receptions:'receptions'};
const GROUPS=['Passing','Rushing','Receiving','Other'];
const norm=x=>String(x??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\b(jr|sr|ii|iii|iv)\b/g,'').replace(/[^a-z0-9]/g,'');
const mkey=x=>K[x]||norm(x);
const market=x=>MARKETS[mkey(x)]||[String(x||'Player Prop'),'Other',null];
const num=x=>typeof x==='number'&&Number.isFinite(x);
const fmt=x=>num(x)?x.toLocaleString('en-US',{maximumFractionDigits:2}):'—';
const quote=x=>num(x)&&Math.abs(x)>=100;
const price=x=>quote(x)?(x>0?'+':'')+x:'—';
const stamp=(s)=>Date.parse(s||'');
function el(name,text,cls){
 const x=document.createElement(name);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x;
}
function time(s){
 const t=stamp(s);
 return Number.isFinite(t)?new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZone:'America/Chicago'}).format(t)+' CT':null;
}
function gameLogs(history){
 const refs=new Map((history?.game_history||[]).map(g=>[g.id,g]));
 const players=new Map();
 for(const x of history?.players||[]){
  const id=x.id||x.player_id,g=refs.get(x.event_id||x.game_id);if(!id||!g||g.status!=='final'||g.type!=='REG'||!Number.isFinite(stamp(g.kickoff)))continue;
  if(!players.has(id))players.set(id,new Map());players.get(id).set(g.id,{row:x,game:g});
 }
 return players;
}
function seasonAtLine(logs,id,g,field,line){
 const dates=logs.get(id);const start=stamp(g.kickoff||g.kickoff_utc);
 if(!dates||!field||!num(line)||!Number.isFinite(start))return null;
 let over=0,under=0,push=0;
 for(const {row,game} of dates.values()){
  if(game.season!==g.season||game.id===g.id||stamp(game.kickoff)>=start||!num(row[field]))continue;
  if(row[field]>line)over++;else if(row[field]<line)under++;else push++;
 }
 return over+under+push?{over,under,push}:null;
}
function splitBox(label,value,emptyText,posted=false){
 const row=el('div',undefined,'split-row');row.append(el('span',label,'split-label'));
 if(!value){row.append(el('span',emptyText,'split-empty'));return row;}
 const {over,under,push}=value, total=over+under;
 const low=posted&&total+push<3;
 const nums=el('div',undefined,'split-record');
 for(const [k,v] of [[over,'Over'],[under,'Under'],[push,push===1?'Push':'Pushes']]){
  if(v.startsWith('Push')&&!k)continue;
  const a=el('span',undefined,'split-count');a.append(el('strong',String(k)),' '+v);nums.append(a);
 }
 row.append(nums);
 if(total){
  const p=over*100/total,b=el('div',undefined,'split-bar-track'),f=el('div',undefined,'split-bar-fill');
  b.setAttribute('aria-hidden','true');f.style.width=p+'%';b.append(f);
  row.append(el('span',Math.round(p)+'% Over','split-pct'),b);
  if(!low&&p>=60)row.classList.add('is-high');else if(!low&&p<=35)row.classList.add('is-low');
 }else row.append(el('span','All pushes','split-empty'));
 if(low)row.append(el('span','Low sample','split-sample'));
 return row;
}
function marketHistory(card,q,ctx,logs){
 const {game:g}=ctx;
 const [label,,field]=market(q.market);
 const id=q.player_id||q.player;
 const prior=root.NflPropHistory?.score?.(id,q.market,{before:g.kickoff||g.kickoff_utc,excludeGame:g.id});
 const details=el('details',undefined,'prop-history-drawer nfl-pp-history');
 details.append(el('summary','Over / Under History'));
 const box=el('div',undefined,'prop-card-history'), splits=el('div',undefined,'prop-splits');box.append(splits);
 const season=seasonAtLine(logs,q.player_id,g,field,q.line);
 splits.append(splitBox(num(q.line)?'At '+fmt(q.line)+' (Season)':'At Line (Season)',season,num(q.line)?'No verified prior season values':'No displayed numeric line'));
 const dp=prior?.games?{over:prior.overs,under:prior.unders,push:prior.pushes}:null;
 splits.append(splitBox('DK Prop History',dp,'No prior graded DK lines',true));
 if(prior?.games){
  const d=el('details',undefined,'nfl-pp-exact'), sel=el('select');sel.setAttribute('aria-label','DraftKings history threshold for '+q.player+' '+label);
  sel.append(el('option','Recorded lines'),...root.NflPropHistory.lines(id,q.market).map(v=>{const o=el('option','At '+fmt(v));o.value=String(v);return o;}));
  sel.firstChild.value='';
  if(num(q.line)&&[...sel.options].some(x=>x.value===String(q.line)))sel.value=String(q.line);
  const outcomes=el('div');
  function detail(){
   const range={before:g.kickoff||g.kickoff_utc,excludeGame:g.id};
   if(sel.value!=='')range.line=Number(sel.value);
   const result=root.NflPropHistory.score(id,q.market,range);
   outcomes.replaceChildren();
   if(!result?.games){outcomes.append(el('small','No prior results at this exact threshold.','nfl-faint'));return;}
   const ul=el('ul',undefined,'nfl-pp-list');
   for(const v of result.rows){
    const li=el('li',undefined,'nfl-pp-grading');const t={O:'Over',U:'Under',P:'Push'}[v.outcome];
    li.append(el('span','Week '+v.week+' · '+v.away+' @ '+v.home),el('span',t+' · Actual '+fmt(v.actual)+' vs '+fmt(v.line)));
    ul.append(li);
   }
   outcomes.append(ul);
  }
  sel.addEventListener('change',detail);
  d.append(el('summary','View archived lines and results'),sel,outcomes);box.append(d);detail();
 }
 details.append(box);card.append(details);
}
function pair(q){
 const a=q.over??q.over_price??q.over_odds,b=q.under??q.under_price??q.under_odds;
 return [quote(a)?a:null,quote(b)?b:null];
}
function exactArchive(ctx, forecasts, logs){
 const {game:g}=ctx; const all=Array.isArray(ctx.archive)?ctx.archive:ctx.archive?.games?.[g.id]||ctx.archiveRows||[];
 const start=stamp(g.kickoff||g.kickoff_utc), groups=new Map(), ids=new Map();
 const identify=(p)=>{const k=norm(p.player||p.name);if(!p.player_id||!k)return;if(!ids.has(k))ids.set(k,new Set());ids.get(k).add(p.player_id);};
 forecasts.forEach(identify);
 for(const [id,byGame] of logs){const game=byGame.get(g.id);if(game)identify({player:game.row.name,player_id:id});}
 for(const q of all){
  const o=stamp(q.observed_at??q.observed_at_utc);
  if(!Number.isFinite(start)||!Number.isFinite(o)||o>=start||!num(q.line)||(q.book&&norm(q.book)!=='draftkings'))continue;
  if(q.game&&q.game!==g.id||q.event_id&&q.event_id!==g.id)continue;
  const [a,b]=pair(q);
  if(a===null&&b===null)continue;
  const tag=norm(q.player||q.name), key=tag+'|'+mkey(q.market)+'|'+q.line;
  const prev=groups.get(key);
  const pid=q.gsis_id||(/^(?:00-)?[0-9]{7}$/.test(q.player_id||'')?q.player_id:null)||(ids.get(tag)?.size===1?[...ids.get(tag)][0]:null);
  if(prev&&prev._observed===o&&JSON.stringify(pair(prev))!==JSON.stringify([a,b])){prev._conflict=true;continue;}
  if(!prev||prev._observed<o)groups.set(key,{...q,player:q.player||q.name,player_id:pid,team:q.team||logs.get(pid)?.get(g.id)?.row?.team,_observed:o,_conflict:false});
 }
 return [...groups.values()].filter(q=>!q._conflict).sort((a,b)=>a.player.localeCompare(b.player)||a.line-b.line);
}
function photo(player,ctx){
 const image=ctx.portrait?.(player.player_id,player);
 if(image instanceof Node)return image;
 if(root.PulseNFLProfiles?.face)return root.PulseNFLProfiles.face({id:player.player_id, name:player.player},{directory:ctx.directory});
 const span=el('span',String(player.player||'NFL').split(/\s+/).slice(0,2).map(w=>w[0]||'').join(''),'nfl-pp-initials');
 const id=ctx.directory?.players?.[player.player_id]?.espn;
 if(/^\d+$/.test(id||'')){
  const img=el('img');img.alt='';img.loading='lazy';img.width=36;img.height=36;
  img.addEventListener('load',()=>span.replaceChildren(img));
  img.src='https://a.espncdn.com/i/headshots/nfl/players/full/'+id+'.png';
 }
 return span;
}
function addCard(host,q,isDK,ctx,logs){
 const card=el('article',undefined,'shared-card nfl-pp-card');
 const idBox=el('header',undefined,'nfl-pp-card-head'); const id=q.player_id;
 const link=ctx.profileLink?.(id,q.team,q.player);
 const profile=id?el('a',undefined,'player-identity nfl-pp-player'):el('span',undefined,'player-identity nfl-pp-player');
 if(id)profile.href=ctx.profileHref?.(id,q.team)||'#'+new URLSearchParams({tab:'stats',player:id}).toString();
 profile.append(photo(q,ctx),el('strong',q.player||'Player'));
 if(link instanceof Node)idBox.append(link);else idBox.append(profile);
 idBox.append(el('span',q.team||'', 'nfl-pp-team'));card.append(idBox);
 const data=el('div',undefined,'nfl-pp-data');
 const bat=el('span',market(q.market)[0]+(num(q.line)?' · '+fmt(q.line):''),'nfl-pp-market');data.append(bat);
 if(isDK){
  const [a,b]=pair(q);
  data.append(el('div','Over '+price(a)+' / Under '+price(b),'nfl-pp-kpi'));
  const ta=time(q.observed_at??q.observed_at_utc);
  data.append(el('small',(a!==null&&b!==null?'Two-way quote':'One side unavailable')+(ta?' · Recorded '+ta:'')+' · Line type unverified'));
 }else{
  const ps=el('div',undefined,'nfl-pp-range');
  for(const [k,l] of [['p10','P10'],['p50','P50'],['p90','P90']]){
   const r=el('div');r.append(el('span',l),el('strong',fmt(q[k])));ps.append(r);
  }
  data.append(ps);
  data.append(el('small',num(q.line)?'Exact threshold · '+(q.sharp_books?.length?'Matched sharp books':'Price source shown separately'):'Projection only · no verified quote'));
  if(num(q.line)&&num(q.p_over)&&num(q.p_under)){
   const z=el('small','Forecast: '+Math.round(q.p_over*100)+'% Over / '+Math.round(q.p_under*100)+'% Under'+(num(q.p_push)&&q.p_push>0?' / '+Math.round(q.p_push*100)+'% Push':''));
   data.append(z);
  }
 }
 card.append(data);marketHistory(card,q,ctx,logs);host.append(card);
}
function render(host,options){
 const ctx={...options,game:options.game||{},forecast:options.forecast||{rows:options.rows||[]}};
 const fc=ctx.forecast.rows||[],logs=gameLogs(ctx.history);
 const ark=exactArchive(ctx,fc,logs);
 const previous=ctx.filters||{};
 const state={tab:previous.tab||(ark.length?'dk':'projection'),group:previous.group||'',market:previous.market||'',search:previous.search||'',showOneWay:false,all:false};
 const main=el('section',undefined,'nfl-prop-view');
 const tools=el('div',undefined,'nfl-pp-tools');
 const source=el('div',undefined,'toolbar nfl-pp-source'), cats=el('div',undefined,'toolbar nfl-pp-controls'), out=el('div',undefined,'nfl-pp-results');
 const d=el('details',undefined,'methodology-drawer');d.append(el('summary','Methodology & quote rules'),el('p','Forecast ranges and sportsbook odds are separate. At Line uses prior played games this season. DK Prop History grades one last-captured two-way line per prior game at its own threshold. Captures may include alternates; missing prices and history stay blank.','nfl-faint'));
 tools.append(source,cats);main.append(tools,out,d);host.append(main);
 const search=el('input');search.type='search';search.value=state.search;search.placeholder='Search player or team';search.setAttribute('aria-label','Search player or team');
 const marketSel=el('select');marketSel.setAttribute('aria-label','Prop market');
 const groupBar=el('div',undefined,'nfl-pp-segments');groupBar.setAttribute('aria-label','Stat categories');
 const one=el('input');one.type='checkbox';const sided=el('label',undefined,'prop-sidedness');sided.append(one,' Show one-way quotes');
 const notify=()=>ctx.onFiltersChange?.({...state});
 function pill(parent,label,pressed,on){
  const b=el('button',label,'nfl-pp-pill');b.type='button';b.setAttribute('aria-pressed',String(pressed));b.onclick=on;parent.append(b);return b;
 }
 function nav(){
  source.replaceChildren();grp();
  const set=x=>{if(state.tab===x)return;state.tab=x;state.market='';state.group='';state.all=false;nav();results();source.querySelector('[aria-pressed=true]')?.focus();};
  pill(source,'Player Prop Challenger',state.tab==='projection',()=>set('projection'));
  pill(source,'DraftKings',state.tab==='dk',()=>set('dk'));
  const rows=state.tab==='dk'?ark:fc;
  marketSel.replaceChildren(el('option','All prop markets'));marketSel.firstChild.value='';
  for(const k of [...new Set(rows.filter(r=>!state.group||market(r.market)[1]===state.group).map(r=>market(r.market)[0]))].sort())marketSel.append(el('option',k));
  if([...marketSel.options].some(x=>x.value===state.market))marketSel.value=state.market;
  else {state.market='';marketSel.value='';}
  sided.hidden=state.tab!=='dk'||!ark.some(row=>pair(row).includes(null));
 }
 function grp(){
  groupBar.replaceChildren();
  for(const k of ['',...GROUPS.filter(g=>(state.tab==='dk'?ark:fc).some(r=>market(r.market)[1]===g))]){
   pill(groupBar,k||'All markets',state.group===k,()=>{state.group=k;state.market='';state.all=false;nav();results();groupBar.querySelector('[aria-pressed=true]')?.focus();});
  }
 }
 function results(){
  const expanded=new Set([...out.querySelectorAll('details.nfl-pp-history[open]')].map(x=>x.parentElement?.dataset.key));
  out.replaceChildren();
  const isDK=state.tab==='dk';
  const list=isDK?ark:fc;
  if(!list.length){out.append(el('p',isDK?'No verified DraftKings player props captured for this game. Forecasts are separate.':'No Player Prop Challenger forecasts captured for this game.','nfl-faint'));notify();return;}
  const searchText=norm(state.search);
  const outRows=list.filter(r=>(!state.market||market(r.market)[0]===state.market)&&(!state.group||market(r.market)[1]===state.group)&&(!searchText||norm([r.player,r.team,ctx.history?.teams?.[r.team]?.name].filter(Boolean).join(' ')).includes(searchText))&&(!isDK||state.showOneWay||!pair(r).includes(null)));
  out.append(el('p',outRows.length+' of '+list.length+' '+(isDK?'archived lines':'forecasts'),'desc nfl-faint'));
  if(!outRows.length){out.append(el('p','No matching props.','nfl-faint'));notify();return;}
  for(const group of GROUPS){
   const rs=outRows.filter(r=>market(r.market)[1]===group);if(!rs.length)continue;
   const section=el('section',undefined,'market-group prop-group nfl-pp-group');
   section.append(el('h3',group));
   const grid=el('div',undefined,'nfl-pp-grid');
   for(const r of state.all?rs:rs.slice(0,18)){
    addCard(grid,r,isDK,ctx,logs);const c=grid.lastChild;
    c.dataset.key=[r.player_id||r.player,r.market,r.line??''].join('|');
    if(expanded.has(c.dataset.key))c.querySelector('.nfl-pp-history').open=true;
   }
   section.append(grid);out.append(section);
  }
  if(!state.all&&GROUPS.some(k=>outRows.filter(r=>market(r.market)[1]===k).length>18)){
   pill(out,'Show all matching props',false,()=>{state.all=true;results();});
  }
  notify();
 }
 search.addEventListener('input',()=>{state.search=search.value;state.all=false;results();});
 marketSel.addEventListener('change',()=>{state.market=marketSel.value;state.all=false;results();});
 one.addEventListener('change',()=>{state.showOneWay=one.checked;results();});
 cats.append(search,marketSel,groupBar,sided);nav();results();
 const onHistory=()=>{results();};
 root.addEventListener('nfl-prop-history-ready',onHistory);
 if(typeof ctx.archivePanel==='function')ctx.archivePanel(host,ctx.game);
 return ()=>root.removeEventListener('nfl-prop-history-ready',onHistory);
}
const api={render,mount:render,seasonAtLine,gameLogs,exactArchive};
if(typeof module!=='undefined'&&module.exports)module.exports=api;
if(typeof document!=='undefined')root.NflPropView=api;
})(typeof window!=='undefined'?window:globalThis);
