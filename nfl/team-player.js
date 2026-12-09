(() => {
"use strict";
const aliases={LAR:"LA",JAC:"JAX",WSH:"WAS",WFT:"WAS",SD:"LAC",OAK:"LV",STL:"LA"};
const code=s=>aliases[s]||s;
const logoCode={LA:"lar",WAS:"wsh",JAX:"jax"};
const cities={ARI:"Arizona",ATL:"Atlanta",BAL:"Baltimore",BUF:"Buffalo",CAR:"Carolina",CHI:"Chicago",CIN:"Cincinnati",CLE:"Cleveland",DAL:"Dallas",DEN:"Denver",DET:"Detroit",GB:"Green Bay",HOU:"Houston",IND:"Indianapolis",JAX:"Jacksonville",KC:"Kansas City",LA:"Los Angeles",LAC:"Los Angeles",LV:"Las Vegas",MIA:"Miami",MIN:"Minnesota",NE:"New England",NO:"New Orleans",NYG:"New York",NYJ:"New York",PHI:"Philadelphia",PIT:"Pittsburgh",SEA:"Seattle",SF:"San Francisco",TB:"Tampa Bay",TEN:"Tennessee",WAS:"Washington"};
const fullTeam=(h,t)=>[cities[t],h?.teams?.[t]?.name].filter(Boolean).join(" ")||t;
const dateLabel=new Intl.DateTimeFormat("en-US",{timeZone:"UTC",month:"short",day:"numeric"});
const recentDay=x=>/^\d{4}-\d{2}-\d{2}$/.test(x||"")?dateLabel.format(new Date(x+"T00:00:00Z")):"—";
const accent={ARI:"#ce506c",ATL:"#e15072",BAL:"#ab98fb",BUF:"#779eff",CAR:"#54c7fc",CHI:"#ff8e51",CIN:"#fc8050",CLE:"#fc9e51",DAL:"#98b9ff",DEN:"#fc8050",DET:"#50beff",GB:"#efc769",HOU:"#fe667f",IND:"#77a9ff",JAX:"#45c3bd",KC:"#ff657b",LA:"#fada6a",LAC:"#55ceff",LV:"#c2cad5",MIA:"#5dd4c7",MIN:"#c5a4ff",NE:"#ff667c",NO:"#e2c592",NYG:"#849bff",NYJ:"#71c49d",PHI:"#60c8bf",PIT:"#f8d26a",SEA:"#8dd758",SF:"#fe667e",TB:"#ff7463",TEN:"#78d2fd",WAS:"#edbd67"};
const DEF=new Set("CB DB DE DL DT EDGE FS ILB LB NT OLB S SS".split(" "));
const ST=new Set(["K","P","LS"]);
const STATS={
  offense:[["passing_yards","Pass yds"],["passing_tds","Pass TD"],["attempts","Pass att"],["completions","Comp"],["passing_interceptions","INT thrown"],["rushing_yards","Rush yds"],["carries","Carries"],["rushing_tds","Rush TD"],["receiving_yards","Rec yds"],["receptions","Rec"],["targets","Targets"],["receiving_tds","Rec TD"]],
  defense:[["def_tackles_solo","Solo tackles"],["def_tackle_assists","Tackle assists"],["def_tackles_for_loss","TFL"],["def_sacks","Sacks"],["def_qb_hits","QB hits"],["def_interceptions","INT"],["def_pass_defended","Pass defended"],["def_fumbles_forced","Forced fumbles"]],
  special:[["fg_made","FG made"],["fg_att","FG att"],["pat_made","XP made"],["pat_att","XP att"],["pt_att","Punts"],["pt_yards","Punt yds"],["kickoff_return_yards","KR yds"]]
};
const mk=(tag,cls,text)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=text;return x};
const title=(p)=>p?.name||p?.id||"Player";
const val=n=>typeof n==="number"&&Number.isFinite(n)?n.toLocaleString("en-US",{maximumFractionDigits:1}):"—";
const norm=x=>String(x??"").toLowerCase();
const toHref=(params)=>"#"+new URLSearchParams({tab:"stats",...params}).toString();
function anchor(text,params,options={}){const x=mk("a","nfl-profiles-link",text);x.href=(options.href||toHref)(params);return x}
function logo(team){const key=code(team);const wrap=mk("span","nfl-profiles-logo",key||"NFL");if(!accent[key])return wrap;const img=mk("img");img.src="https://a.espncdn.com/i/teamlogos/nfl/500/"+(logoCode[key]||key.toLowerCase())+".png";img.alt="";img.loading="lazy";img.width=40;img.height=40;img.onerror=()=>img.remove();img.onload=()=>wrap.classList.add("has-logo");wrap.prepend(img);return wrap}
function face(p,options={}){
  const m=options.directory?.players?.[p?.id]||p||{};
  const initials=title(p).split(/\s+/).slice(0,2).map(n=>n[0]).join("").slice(0,2).toUpperCase();
  const box=mk("span","nfl-profiles-face",initials||"NFL");
  const urls=[];
  if(/^\d+$/.test(m.espn||""))urls.push("https://a.espncdn.com/i/headshots/nfl/players/full/"+m.espn+".png");
  if(/^[a-zA-Z0-9_-]{5,80}$/.test(m.portrait||""))urls.push("https://static.www.nfl.com/image/upload/f_auto,q_auto,w_128/league/"+m.portrait);
  if(!urls.length)return box;
  const img=mk("img");img.alt="";img.loading="lazy";img.width=46;img.height=46;
  img.onload=()=>box.classList.add("has-portrait");
  img.onerror=()=>{box.classList.remove("has-portrait");const s=urls.shift();if(s)img.src=s;else img.remove()};
  img.src=urls.shift();box.prepend(img);return box;
}
function teamLink(team,options={}){
  const k=code(team),a=anchor(options.label||options.history?.teams?.[k]?.name||k,{team:k},options);
  if(options.image!==false)a.prepend(logo(k));
  return a;
}
function playerLink(player,options={}){
  const id=typeof player==="string"?player:(player?.id||player?.player_id||player?.gsis_id);
  const p=typeof player==="string"?{id,name:options.directory?.players?.[id]?.name}:{...player,id,name:player?.name||player?.player||player?.player_name};
  const a=anchor(options.label||title(p),{player:id},options);
  if(options.image!==false)a.prepend(face(p,options));
  return a;
}
function gamesFor(h,season,team){return (h.game_history||[]).filter(g=>g.season===season&&g.type==="REG"&&g.status==="final"&&(g.home===team||g.away===team)&&Number.isFinite(g.home_score)&&Number.isFinite(g.away_score)).sort((a,b)=>(b.kickoff||b.date||"").localeCompare(a.kickoff||a.date||""))}
function scored(g,t){return g.home===t?[g.home_score,g.away_score]:[g.away_score,g.home_score]}
function record(rows,t){const x=[0,0,0];rows.forEach(g=>{const [a,b]=scored(g,t);x[a>b?0:a<b?1:2]++});return x.slice(0,x[2]?3:2).join("–")}
function section(parent,heading,caption){const x=mk("section","nfl-profiles-panel");const head=mk("div","nfl-profile-panel-head");head.append(mk("h3",null,heading));if(caption)head.append(mk("small","nfl-profiles-note",caption));x.append(head);parent.append(x);return x}
function statsTiles(dst,x){const c=mk("div","nfl-profiles-tiles");for(const [key,v] of x){const d=mk("div","nfl-profiles-kpi");d.append(mk("span",null,key),mk("strong",null,v));c.append(d)}dst.append(c)}
function table(dst,headers,data,sticky=false){const wrap=mk("div","nfl-profiles-scroll"),tab=mk("table"),head=mk("thead"),body=mk("tbody"),tr=mk("tr");if(sticky)tab.classList.add("nfl-profile-stats-table");wrap.tabIndex=0;wrap.setAttribute("aria-label","Scrollable stats table");headers.forEach(label=>{const x=mk("th",null,label);x.scope="col";tr.append(x)});head.append(tr);data.forEach(row=>{const line=mk("tr");row.forEach((v,i)=>{const cell=mk(i===0?"th":"td");if(i===0)cell.scope="row";cell.dataset.label=headers[i];if(v instanceof Node)cell.append(v);else cell.textContent=v??"—";line.append(cell)});body.append(line)});tab.append(head,body);wrap.append(tab);dst.append(wrap)}
function profileRows(h,dir,id){const val=new Map();for(const r of h.players||[])if(r.id===id)val.set(r.event_id,r);for(const r of dir?.rows||[])if(r.id===id)val.set(r.event_id,{...val.get(r.event_id),...r});return [...val.values()].sort((a,b)=>b.season-a.season||b.week-a.week)}
function renderPlayer(host,ctx) {
 const {history:h,season,player:id,directory:dir}=ctx;
 const logs=profileRows(h,dir,id),md=dir?.players?.[id],m=md||logs[0];
 if(!m){host.append(mk("p","nfl-profiles-note","No player profile matched that ID."));return}
 const r=logs.find(x=>x.season===season)||logs[0];
 const roster=dir?.rosters?.[season]||{};
 const clubs=Object.keys(roster).filter(k=>roster[k][id]);
 const team=(clubs.length===1?clubs[0]:code(r?.team))||"";
 const name={...m,id};
 host.style.setProperty("--profile-accent",accent[team]||"#97c8ff");
 const years=[...new Set(logs.map(p=>p.season))];
 const sel=years.includes(season)?season:years[0];
 const banner=lead(host,face(name,ctx),title(name),[(sel||season)+" NFL Player Stats",m.position].filter(Boolean).join(" · "),()=>{const b=mk("div","nfl-profile-options");if(team)b.append(teamLink(team,ctx));if(years.length)b.append(picker("Choose a season",years.map(y=>[y,y]),sel,y=>(ctx.href||toHref)({season:y,player:id})));return b});
 if(sel){const active=logs.filter(x=>x.season===sel);const stat=field=>sum(active,field);const totals=DEF.has(m.position)?[["Solo tackles",stat("def_tackles_solo")],["Sacks",stat("def_sacks")],["INT",stat("def_interceptions")]]:m.position==="QB"?[["Pass yards",stat("passing_yards")],["Pass TD",stat("passing_tds")],["Rush yards",stat("rushing_yards")]]:ST.has(m.position)?[["FG made",stat("fg_made")],["Extra points",stat("pat_made")],["Punt yards",stat("pt_yards")]]:[["Rush yards",stat("rushing_yards")],["Rec yards",stat("receiving_yards")],["Receptions",stat("receptions")]];statsTiles(banner,[["Recorded games",String(active.length)],...totals])}
 if(!sel){host.append(mk("p","nfl-profiles-note","Listed in the roster archive. No graded player-game stat rows are available."));return}
 const p=section(host,"Regular-season game log",`Official-stat archive via nflverse. ${logs.filter(x=>x.season===sel).length} recorded player-game rows in ${sel}; a missing row is not a zero or a DNP.`);
 const nav=jump(host,[["Overview",banner],["Game logs",p]],p);
 const list=logs.filter(x=>x.season===sel);
 const src=mk("a","nfl-profiles-note","Stat source: nflverse");src.href="https://github.com/nflverse/nflverse-data/releases/tag/stats_player";p.append(src);
 const lookup=new Map((h.game_history||[]).map(g=>[g.id,g]));
 for(const [kind,schema] of Object.entries(STATS)){
   const keys=schema.filter(([k])=>list.some(v=>Number.isFinite(v[k])&&v[k]!==0)||(kind==="defense"&&DEF.has(m.position)&&list.some(v=>Number.isFinite(v[k])))||(kind==="special"&&ST.has(m.position)&&list.some(v=>Number.isFinite(v[k]))));
   if(!keys.length)continue;
   const s=section(p,{offense:"Offense",defense:"Defense",special:"Special teams"}[kind]);
   statsTiles(s,keys.map(([k,n])=>[n,val(list.reduce((a,r)=>a+(Number.isFinite(r[k])?r[k]:0),0))]));
   table(s,["Week","Matchup",...keys.map(v=>v[1])],list.map(x=>{const g=lookup.get(x.event_id),team=code(x.team),away=g?.away===team,opp=away?g?.home:g?.away;return ["W"+x.week,opp?(away?"at ":"vs ")+opp:team,...keys.map(([k])=>val(x[k]))]}),true);
 }
 const ph=sel===2026?window.NflPropHistory?.render?.(id,undefined,{before:"2027-02-01T00:00:00Z"}):null;
 // The companion integration produces its own escaped markup; never turn player or feed fields into markup here.
 if(ph){const holder=section(host,"DraftKings prop history","Recorded pregame pairs · research only");const body=mk("div","nfl-profiles-props");body.innerHTML=ph;holder.append(body);addJump(nav,"DK prop history",holder)}
 else if(sel!==2026){host.append(mk("p","nfl-profiles-note","Verified DraftKings prop history is not available for this season."));}
}

function sum(rows,key){const hits=rows.filter(x=>Number.isFinite(x[key]));return hits.length?val(hits.reduce((n,x)=>n+x[key],0)):"—"}
function picker(label,values,current,route){
 const l=mk("label","nfl-profile-picker",label),s=mk("select");s.setAttribute("aria-label",label);
 for(const [k,n] of values){const o=mk("option",null,n);o.value=k;if(String(k)===String(current))o.selected=true;s.append(o)}
 s.addEventListener("change",()=>{if(s.value)window.location.href=route(s.value)});l.append(s);return l;
}
function lead(host,image,name,kicker,actions){
 const banner=mk("header","nfl-profiles-hero"),first=mk("div","nfl-profile-lead-first"),id=mk("div","nfl-profile-identity");
 id.append(mk("p","nfl-profile-kicker",kicker),image,mk("h2",null,name));first.append(id);if(actions)first.append(actions());banner.append(first);host.append(banner);return banner;
}
function addJump(nav,title,dst){
 const a=mk("button",null,title);a.type="button";a.addEventListener("click",()=>dst.scrollIntoView({block:"start"}));nav.append(a);
}
function jump(host,sections,before){
 const nav=mk("nav","nfl-profile-jumps");nav.setAttribute("aria-label","Profile sections");
 for(const [name,dst] of sections)addJump(nav,name,dst);
 if(before)before.before(nav);else host.append(nav);
 return nav;
}
function fullRoster(h,dir,y,t){
 const list=new Map(),raw=dir?.rosters?.[y]?.[t];
 if(raw){for(const [id,f] of Object.entries(raw))list.set(id,{...dir.players[id],id,position:f[0],status:f[1],jersey:f[2]})}
 else for(const r of h.players||[])if(r.season===y&&code(r.team)===t&&!list.has(r.id))list.set(r.id,r);
 return {list,raw};
}
function teamLogs(h,d,season,team){
 const rows=new Map(),byID=new Map();
 for(const r of h.players||[])if(r.season===season&&code(r.team)===team)rows.set(r.id+"|"+r.event_id,r);
 for(const r of d?.rows||[])if(r.season===season&&code(r.team)===team){const k=r.id+"|"+r.event_id;rows.set(k,{...rows.get(k),...r})}
 for(const x of rows.values()){if(!byID.has(x.id))byID.set(x.id,[]);byID.get(x.id).push(x)}
 return byID;
}
function watch(host,ctx,eligible){
 const box=section(host,"Players to Watch","Regular-season production leaders");box.classList.add("nfl-profile-watch");
 const leaders=[
  ["Passing leader",["passing_yards"],"Pass yds",[["Pass TD","passing_tds"],["Completions","completions"]]],
  ["Scrimmage leader",["rushing_yards","receiving_yards"],"Scrimmage yds",[["Rush yds","rushing_yards"],["Rec yds","receiving_yards"]]],
  ["Defensive leader",["def_tackles_solo"],"Solo tackles",[["Sacks","def_sacks"],["INT","def_interceptions"]]]
 ];
 const grid=mk("div","nfl-profile-watch-grid"),seen=new Set();
 function valNum(z,k){return z.reduce((a,x)=>a+(Number.isFinite(x[k])?x[k]:0),0)}
 for(const [role,keys,label,extra] of leaders){
  let best=null;
  for(const [id,r] of eligible){
   if(seen.has(id)||r.length<3||!keys.some(k=>r.some(x=>Number.isFinite(x[k]))))continue;
   if(role==="Passing leader"&&r[0]?.position!=="QB")continue;
   if(role==="Scrimmage leader"&&!["RB","FB","WR","TE"].includes(r[0]?.position))continue;
   if(role==="Defensive leader"&&!DEF.has(r[0]?.position))continue;
   const score=keys.reduce((a,k)=>a+valNum(r,k),0);
   if(score>0&&(!best||score>best.score||(score===best.score&&id<best.id)))best={id,r,score};
  }
  if(!best)continue;seen.add(best.id);
  const p={...best.r[0],...ctx.directory?.players?.[best.id],id:best.id};
  const card=mk("article","nfl-profile-watch-card"),head=mk("div","nfl-profile-watch-head");
  head.append(mk("span","nfl-profile-badge",String(seen.size)),playerLink(p,ctx));card.append(head,mk("p","nfl-profiles-note",role));
  statsTiles(card,[[label,val(best.score)],...extra.map(([n,k])=>[n,sum(best.r,k)])]);grid.append(card);
 }
 if(grid.children.length)box.append(grid);else box.append(mk("p","nfl-profile-empty","No eligible Players to Watch ranking is available for this team yet."));
 const d=mk("details","nfl-profile-watch-help");d.append(mk("summary",null,"How the ranking works"),mk("p","nfl-profiles-note","One NFL leader in each available group: quarterback passing yards, skill-position yards from scrimmage, and defensive solo tackles. At least three archived games on this team are required. This is not a forecast or an injury status."));box.append(d);
 return box;
}
function renderTeam(host,ctx){
 const {history:h,season,team:t,directory:dir}=ctx,club=h.teams?.[t];
 if(!club){host.append(mk("p","nfl-profile-empty","No NFL team matched that code."));return}
 host.style.setProperty("--profile-accent",accent[t]||"#97c8ff");
 const rows=gamesFor(h,season,t), home=rows.filter(g=>g.home===t&&!g.neutral), away=rows.filter(g=>g.away===t&&!g.neutral);
 const hero=lead(host,logo(t),fullTeam(h,t),season+" NFL Team Stats",()=>picker("Choose a team",Object.keys(h.teams).sort().map(k=>[k,fullTeam(h,k)]),t,k=>(ctx.href||toHref)({team:k})));
 hero.append(mk("p","nfl-profile-status","Completed regular season · NFL team reference"));
 statsTiles(hero,[["Season",record(rows,t)],["Last 5",record(rows.slice(0,5),t)],["Home",record(home,t)],["Away",record(away,t)]]);
 const byPlayer=teamLogs(h,dir,season,t), nav=jump(host,[["Overview",hero]]);
 const w=watch(host,ctx,byPlayer);addJump(nav,"Players to Watch",w);
 const splits=section(host,"Record splits","Completed regular-season games");addJump(nav,"Record splits",splits);
 const split=[["Overall",rows],["Last 5",rows.slice(0,5)],["Home",home],["Away",away]];
 table(splits,["Split","Wins","Losses","Ties","Win %","PPG","Opp PPG"],split.map(([n,gg])=>{
  const [ww,ll,tt=0]=record(gg,t).split("–").map(Number);
  const pairs=gg.map(g=>scored(g,t));
  return [n,ww,ll,tt,gg.length?val(100*(ww+.5*tt)/gg.length)+"%":"—",...([0,1].map(i=>val(gg.length?pairs.reduce((x,p)=>x+p[i],0)/gg.length:null)))];
 }));
 splits.append(mk("p","nfl-profile-help","Venue splits exclude neutral-site games. PPG is points scored per game; Opp PPG is points allowed per game. Ties count as half a win for win percentage."));
 const schedule=section(host,"Recent games","Most recent first");
 if(rows.length){
  const result=g=>{const [a,b]=scored(g,t),away=g.away===t,mark=a>b?"W":a<b?"L":"T";return [teamLink(away?g.home:g.away,ctx),recentDay(g.date),mk("span","nfl-profile-result "+mark,mark),a+"–"+b]};
  table(schedule,["Opponent","Date","Result","Score"],rows.slice(0,5).map(result));
  if(rows.length>5){const more=mk("details","nfl-profile-watch-help");more.append(mk("summary",null,"Full season results"));table(more,["Opponent","Date","Result","Score"],rows.map(result));schedule.append(more)}
 }else schedule.append(mk("p","nfl-profile-empty","No completed regular-season results for this selection."));
 const ps=section(host,"Player stats","Regular-season per-game averages");addJump(nav,"Player stats",ps);
 const {list,raw}=fullRoster(h,dir,season,t);
 const labels={ACT:"Active",RES:"Reserve",INA:"Inactive",PUP:"PUP",NON:"Non-football list",DEV:"Practice squad",SUS:"Suspended",EXE:"Exempt"};
 const groups=[["Offense",p=>!DEF.has(p.position)&&!ST.has(p.position),STATS.offense],["Defense",p=>DEF.has(p.position),STATS.defense],["Special teams",p=>ST.has(p.position),STATS.special]];
 if(!list.size&&!byPlayer.size)ps.append(mk("p","nfl-profile-empty","No roster or player game rows for this season."));
 else if(!raw)ps.append(mk("p","nfl-profile-help","Published game-log participants only; a full roster snapshot is not available."));
 for(const [label,ok,cols] of groups){
  const candidates=new Map([...list,...[...byPlayer].filter(([id])=>!list.has(id)).map(([id,r])=>[id,{...r[0],...dir?.players?.[id],id}])]);
  const subset=[...candidates.values()].filter(ok).sort((a,b)=>(byPlayer.get(b.id)?.length??0)-(byPlayer.get(a.id)?.length??0)||title(a).localeCompare(title(b)));
  if(!subset.length)continue;
  const rows=subset.map(p=>{const stat=byPlayer.get(p.id)||[];
   return [playerLink(p,ctx),p.position,labels[p.status]||"—",stat.length||"—",...cols.map(([k])=>{
    const samples=stat.filter(q=>Number.isFinite(q[k]));return samples.length?val(samples.reduce((a,s)=>a+s[k],0)/samples.length):"—";
   })];
  });
  const d=mk("details","nfl-profile-watch-help");d.open=label==="Offense";d.append(mk("summary",null,label+" · "+subset.length));
  table(d,["Player","Pos","Roster status","Games recorded",...cols.map(([,n])=>n)],rows,true);ps.append(d);
 }
 ps.append(mk("p","nfl-profile-help","Only reported game rows contribute to each stat. A dash is not a zero. Roster status is the latest archived listing, not a gameday confirmation."));
 const f=mk("footer","nfl-profile-footer");f.append(mk("span",null,"Regular-season reference stats, not forecasts. Photos and logos via ESPN, with NFL headshot fallback."));
 const src=mk("a",null,"Source: nflverse roster and player stats");src.href="https://nflreadr.nflverse.com/reference/";f.append(src);host.append(f);
}
function render(host,ctx){
 const {history:h,season,team,player}=ctx;
 const child=mk("div","nfl-profiles");host.replaceChildren(child);
 const nav=mk("nav","nfl-profiles-nav");nav.setAttribute("aria-label","NFL profile navigation");nav.append(anchor("All teams",{},ctx));child.append(nav);
 if(player){renderPlayer(child,ctx);return}
 if(team){renderTeam(child,{...ctx,team:code(team)});return}
 lead(child,mk("span","nfl-profile-badge","NFL"),season+" NFL Teams","NFL Team Stats");
 const grid=mk("div","nfl-profiles-grid");
 for(const k of Object.keys(h.teams||{}).sort()){const a=teamLink(k,ctx);a.style.setProperty("--profile-accent",accent[k]||"#97c8ff");grid.append(a)}
 child.append(grid);
}
window.PulseNFLProfiles={render,teamLink,playerLink,face,logo,profileRows};
})();
