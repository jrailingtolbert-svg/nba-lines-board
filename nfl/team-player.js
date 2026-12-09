(() => {
"use strict";
const aliases={LAR:"LA",JAC:"JAX",WSH:"WAS",WFT:"WAS",SD:"LAC",OAK:"LV",STL:"LA"};
const code=s=>aliases[s]||s;
const logoCode={LA:"lar",WAS:"wsh",JAX:"jax"};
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
function section(parent,heading,caption){const x=mk("section","nfl-profiles-panel");x.append(mk("h3",null,heading));if(caption)x.append(mk("p","nfl-profiles-note",caption));parent.append(x);return x}
function statsTiles(dst,x){const c=mk("div","nfl-profiles-tiles");for(const [key,v] of x){const d=mk("div","nfl-profiles-kpi");d.append(mk("span",null,key),mk("strong",null,v));c.append(d)}dst.append(c)}
function table(dst,headers,data){const wrap=mk("div","nfl-profiles-scroll"),tab=mk("table"),head=mk("thead"),body=mk("tbody"),tr=mk("tr");wrap.tabIndex=0;wrap.setAttribute("aria-label","Scrollable stats table");headers.forEach(label=>{const x=mk("th",null,label);x.scope="col";tr.append(x)});head.append(tr);data.forEach(row=>{const line=mk("tr");row.forEach((v,i)=>{const cell=mk("td");cell.dataset.label=headers[i];if(v instanceof Node)cell.append(v);else cell.textContent=v??"—";line.append(cell)});body.append(line)});tab.append(head,body);wrap.append(tab);dst.append(wrap)}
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
 const banner=mk("header","nfl-profiles-hero");
 banner.append(face(name,ctx),mk("h2",null,title(name)),mk("p","nfl-profiles-note",[m.position,id].filter(Boolean).join(" · ")));
 if(team)banner.append(teamLink(team,ctx));
 host.append(banner);
 const years=[...new Set(logs.map(p=>p.season))];
 const sel=years.includes(season)?season:years[0];
 if(!sel){host.append(mk("p","nfl-profiles-note","Listed in the roster archive. No graded player-game stat rows are available."));return}
 const p=section(host,"Regular-season game log",`Official-stat archive via nflverse. ${logs.filter(x=>x.season===sel).length} recorded player-game rows in ${sel}; a missing row is not a zero or a DNP.`);
 const nav=mk("div","nfl-profiles-nav");years.forEach(y=>{const a=anchor(String(y),{season:y,player:id},ctx);if(y===sel)a.setAttribute("aria-current","page");nav.append(a)});p.append(nav);
 const list=logs.filter(x=>x.season===sel);
 const src=mk("a","nfl-profiles-note","Stat source: nflverse");src.href="https://github.com/nflverse/nflverse-data/releases/tag/stats_player";p.append(src);
 const lookup=new Map((h.game_history||[]).map(g=>[g.id,g]));
 for(const [kind,schema] of Object.entries(STATS)){
   const keys=schema.filter(([k])=>list.some(v=>Number.isFinite(v[k])&&v[k]!==0)||(kind==="defense"&&DEF.has(m.position)&&list.some(v=>Number.isFinite(v[k])))||(kind==="special"&&ST.has(m.position)&&list.some(v=>Number.isFinite(v[k]))));
   if(!keys.length)continue;
   const s=section(p,{offense:"Offense",defense:"Defense",special:"Special teams"}[kind]);
   statsTiles(s,keys.map(([k,n])=>[n,val(list.reduce((a,r)=>a+(Number.isFinite(r[k])?r[k]:0),0))]));
   table(s,["Week","Matchup",...keys.map(v=>v[1])],list.map(x=>{const g=lookup.get(x.event_id),team=code(x.team),away=g?.away===team,opp=away?g?.home:g?.away;return ["W"+x.week,opp?(away?"at ":"vs ")+opp:team,...keys.map(([k])=>val(x[k]))]}));
 }
 const ph=sel===2026?window.NflPropHistory?.render?.(id,undefined,{before:"2027-02-01T00:00:00Z"}):null;
 // The companion integration produces its own escaped markup; never turn player or feed fields into markup here.
 if(ph){const holder=mk("div","nfl-profiles-props");holder.innerHTML=ph;host.append(holder)}
 else if(sel!==2026){host.append(mk("p","nfl-profiles-note","Verified DraftKings prop history is not available for this season."));}
}
function renderTeam(host,ctx){
 const {history:h,season,team:t,directory:dir}=ctx,club=h.teams?.[t];if(!club){host.append(mk("p","nfl-profiles-note","No NFL team matched that code."));return}
 host.style.setProperty("--profile-accent",accent[t]||"#97c8ff");
 const hero=mk("header","nfl-profiles-hero");hero.append(logo(t),mk("h2",null,club.name||t),mk("p","nfl-profiles-note",`${season} NFL team profile`));host.append(hero);
 const rows=gamesFor(h,season,t);
 const totals=section(host,"Record & splits","Home and away records exclude neutral-site games.");
 statsTiles(totals,[["Season",record(rows,t)],["Last 5",record(rows.slice(0,5),t)],["Home",record(rows.filter(g=>g.home===t&&!g.neutral),t)],["Away",record(rows.filter(g=>g.away===t&&!g.neutral),t)],["Points scored / game",val(rows.length?rows.reduce((a,g)=>a+scored(g,t)[0],0)/rows.length:null)],["Points allowed / game",val(rows.length?rows.reduce((a,g)=>a+scored(g,t)[1],0)/rows.length:null)]]);
 const schedule=section(host,"Regular-season results");
 if(rows.length)table(schedule,["Week","Opponent","Site","Result","Score"],rows.map(g=>{const [a,b]=scored(g,t),away=g.away===t;return ["W"+g.week,teamLink(away?g.home:g.away,{...ctx,image:false}),g.neutral?"Neutral":away?"Away":"Home",a>b?"W":a<b?"L":"T",a+"–"+b]}));else schedule.append(mk("p","nfl-profiles-note","No completed regular-season results for this selection."));
 const teamRoster=dir?.rosters?.[season]?.[t];
 const grouped=new Map();
 if(teamRoster){for(const [id,fields] of Object.entries(teamRoster))grouped.set(id,{...dir.players[id],id,position:fields[0],status:fields[1],jersey:fields[2]})}
 else for(const r of h.players||[])if(r.season===season&&code(r.team)===t&&!grouped.has(r.id))grouped.set(r.id,r);
 const source=teamRoster?"Latest available regular-season roster snapshot for this team. Includes reserve and practice-squad entries where reported; not an active gameday list.":"Published game-log participants only; a full roster snapshot is not available.";
 const roster=section(host,teamRoster?"Roster":"Recorded players",source);
 if(!grouped.size){roster.append(mk("p","nfl-profiles-note","No roster or player game rows for this season."));return}
 if(teamRoster){const src=mk("a","nfl-profiles-note","Roster source: nflverse");src.href="https://github.com/nflverse/nflverse-data/releases/tag/weekly_rosters";roster.append(src)}
 const label={ACT:"Active",RES:"Reserve",INA:"Inactive",PUP:"PUP",NON:"Non-football list",DEV:"Practice squad",SUS:"Suspended",EXE:"Exempt"};
 for(const [name,ok] of [["Offense",p=>!DEF.has(p.position)&&!ST.has(p.position)],["Defense",p=>DEF.has(p.position)],["Special teams",p=>ST.has(p.position)]]){
  const members=[...grouped.values()].filter(ok).sort((a,b)=>String(a.position).localeCompare(String(b.position))||title(a).localeCompare(title(b)));
  if(!members.length)continue;
  const d=mk("details","nfl-profiles-roster");d.open=name==="Offense";d.append(mk("summary",null,`${name} · ${members.length}`));
  const grid=mk("div","nfl-profiles-grid");for(const p of members){
   const cell=mk("div","nfl-profiles-person");cell.append(playerLink(p,ctx),mk("small","nfl-profiles-note",[p.position,p.jersey?"#"+p.jersey:null,label[p.status]||null].filter(Boolean).join(" · ")));grid.append(cell);
  }
  d.append(grid);roster.append(d);
 }
}
function render(host,ctx){
 const {history:h,season,team,player}=ctx;
 const child=mk("div","nfl-profiles");host.replaceChildren(child);const nav=mk("nav","nfl-profiles-nav");nav.setAttribute("aria-label","NFL profile navigation");nav.append(anchor("All teams",{},ctx));child.append(nav);
 if(player){renderPlayer(child,ctx);return}
 if(team){renderTeam(child,{...ctx,team:code(team)});return}
 child.append(mk("h2",null,`${season} NFL teams`));
 const list=mk("div","nfl-profiles-grid");
 for(const k of Object.keys(h.teams||{}).sort()){const a=teamLink(k,ctx);a.style.setProperty("--profile-accent",accent[k]||"#97c8ff");list.append(a)}
 child.append(list);
}
window.PulseNFLProfiles={render,teamLink,playerLink,face,logo,profileRows};
})();
