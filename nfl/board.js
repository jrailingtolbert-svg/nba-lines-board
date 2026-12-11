"use strict";
const $=id=>document.getElementById(id);
const el=(tag,label,css)=>{const node=document.createElement(tag);if(label!==undefined)node.textContent=label;if(css)node.className=css;return node;};
const n=(x,k=1)=>Number.isFinite(x)?x.toFixed(k):"—";
const p=x=>Number.isFinite(x)?(x*100).toFixed(1)+"%":"—";
const amt=x=>Number.isFinite(x)?(x>0?"+":"")+x:"—";
const ct=new Intl.DateTimeFormat("en-US",{timeZone:"America/Chicago",month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
const time=x=>Number.isFinite(Date.parse(x))?ct.format(new Date(x))+" CT":"—";
const labels={h2h:"Moneyline",moneyline:"Moneyline",spreads:"Spread",totals:"Total",draftkings:"DraftKings",circasports:"Circa",pinnacle:"Pinnacle"};
const pretty=k=>labels[k]||String(k??"").replaceAll("_"," ").replace(/\b\w/g,x=>x.toUpperCase());
const read=async src=>{const r=await fetch(src,{cache:"no-cache"});if(!r.ok)throw Error(src);return r.json();};
function empty(host,s){host.append(el("p",s,"nfl-empty"))}
// Same data-deck anatomy as the NBA board: compact grouped cards or wide tables.
let wideTables=false;
try{wideTables=localStorage.getItem("nfl-table-view")==="wide"}catch{}
const valueText=v=>v?.nodeType?v.textContent:String(v??"—");
function put(target,v){if(v?.nodeType)target.append(v.cloneNode(true));else target.textContent=valueText(v);return target}
function dataValue(v,label){
 const tone=label?.includes("chance")&&valueText(v).includes("%");
 const node=put(el("span",undefined,tone?"quote-pill":"shared-primary"),v);
 if(tone)node.dataset.tone="neutral";
 return node
}
function table(host,head,rows){
 if(!rows.length)return;
 const deck=el("div",undefined,"pulse data-deck"),control=el("div",undefined,"deck-control"),toggle=el("button",undefined,"deck-toggle");
 const grid=el("div",undefined,"pulse-markets shared-cards"),wrap=el("div",undefined,"tablewrap wide-view nfl-table");
 const sync=()=>{grid.hidden=wideTables;wrap.hidden=!wideTables;toggle.textContent=wideTables?"Use cards":"Use wide table";toggle.setAttribute("aria-pressed",String(wideTables));};
 deck.syncLayout=sync;toggle.type="button";toggle.onclick=()=>{wideTables=!wideTables;try{localStorage.setItem("nfl-table-view",wideTables?"wide":"cards")}catch{}for(const d of document.querySelectorAll(".data-deck"))d.syncLayout?.()};
 control.append(toggle);deck.append(control,grid,wrap);sync();host.append(deck);
 const t=el("table"),h=el("thead"),hr=el("tr"),b=el("tbody");
 for(const label of head){const th=el("th",label);th.scope="col";hr.append(th)}
 h.append(hr);
 const groups=[];
 for(const row of rows){
  const tr=el("tr");row.forEach((v,i)=>{const td=put(el("td"),v);td.dataset.label=head[i];tr.append(td)});b.append(tr);
  const key=valueText(row[0]),last=groups.at(-1);
  if(last?.key===key&&last.items.length<6)last.items.push(row);else groups.push({key,value:row[0],items:[row]});
 }
 t.append(h,b);wrap.append(t);
 let cols=head.slice(1).map((label,i)=>[label,i+1]);
 // Odds and projection ranges are always visible; the rest stay in Details.
 if(head[0]==="Market"&&head.includes("Odds"))cols=["Side","Line","Odds"].map(k=>[k,head.indexOf(k)]);
 if(head[0]==="Player"&&head.includes("P10 / P50 / P90"))cols=cols.filter(([k])=>k!=="Team").slice(0,3);
 cols=cols.slice(0,3);
 const cls=cols.length===1?" nfl-one-col":cols.length===2?" cols-two":" cols-three";
 const makeRow=(klass,nodes)=>{const d=el("div",undefined,klass+cls);d.append(...nodes);return d};
 for(const group of groups){
  const card=el("section",undefined,"market-group shared-card");
  const title=put(el("h3",undefined,"market-heading"),group.value);
  title.append(el("small",group.items.length+" "+(group.items.length===1?"row":"rows")));card.append(title);
  card.append(makeRow("market-grid market-columns shared-grid",cols.map(([k])=>el("span",k))));
  for(const r of group.items)card.append(makeRow("market-grid shared-grid",cols.map(([k,j],i)=>{const x=el("div",undefined,"shared-cell"+(i===0?" shared-lead":""));x.append(dataValue(r[j],k));return x})));
  const d=el("details",undefined,"market-details"),meta=el("div",undefined,"market-meta shared-meta");d.append(el("summary","Details"),meta);
  d.addEventListener("toggle",()=>{if(!d.open||meta.firstChild)return;for(const r of group.items){const dl=el("dl");head.forEach((k,i)=>dl.append(el("dt",k),put(el("dd"),r[i])));meta.append(dl)}});
  card.append(d);grid.append(card);
 }
}
function cards(host,items){
 const row=el("div",undefined,"nfl-pair");
 for(const [label,value] of items){const c=el("div",undefined,"nfl-kpi");c.append(el("small",label),el("b",value));row.append(c)}
 host.append(row);
}
function disclosure(host,label,body){const d=el("details",undefined,"methodology-drawer"),summary=el("summary"),inner=el("div",undefined,"methodology-body"),icon=el("span","ⓘ","methodology-icon");icon.setAttribute("aria-hidden","true");summary.append(icon," "+label);inner.append(el("p",body,"desc"));d.append(summary,inner);host.append(d);return d}
function range(row){return [row?.p10,row?.p50,row?.p90].map(x=>n(x)).join(" / ")}
function keyText(k){return String(k??"").toLowerCase().replace(/[^a-z0-9]/g,"")}
function records(rec){return rec?[rec.wins,rec.losses,...(rec.ties?[rec.ties]:[])].join("–"):"—"}
const marketName=x=>pretty(x.market??x.stat??"");
function packetRows(packet,id){const g=packet?.games?.[id]||(Array.isArray(packet?.games)?packet.games.find(x=>x.id===id):null);return g||null}
const controls=[["live","Scoreboard"],["lines","Game Lines"],["props","Player Props"],["history","Line History"],["model","Model"],["sim","Simulator"],["injury","Injuries"],["stats","Teams & Players"],["research","Research"]];
const validTab=tab=>controls.some(([id])=>id===tab)?tab:"live";
const route=()=>{const q=new URLSearchParams(location.hash.slice(1));return {season:Number(q.get("season"))||null,week:Number(q.get("week"))||null,id:q.get("game")||"",tab:validTab(q.get("tab")),profileTeam:q.get("team")||"",profilePlayer:q.get("player")||"",simView:q.get("view")==="box"?"box":q.get("view")==="props"?"props":"game"}};
const st={...route(),book:"",search:"",market:"",team:"",sort:"",allPlayers:false};
let hist,model,props,sim, games=[], current=null, directory=null, directoryLoad=null;
function href(params={}){
 const q={season:st.season,week:st.week,game:st.id,tab:"stats",...params};
 return "#"+new URLSearchParams(Object.entries(q).filter(([,v])=>v!=null&&v!=="")).toString();
}
function url(push=false){const next=href({tab:st.tab,team:st.tab==="stats"?st.profileTeam:"",player:st.tab==="stats"?st.profilePlayer:"",view:st.tab==="sim"&&st.simView!=="game"?st.simView:""});if(location.hash!==next)history[push?"pushState":"replaceState"](null,"",next)}
function reset(){st.search="";st.market="";st.sort="";st.team="";st.allPlayers=false;st.propFilters=null}
function profileLink(player,team,name){
 const a=el("a",name,"nfl-profile-link");a.href=href({player,team});
 return a;
}
function btn(label,active,action,css=""){const b=el("button",label,css);b.type="button";b.setAttribute("aria-pressed",String(active));if(active)b.classList.add("active");b.onclick=action;return b}
function onTab(id){researchOpen=false;st.tab=id;st.profileTeam="";st.profilePlayer="";reset();render(true);if(matchMedia("(max-width:760px)").matches)$("detail").scrollIntoView({block:"start"})}
function status(g){return g.status==="final"?"Final":Number.isFinite(Date.parse(g.kickoff))&&Date.parse(g.kickoff)<=Date.now()?"Awaiting final":"Pregame"}
function count(rows,team){
 return rows.reduce((o,g)=>{const home=g.home===team;const a=home?g.home_score:g.away_score,b=home?g.away_score:g.home_score;if(Number.isFinite(a)&&Number.isFinite(b))o[a>b?"wins":a<b?"losses":"ties"]++;return o},{wins:0,losses:0,ties:0});
}
function prior(g,code){return games.filter(x=>x.season===g.season&&(!x.type||x.type==="REG")&&x.status==="final"&&(x.home===code||x.away===code)&&Date.parse(x.kickoff)<Date.parse(g.kickoff)).sort((a,b)=>Date.parse(b.kickoff)-Date.parse(a.kickoff))}
let venueWeather=null, sourcedPropArchive=null, paperProps=null;
function venueContext(host,g){
 const v=venueWeather?.games?.[g.id];
 const roof=({fixed_dome:"Fixed dome",open_air:"Open-air",retractable:"Retractable roof",fixed_indoor:"Fixed dome"}[v?.roof_type])??({dome:"Fixed dome",outdoors:"Open-air",open:"Retractable roof",closed:"Retractable roof"}[g.roof]);
 const roofState=(v?.roof_status==="unknown"?null:v?.roof_status)||(g.status==="final"&&["open","closed"].includes(g.roof)?g.roof:null);
 const location=[v?.city,v?.region,["United States","USA"].includes(v?.country)?null:v?.country].filter(Boolean).join(", ");
 const detail=[location||null,roof?roof+(roofState&&roof==="Retractable roof"?" · "+roofState:""):null].filter(Boolean);
 if(detail.length)host.append(el("p",detail.join(" · "),"nfl-faint"));
 const w=Date.parse(v?.kickoff_utc)===Date.parse(g.kickoff)?v?.weather:null;
 if(["shielded","indoors"].includes(w?.kind)||g.roof==="dome"||roofState==="closed"){
  host.append(el("p","Indoor game conditions; outside weather is not applied.","nfl-faint"));
 }else if(w&&(Number.isFinite(w.temperature_f)||Number.isFinite(w.wind_speed_mph)||Number.isFinite(w.wind_gust_mph)||w.condition)){
  const text=[Number.isFinite(w.temperature_f)?Math.round(w.temperature_f)+"°F":null,Number.isFinite(w.wind_speed_mph)?"Wind "+Math.round(w.wind_speed_mph)+" mph":null,Number.isFinite(w.wind_gust_mph)?"Gusts "+Math.round(w.wind_gust_mph)+" mph":null,w.condition||null,Number.isFinite(w.precipitation_probability)?Math.round(w.precipitation_probability)+"% precipitation":null].filter(Boolean);
  host.append(el("p",(["forecast","kickoff_forecast"].includes(w.kind)?"Kickoff forecast":"Recorded game weather")+": "+text.join(" · ")+(roof==="Retractable roof"&&!roofState?" · Roof status unconfirmed":""),"nfl-faint"));
 }else if(v)host.append(el("p",g.status==="final"?"Game weather not recorded.":"Kickoff forecast not available yet.","nfl-faint"));
}
const shortDay=new Intl.DateTimeFormat("en-US",{month:"short",day:"numeric",timeZone:"America/Chicago"});
const tipClock=new Intl.DateTimeFormat("en-US",{hour:"numeric",minute:"2-digit",timeZone:"America/Chicago"});
const boardTabs=["live","lines","props"],researchTabs=[["lines","Game lines"],["props","Player props"],["history","Line history"],["sim","Simulator"],["injury","Injuries"],["research","Benchmarks"]];
let researchOpen=false;
const sidebarLive=new Map();
const teamName=team=>hist.teams?.[team]?.name||team;
const logo=team=>window.PulseNFLProfiles?.logo?.(team)||el("span",team,"team-logo");
function teamLink(team,cls){const link=el("a",undefined,"team-name-link "+cls);link.href=href({team});link.append(logo(team),el("span",teamName(team)));link.title="View "+teamName(team)+" team page";return link}
function matchupRecord(g,side,team){
 const r=prior(g,team),dl=el("dl",undefined,"match-record");
 const splits=[["Season",r],["Last 5",r.slice(0,5)],[g.neutral?"Neutral":side==="home"?"Home":"Away",r.filter(x=>g.neutral?x.neutral:!x.neutral&&x[side]===team)]];
 for(const [label,rows] of splits){const d=el("div");d.append(el("dt",label),el("dd",records(count(rows,team))));dl.append(d)}
 return dl
}
function addMatch(g){
 const host=$("header");host.replaceChildren();
 if(!g){empty(host,"No games for this week.");return}
 const sub=el("div",undefined,"sub"),left=el("div"),title=el("h2"),actions=el("div",undefined,"matchup-actions");
 title.append(teamLink(g.away,"matchup-team-link")," at ",teamLink(g.home,"matchup-team-link"));
 left.append(el("div",g.away+" AT "+g.home,"eyebrow"),title,el("p",time(g.kickoff)+(g.stadium?" · "+g.stadium:""),"muted"));
 const live=freshSlate(g),badge=el("span",live?.label||status(g),"pill"+(live?.running?" warn":""));badge.id="matchup-status";actions.append(badge);
 if(st.tab!=="live"&&st.tab!=="sim"&&packetRows(sim,g.id)?.players?.length){const jump=btn("Projected Box Score",false,()=>{st.simView="box";onTab("sim")},"box-score-jump");actions.append(jump)}
 sub.append(left,actions);host.append(sub);
 const v=el("div",undefined,"nfl-venue-context");venueContext(v,g);if(v.childNodes.length)host.append(v);
 if(st.tab!=="live"){
  host.append(el("span","Regular season W–L–T entering this game","match-record-caption"));
  const grid=el("div",undefined,"team-record-grid");
  for(const [side,team] of [["away",g.away],["home",g.home]]){const group=el("div",undefined,"team-record-group"),h=el("h3");h.append(teamLink(team,"")," · "+(g.neutral?"Neutral":side==="away"?"Away":"Home"));group.append(h,matchupRecord(g,side,team));grid.append(group)}
  host.append(grid)
 }
}
function reveal(container,target){
 if(!target||!container?.getBoundingClientRect)return;
 const row=container.getBoundingClientRect(),b=target.getBoundingClientRect();
 if(container.scrollWidth>container.clientWidth){if(b.left<row.left)container.scrollLeft+=b.left-row.left-4;else if(b.right>row.right)container.scrollLeft+=b.right-row.right+4}
 if(container.scrollHeight>container.clientHeight){if(b.top<row.top)container.scrollTop+=b.top-row.top-4;else if(b.bottom>row.bottom)container.scrollTop+=b.bottom-row.bottom+4}
}
function tabBtn(label,active,action,cls="tab"){
 const b=btn(label,active,action,cls);b.removeAttribute("aria-pressed");b.setAttribute("role","tab");b.setAttribute("aria-selected",String(active));b.setAttribute("aria-controls","pane");return b
}
function arrows(row){
 row.onkeydown=e=>{
  if(e.target?.getAttribute("role")!=="tab")return;
  const d={ArrowLeft:-1,ArrowUp:-1,ArrowRight:1,ArrowDown:1}[e.key],tabs=[...row.querySelectorAll('[role="tab"]')],i=tabs.indexOf(e.target);
  if(!tabs.length||i<0||(!d&&e.key!=="Home"&&e.key!=="End"))return;
  e.preventDefault();const j=e.key==="Home"?0:e.key==="End"?tabs.length-1:(i+d+tabs.length)%tabs.length;tabs[j].focus({preventScroll:true});reveal(row,tabs[j])
 };
}
function spreadPreview(g){
 const row=(hist.market_quotes||[]).filter(q=>q.event_id===g.id&&q.book==="draftkings"&&q.market==="spreads"&&[g.home,g.away].includes(q.side)&&q.line<0)
   .sort((a,b)=>Date.parse(b.observed_at)-Date.parse(a.observed_at))[0];
 return row?row.side+" "+amt(row.line):""
}
function freshSlate(g){
 const item=sidebarLive.get(g.id);
 return item?.running&&Date.now()-item.checkedAt>=90000?{...item,label:"Last known score"+item.score,running:false}:item
}
function railSignal(g,host){
 const live=freshSlate(g),running=live?.running===true;
 const tag=live?.label||(g.status==="final"?"Final · "+g.away_score+"–"+g.home_score:spreadPreview(g)||status(g));
 host.replaceChildren();
 if(running){const dot=el("span",undefined,"slate-live-dot");dot.setAttribute("aria-hidden","true");host.append(dot)}
 host.append(el("span",tag));return tag
}
function applyTracker(g,packet){
 if(!packet||packet.gameId!==g.id||!["running","final","interrupted","pregame"].includes(packet.state))return;
 if(!packet.verified)return;
 const running=packet.liveFresh===true;
 const both=Number.isFinite(packet.away)&&Number.isFinite(packet.home),score=both?" · "+packet.away+"–"+packet.home:"";
 const label=running?(packet.statusLabel==="Halftime"?"Halftime":"Live")+score:packet.stale?"Last known score"+score:packet.state==="final"?"Final"+score:packet.state==="interrupted"?(packet.statusLabel||"Delayed"):"Pregame";
 sidebarLive.set(g.id,{label,running,checkedAt:packet.scoreCheckedAt,score});
 const signal=[...$("games").querySelectorAll(".game")].find(b=>b.dataset.event===g.id)?.querySelector(".slate-game-note");
 if(signal){const label=railSignal(g,signal);signal.closest("button")?.setAttribute("aria-label",teamName(g.away)+" at "+teamName(g.home)+", "+label)}
 if(current?.id===g.id){const b=$("matchup-status");if(b){b.textContent=label;b.classList.toggle("warn",running)}}
}
function renderRail(gs){
 const rail=$("games"),pos=[rail.scrollLeft,rail.scrollTop],focus=rail.contains(document.activeElement)?document.activeElement.dataset.event:null;
 rail.replaceChildren();$("slate").textContent="Week "+st.week+" slate";
 let active;
 for(const g of gs){
  const selected=current?.id===g.id,b=tabBtn("",selected,()=>{if(selected)return;st.id=g.id;st.book="draftkings";reset();render(true)},"game");
  b.dataset.event=g.id;if(selected)active=b;
  const teams=el("span",undefined,"slate-teams");[g.away,g.home].forEach((team,i)=>{if(i)teams.append(el("span","@","slate-at"));const club=el("span",undefined,"slate-team");club.dataset.team=team;club.append(logo(team),team);teams.append(club)});
  const d=Date.parse(g.kickoff),when=Number.isFinite(d)?shortDay.format(d)+" · "+tipClock.format(d)+" CT":"Kickoff TBD";
  const sig=el("span",undefined,"slate-game-note"),label=railSignal(g,sig);
  b.append(teams,el("small",when,"slate-date"),sig);
  b.setAttribute("aria-label",teamName(g.away)+" at "+teamName(g.home)+", "+when+", "+label);b.tabIndex=selected?0:-1;rail.append(b)
 }
 rail.scrollLeft=pos[0];rail.scrollTop=pos[1];reveal(rail,active);arrows(rail);
 if(focus)[...rail.children].find(b=>b.dataset.event===focus)?.focus({preventScroll:true})
}
function renderMobile(){
 const nav=$("mobile-nav"),menu=$("mobile-research-menu"),research=nav?.querySelector('[data-nav="research"]');if(!research||!menu)return;
 for(const b of nav.querySelectorAll(".mobile-nav-action")){
  const key=b.dataset.nav,current=key==="board"?boardTabs.includes(st.tab):key==="research"?!["model","stats",...boardTabs].includes(st.tab):st.tab===key;
  if(current)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");
  b.onclick=()=>{if(key==="research"){researchOpen=!researchOpen;renderMobile();if(researchOpen)menu.querySelector("button")?.focus({preventScroll:true});return}
   researchOpen=false;onTab(key==="board"?"live":key)};
 }
 research.setAttribute("aria-expanded",String(researchOpen));menu.hidden=!researchOpen;menu.replaceChildren();
 if(researchOpen)for(const [id,label] of researchTabs){const b=btn(label,id===st.tab,()=>{researchOpen=false;onTab(id);research.focus({preventScroll:true})},"mobile-research-item");if(id===st.tab)b.setAttribute("aria-current","page");menu.append(b)}
}
function render(push=false){
 document.body.classList.toggle("nfl-profile-page",st.tab==="stats"&&!!window.PulseNFLProfiles);
 const detail=$("detail");
 detail.classList.toggle("scoreboard-selected",st.tab==="live");detail.classList.toggle("board-section",boardTabs.includes(st.tab));
 const seasons=[...new Set(games.map(g=>g.season))].sort((a,b)=>b-a);
 if(!seasons.includes(st.season))st.season=model?.season||seasons[0];
 const weekList=games.filter(g=>g.season===st.season&&(!g.type||g.type==="REG"));
 const weeks=[...new Set(weekList.map(g=>g.week))].sort((a,b)=>a-b);
 if(!weeks.includes(st.week))st.week=weeks.at(-1);
 const gs=weekList.filter(g=>g.week===st.week).sort((a,b)=>Date.parse(a.kickoff)-Date.parse(b.kickoff));
 current=gs.find(g=>g.id===st.id)||gs.find(g=>sidebarLive.get(g.id)?.running)||gs.find(g=>g.status!=="final")||gs[0]||null;st.id=current?.id||"";url(push);
 const dates=gs.map(g=>Date.parse(g.kickoff)).filter(Number.isFinite);
 $("season-label").textContent=st.season+" NFL season"+(dates.length?" / "+shortDay.format(Math.min(...dates))+"–"+shortDay.format(Math.max(...dates)):"");
 const seasonMenu=el("select");seasonMenu.setAttribute("aria-label","Season");for(const yr of seasons)seasonMenu.add(new Option(yr,yr));seasonMenu.value=st.season;
 seasonMenu.onchange=()=>{st.season=Number(seasonMenu.value);st.week=st.season===model?.season?model.week:null;st.id="";reset();render(true)};
 const weeksEl=$("weeks"),weekScroll=weeksEl.scrollLeft;
 const weekNodes=weeks.map(w=>tabBtn("Week "+w,w===st.week,()=>{st.week=w;st.id="";reset();if(st.tab!=="stats")st.tab="live";render(true)},"week"));
 weeksEl.replaceChildren(seasonMenu,...weekNodes);weeksEl.scrollLeft=weekScroll;reveal(weeksEl,weekNodes.find(b=>b.getAttribute("aria-selected")==="true"));arrows(weeksEl);
 renderRail(gs);
 const tabs=$("tabs"),pos=tabs.scrollLeft;
 tabs.replaceChildren(...controls.map(([id,name])=>{const b=tabBtn(name,id===st.tab,()=>onTab(id));b.dataset.pane=id;return b}));
 tabs.scrollLeft=pos;reveal(tabs,tabs.querySelector('[aria-selected="true"]'));arrows(tabs);
 $("team-directory").href=href();renderMobile();addMatch(current);
 const pane=$("pane"),scene=st.id+"|"+st.tab+"|"+st.simView;
 const changed=pane.dataset.scene&&pane.dataset.scene!==scene;renderPane();pane.dataset.scene=scene;
 if(changed&&!matchMedia("(prefers-reduced-motion: reduce)").matches){
  for(const [i,card] of [...pane.querySelectorAll(".market-group")].slice(0,15).entries()){card.style.setProperty("--card-enter-delay",Math.min(i*28,224)+"ms");card.classList.add("card-enter")}
 }
}
let clearPropPicker=null,clearPropView=null;
function fetchDirectory(){
 return directoryLoad||=(Promise.allSettled([read("./data/nfl-rosters.json"),read("./data/nfl-profile-stats.json")]).then(([rosters,stats])=>{
  directory={...(rosters.value||{}),rows:stats.value?.rows||[]};
  if(st.tab==="stats"||st.tab==="props")renderPane();
 }))
}
function renderPane(){
 window.PulseNFLTracker?.unmount();
 if(clearPropPicker){clearPropPicker();clearPropPicker=null}
 if(clearPropView){clearPropView();clearPropView=null}
 const host=$("pane");host.replaceChildren();const g=current;
 if(st.tab==="research"){research(host);return}
 if(st.tab==="stats"){
  if(window.PulseNFLProfiles){
   fetchDirectory();
   if(!directory&&st.profilePlayer){empty(host,"Loading player profile…");return}
   window.PulseNFLProfiles.render(host,{history:hist,season:st.season,team:st.profileTeam,player:st.profilePlayer,href,directory});
   return
  }
  if(g)statsPane(g,host);return
 }
 if(!g){empty(host,"Select a game.");return}
 const f=packetRows(model,g.id);
 if(st.tab==="model"){modelPane(g,host,f);return}
 if(st.tab==="injury"){injuryPane(g,host,f,packetRows(sim,g.id));return}
 if(st.tab==="sim"){simPane(g,host,packetRows(sim,g.id));return}
 if(st.tab==="props"){propsPane(g,host,packetRows(props,g.id));return}
 if(st.tab==="lines"||st.tab==="history"){linePane(g,host,st.tab==="history");return}
 if(window.PulseNFLTracker){
  const live=el("div");host.append(live);
  window.PulseNFLTracker.mount(live,g,{onUpdate:data=>applyTracker(g,data),teamLink:(side,team)=>teamLink(team||g[side],"scorebox-team-link"),teamRecord:(side,team)=>matchupRecord(g,side,team||g[side])});
  scoreboardMarkets(g,host);
  const info=el("details",undefined,"methodology-drawer nfl-game-context"),body=el("div",undefined,"methodology-body");
  info.append(el("summary","Venue and game conditions"),body);if(g.stadium)body.append(el("p",g.stadium,"desc"));venueContext(body,g);if(body.childNodes.length)host.append(info);
 }else{
  host.append(el("h2","Matchup overview"));
  if(g.status==="final")cards(host,[[g.away+" final",n(g.away_score,0)],[g.home+" final",n(g.home_score,0)]]);
  else empty(host,"The live tracker is unavailable. Recorded lines and model views are still available.");
 }

}
function controlIcon(kind){
 const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),path=document.createElementNS(ns,"path");
 svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("width","18");svg.setAttribute("height","18");
 svg.setAttribute("aria-hidden","true");svg.setAttribute("focusable","false");svg.setAttribute("fill","none");
 svg.setAttribute("stroke","currentColor");svg.setAttribute("stroke-width","1.8");svg.setAttribute("stroke-linecap","round");
 path.setAttribute("d",kind==="search"?"M10.8 17.2a6.4 6.4 0 1 1 0-12.8 6.4 6.4 0 0 1 0 12.8ZM15.4 15.4 20 20":"m6 6 12 12M18 6 6 18");
 svg.append(path);return svg;
}
function searchControl(placeholder,label=placeholder,initial=""){
 const field=el("div",undefined,"search-field"),icon=controlIcon("search"),input=el("input"),clear=el("button",undefined,"search-clear");
 input.type="search";input.placeholder=placeholder;input.setAttribute("aria-label",label);input.value=initial;
 icon.classList.add("search-icon");clear.type="button";clear.setAttribute("aria-label","Clear search");
 clear.append(controlIcon("clear"));field.append(icon,input,clear);
 function sync(){clear.hidden=input.value==="";}
 function reset(){input.focus({preventScroll:true});input.value="";input.dispatchEvent(new Event("input",{bubbles:true}));}
 input.addEventListener("input",sync);input.addEventListener("keydown",e=>{if(e.key==="Escape"&&input.value){e.preventDefault();e.stopPropagation();reset();}});
 clear.onclick=reset;sync();return {field,input};
}
function scoreboardMarkets(g,host){
 const root=el("section",undefined,"pulse nfl-score-markets"),quick=el("div",undefined,"matchup-actions box-score-quick quick-utilities");
 const forecasts=packetRows(sim,g.id);
 if(forecasts?.players?.length)quick.append(btn("Projected Box Score",false,()=>{st.simView="box";onTab("sim")},"box-score-jump"));
 if(quick.children.length)root.append(quick);
 const gameRows=(hist.market_quotes||[]).filter(r=>r.event_id===g.id&&r.phase==="pregame");
 const propRows=(sourcedPropArchive?.games?.[g.id]||[]).filter(r=>Number.isFinite(r.line)&&Number.isFinite(r.over)&&Number.isFinite(r.under));
 const books=["draftkings",...new Set(gameRows.map(q=>q.book).filter(k=>k!=="draftkings"))];
 const filters=el("div",undefined,"pulse-filters");filters.setAttribute("aria-label","Scoreboard markets");
 const fields=[["all","All"],["h2h","Moneyline"],["spreads","Spread"],["totals","Total"],["player","Props"]];
 const controls=el("div",undefined,"toolbar"),book=el("select");
 book.setAttribute("aria-label","Scoreboard sportsbook");books.forEach(k=>book.add(new Option(pretty(k),k)));book.value=books.includes(st.book)?st.book:"draftkings";
 const {field,input}=searchControl("Search markets","Search scoreboard markets");
 const meta=el("div",undefined,"freshness");meta.append(el("strong","Captured pregame prices"),el("small","Not live sportsbook odds"));
 controls.append(book,field);const result=el("div");root.append(meta,filters,controls,result);host.append(root);
 let filter="all";
 for(const [id,label] of fields){
  const b=btn(label,id==="all",()=>{filter=id;for(const k of filters.children)k.setAttribute("aria-pressed",String(k===b));paint()});
  b.dataset.filter=id;filters.append(b)
 }
 function selected(list,key){
  const m=new Map();for(const r of list){const k=key(r),prev=m.get(k);if(!prev||Date.parse(prev.observed_at)<Date.parse(r.observed_at))m.set(k,r)}return [...m.values()]
 }
 function paint(){
  result.replaceChildren();const q=keyText(input.value),isProp=filter==="player";
  const matches=(...v)=>!q||keyText(v.join(" ")).includes(q);
  const latest=selected(gameRows.filter(x=>x.book===book.value),r=>r.market+"|"+r.side);
  const rows=latest.filter(r=>!isProp&&(filter==="all"||filter===r.market)&&matches(pretty(r.market),r.side,pretty(r.side),teamName(r.side)));
  rows.sort((a,b)=>["h2h","spreads","totals"].indexOf(a.market)-["h2h","spreads","totals"].indexOf(b.market));
  if(rows.length)table(result,["Market","Side","Line","Odds","Quote time"],rows.map(r=>[pretty(r.market),pretty(r.side),Number.isFinite(r.line)?(r.market==="spreads"?amt(r.line):n(r.line,1)):"—",amt(r.price),time(r.quote_at)]));
  const names={player_pass_yds:"Passing yards",player_rush_yds:"Rushing yards",player_reception_yds:"Receiving yards",player_receptions:"Receptions"};
  const pl=book.value==="draftkings"&&(filter==="all"||isProp)?selected(propRows,r=>[r.player,r.market,r.line].join("|")).filter(r=>matches(r.player,names[r.market]||r.market)):[];
  if(pl.length){
   const d=el("details",undefined,"methodology-drawer");d.open=isProp;d.append(el("summary","DraftKings player props · "+pl.length+" archived lines"));result.append(d);
   table(d,["Player","Market","Line","Over / Under","Observed"],pl.slice(0,18).map(r=>[r.player,names[r.market]||pretty(r.market),n(r.line),amt(r.over)+" / "+amt(r.under),time(r.observed_at)]));
   d.append(btn("Open Player Props",false,()=>onTab("props"),"deck-toggle"));
  }
  if(!rows.length&&!pl.length)empty(result,isProp?"No captured player prop lines match this selection.":"No captured prices match this selection.");
 }
 input.oninput=paint;book.onchange=()=>{st.book=book.value;paint()};paint();
}
function cdf(x){
 const s=x<0?-1:1,t=1/(1+.3275911*Math.abs(x)/Math.SQRT2);
 return (1+s*(1-(((((1.061405429*t-1.453152027)*t)+1.421413741)*t-.284496736)*t+.254829592)*t*Math.exp(-x*x/2)))/2;
}
function projectedSide(f,r,g){
 if(!f)return null;
 if(r.market==="h2h")return r.side===g.home?f.p_home:r.side===g.away?f.p_away:null;
 const m=r.market==="totals"?f.projected_total:r.side===g.home?f.projected_margin:-f.projected_margin;
 const sd=r.market==="totals"?f.total_sd:f.margin_sd;
 if(!Number.isFinite(m)||!Number.isFinite(sd)||sd<=0||!Number.isFinite(r.line))return null;
 const over=r.market!=="totals"||r.side==="over",line=r.market==="totals"?r.line:-r.line;
 const win=over?1-cdf((Math.floor(line)+.5-m)/sd):cdf((Math.ceil(line)-.5-m)/sd);
 const loss=over?cdf((Math.ceil(line)-.5-m)/sd):1-cdf((Math.floor(line)+.5-m)/sd);
 return win+loss>0?win/(win+loss):null;
}
function segments(title,choices,value,onChange){
 const f=el("fieldset",undefined,"segment-group"),o=el("div",undefined,"segment-options");f.dataset.control=title;
 o.setAttribute("role","radiogroup");o.setAttribute("aria-label",title);f.append(el("legend",title,"segment-label"),o);
 choices.forEach(([k,name],i)=>{const b=el("button",name,"segment-option");b.type="button";b.setAttribute("role","radio");b.setAttribute("aria-checked",String(k===value));b.tabIndex=k===value?0:-1;b.onclick=()=>onChange(k);
  b.onkeydown=e=>{const d={ArrowLeft:-1,ArrowUp:-1,ArrowRight:1,ArrowDown:1}[e.key];if(!d&&e.key!=="Home"&&e.key!=="End")return;e.preventDefault();onChange(choices[e.key==="Home"?0:e.key==="End"?choices.length-1:(i+d+choices.length)%choices.length][0])};o.append(b)});
 return f
}
function linePane(g,host,archive){
 host.append(el("h2",archive?"Captured line history":"Game Lines"));
 const all=(hist.market_quotes||[]).filter(x=>x.event_id===g.id);
 const manual=sourcedPropArchive?.manual_game_lines?.[g.id];
 if(manual?.rows?.length&&(!archive||!all.length)){
  const snapshots=[...(manual.followups||[]),{...manual,label:"6 p.m. pregame snapshot"}];
  for(const capture of snapshots){
   if(!capture.rows?.length)continue;
   const pane=el("details",undefined,"methodology-drawer");
   pane.append(el("summary","DraftKings app · "+capture.label));
   pane.append(el("p","Recorded from the app, separately from the automated feed. Times are approximate capture times, not bookmaker updates or official closing prices.","nfl-faint"));
   table(pane,["Market","Side","Line","Odds","Seen"],capture.rows.map(x=>[x.market,pretty(x.side),x.line===null?"—":x.market==="Spread"?amt(x.line):String(x.line),amt(x.price),time(x.observed_at)]));
   host.append(pane);
  }
 }
 if(!all.length){empty(host,"No automated sportsbook quotes for this game.");propArchive(g,host);return}
 const books=[...new Set(all.map(x=>x.book))].sort((a,b)=>a==="draftkings"?-1:b==="draftkings"?1:a.localeCompare(b));
 if(!books.includes(st.book))st.book=books[0];
 const picker=el("div",undefined,"toolbar");picker.append(segments("Sportsbook",books.map(k=>[k,pretty(k)]),st.book,k=>{st.book=k;renderPane();$( "pane").querySelector('[data-control="Sportsbook"] [aria-checked="true"]')?.focus({preventScroll:true})}));host.append(picker);
 let rows=all.filter(x=>x.book===st.book).sort((a,b)=>Date.parse(b.observed_at)-Date.parse(a.observed_at)||String(a.market).localeCompare(String(b.market)));
 if(!archive){const seen=new Set();rows=rows.filter(x=>{const k=JSON.stringify([x.market,x.side]);if(seen.has(k))return false;seen.add(k);return true;});}
 const f=archive?null:packetRows(model,g.id);
 table(host,["Market","Side","Line","Odds",archive?"Observed":"Quote time",...(f?["EPA Ridge chance"]:[])],rows.map(x=>[pretty(x.market),pretty(x.side),x.line!==null?amt(x.line):"—",amt(x.price),time(archive?x.observed_at:x.quote_at),...(f?[p(projectedSide(f,x,g))]:[])]));
 if(archive){
  const groups=new Map();
  for(const r of rows){
   const id=JSON.stringify([r.market,r.quote_at,r.observed_at]);
   if(!groups.has(id))groups.set(id,[]);
   groups.get(id).push(r);
  }
  const two=[...groups.values()].filter(v=>v.length===2&&new Set(v.map(r=>r.side)).size===2);
  const paired=two.sort((a,b)=>Date.parse(a[0].observed_at)-Date.parse(b[0].observed_at)||Date.parse(a[0].quote_at)-Date.parse(b[0].quote_at));
  if(paired.length){
   host.append(el("h3","First and last observed pairs","nfl-sub"));
   const fields=(v)=>v.map(r=>pretty(r.side)+(Number.isFinite(r.line)?" "+amt(r.line):"")+" ("+amt(r.price)+")").join(" · ");
   table(host,["Market","First observed","Latest pregame","Distinct pairs"],["h2h","spreads","totals"].flatMap(m=>{
    const x=paired.filter(v=>v[0].market===m);
    if(!x.length)return [];
    const a=x[0],b=x.at(-1);
    return [[pretty(m),fields(a)+" · "+time(a[0].observed_at),x.length===1?"Same observation":fields(b)+" · "+time(b[0].observed_at),x.length]];
   }));
  }
  disclosure(host,"How to read this archive","First observed and latest pregame are collector checkpoints, not official opening or closing prices. The independent archive uses a two-minute pre-kickoff guard, and commit time never substitutes for the feed timestamp. Different thresholds are not a same-line CLV comparison. Sharp-close scores require separate official-close provenance.");
 }
 else disclosure(host,"Methodology & quote rules","Captured pregame quotes, not official closing lines. The model does not use these prices.");
}
function arrowMeter(host,f){if(!Number.isFinite(f.p_home))return;const d=el("div",undefined,"nfl-meter"),a=el("span");a.style.width=Math.max(0,Math.min(100,100*f.p_home))+"%";d.append(a);host.append(d)}
function modelPane(g,host,f){
 host.append(el("h2","NFL EPA Ridge Model"));
 if(!f){empty(host,"No archived EPA Ridge forecast was published before this game. No estimate has been backfilled.");return}
 cards(host,[[g.away+" points",n(f.projected_away)],[g.home+" points",n(f.projected_home)],["Total",n(f.projected_total)],[g.home+" win",p(f.p_home)],[g.away+" win",p(f.p_away)]]);
 arrowMeter(host,f);host.append(el("p","Forecast as of "+time(f.snapshot_asof_utc||model.asof_utc)+(g.week>model.week?" · Provisional beyond current week":"")+(Number.isFinite(f.p_tie)?" · Tie "+p(f.p_tie):""),"nfl-faint"));
 if(f.home_efficiency&&f.away_efficiency)table(host,["EPA per play",g.away,g.home],[["Dropback offense",n(f.away_efficiency.off_pass_epa,3),n(f.home_efficiency.off_pass_epa,3)],["Rush offense",n(f.away_efficiency.off_rush_epa,3),n(f.home_efficiency.off_rush_epa,3)],["Dropback allowed",n(f.away_efficiency.def_pass_epa,3),n(f.home_efficiency.def_pass_epa,3)],["Rush allowed",n(f.away_efficiency.def_rush_epa,3),n(f.home_efficiency.def_rush_epa,3)]]);
 const wind=f.weather_totals;
 if(wind?.status==="applied")host.append(el("p","Outdoor wind adjustment · total only · "+(wind.delta_total_points>=0?"+":"")+n(wind.delta_total_points,2)+" points. Win and spread projections are unchanged.","nfl-faint"));
 const inj=f.injury;
 if(inj){
  const labels=inj.status==="applied"?(inj.scope==="moneyline_and_spread_only"?"Confirmed injuries included in moneyline and spread only":"Confirmed injuries included"):"Baseline forecast · no verified injury adjustment";
  host.append(el("p",labels,"nfl-faint"));
  if(inj.players?.length){const d=el("details",undefined,"methodology-drawer");d.append(el("summary","Pregame injury evidence"));host.append(d);
   table(d,["Player","Team","Status","Prior healthy snap share","Share still in recent team ratings"],inj.players.map(r=>[r.player,r.team,r.confirmed_out?"Confirmed out":String(r.status).toLowerCase()==="dnp"?"Did not practice · game status unconfirmed":pretty(r.status),p(r.healthy_snap_share),p(r.remaining_snap_share)]));
   if(inj.status==="applied")d.append(el("p","Compared with the unchanged Ridge baseline: margin "+n(inj.delta_margin,2)+" points. "+(inj.scope==="moneyline_and_spread_only"?"No injury adjustment to the total.":"Total adjustment: "+n(inj.delta_total,2)+" points."),"nfl-faint"));
  }
 }
 if(f.features)disclosure(host,"What the model used","The model compares offense and defense using team dropback and rushing EPA, success rates, venue and rest. Features only use completed earlier games. Current lines and final scores for the selected game are not inputs.");
}
function injuryPane(g,host,f,simulation){
 host.append(el("h2","Pregame injury evidence"));
 const list=f?.injury?.players||[];
 if(!list.length)empty(host,"No verified pregame injury evidence is published for this matchup.");
 else table(host,["Player","Team","Status","Prior healthy snap share","Share still in recent team ratings"],list.map(r=>[r.player,r.team,r.confirmed_out?"Confirmed out":String(r.status).toLowerCase()==="dnp"?"Did not practice · game status unconfirmed":pretty(r.status),p(r.healthy_snap_share),p(r.remaining_snap_share)]));
 if(simulation?.availability?.scenarios?.length)host.append(btn("View Simulator workload scenarios",false,()=>{st.simView="game";onTab("sim")},"box-score-jump"));
 disclosure(host,"Methodology","Practice status isn't a confirmed starter or absence. EPA Ridge applies injuries to moneyline and spread only. The Simulator applies verified availability to player workload.");
}
function simPlayerRows(f){return (f.players||[]).filter(r=>!f.availability?.unconditional_players_hidden?.includes(r.player_id))}
const simMarkets=[["Passing Yards","Pass yds"],["Pass Attempts","Pass att"],["Completions","Comp"],["Rushing Yards","Rush yds"],["Carries","Carries"],["Receiving Yards","Rec yds"],["Receptions","Catches"],["Targets","Targets"]];
function simBox(host,g,rows){
 host.append(el("h3","Projected Box Score","nfl-sub"));
 if(!rows.length){empty(host,"No projected player box score is available for this matchup.");return}
 for(const t of [g.away,g.home]){
  const group=el("section",undefined,"nfl-box-score");group.append(el("h3",teamName(t),"nfl-sub"));host.append(group);
  const players=new Map(),cols=simMarkets.filter(([key])=>rows.some(r=>r.team===t&&keyText(r.market)===keyText(key)));
  for(const r of rows)if(r.team===t&&r.player_id){const x=players.get(r.player_id)||{id:r.player_id,name:r.player,stats:new Map()};x.stats.set(keyText(r.market),r.mean);players.set(r.player_id,x)}
  if(players.size)table(group,["Player",...cols.map(([,label])=>label)],[...players.values()].map(x=>[profileLink(x.id,t,x.name),...cols.map(([key])=>n(x.stats.get(keyText(key))))]));
 }
 disclosure(host,"Methodology","Each number is the average of published snap simulations, not a live box score or sportsbook line. A dash means no player projection was published for that stat.");
}
function simProps(host,rows){
 if(!rows.length){empty(host,"No simulated player outcome ranges are available.");return}
 const markets=[...new Set(rows.map(r=>r.market))].sort();filterControls(host,markets);
 const q=keyText(st.search),filtered=rows.filter(r=>(!st.market||r.market===st.market)&&(!q||keyText(r.player+" "+r.team).includes(q)));
 if(!filtered.length){empty(host,"No players match this filter.");return}
 table(host,["Player","Team","Market","P10 / P50 / P90","Mean"],filtered.slice(0,st.allPlayers?1000:36).map(r=>[r.player_id?profileLink(r.player_id,r.team,r.player):r.player,r.team,marketName(r),range(r),n(r.mean)]));
 if(!st.allPlayers&&filtered.length>36)host.append(btn("Show all matching players",false,()=>{st.allPlayers=true;renderPane()},"deck-toggle"));
}
function simPane(g,host,f){
 host.append(el("h2","Play-by-play Simulator"));
 if(!f){empty(host,"No validated play-by-play simulation available for this matchup.");return}
 const bar=el("div",undefined,"toolbar");bar.append(segments("Simulator view",[["game","Game lines"],["box","Projected Box Score"],["props","Player props"]],st.simView,k=>{st.simView=k;reset();render(true);$("pane").querySelector('[data-control="Simulator view"] [aria-checked="true"]')?.focus({preventScroll:true})}));host.append(bar);
 const playerRows=simPlayerRows(f);
 if(st.simView==="box"){simBox(host,g,playerRows);return}
 if(st.simView==="props"){simProps(host,playerRows);return}
 cards(host,[[g.away+" points",n(f.projected_away)],[g.home+" points",n(f.projected_home)],[g.home+" win",p(f.p_home)],["Overtime",p(f.p_overtime)]]);
 arrowMeter(host,f);
 if(f.ranges)table(host,["Outcome","10th","Median","90th"],Object.entries(f.ranges).filter(([,v])=>Array.isArray(v)&&v.length===3).map(([k,v])=>[pretty(k),...v.map(x=>n(x))]));
 if(f.metrics)table(host,["Game metric","Simulation"],Object.entries(f.metrics).filter(([,v])=>Number.isFinite(v)).map(([k,v])=>[pretty(k),n(v,2)]));
 const wx=f.weather_total_projection;
 if(Number.isFinite(wx?.projected_total))host.append(el("p","Weather-adjusted total: "+n(wx.projected_total)+" · Outdoor forecast only. Base scores, win probability, and player projections stay unchanged.","nfl-faint"));
 const avail=f.availability;
 if(avail){
  if(avail.verified_out_player_ids?.length||avail.scenarios?.length)host.append(el("p","Availability applied to player workload. Team score path is unchanged by this workload adjustment.","nfl-faint"));
  else host.append(el("p","No verified lineup adjustment. Player workloads use prior roles.","nfl-faint"));
  for(const branch of avail.scenarios||[]){
   const d=el("details",undefined,"methodology-drawer");d.append(el("summary",branch.team+" · "+(branch.condition==="if_cleared_and_starts"?"If "+branch.watched_player+" is cleared and starts":"If "+branch.replacement_player+" starts in place of "+branch.watched_player)));host.append(d);
   d.append(el("p","Conditional only; no probability assigned to this starting-QB scenario.","nfl-faint"));
   table(d,["Player","Market","P10 / P50 / P90","Mean"],(branch.player_rows||[]).map(x=>[x.player,marketName(x),range(x),n(x.mean)]));
  }
 }

 disclosure(host,"Engine and limitations",`${(f.draws||sim.draws||0).toLocaleString()} snap-level simulations. This is a research engine, separate from EPA Ridge and the Player Prop Challenger. Only published official availability is used; a listed roster scenario does not confirm a starter.`);
}
function filterControls(host,options,defaults=""){
 const bar=el("div",undefined,"nfl-actions"),sel=el("select"),inp=el("input");
 sel.setAttribute("aria-label","Prop market");sel.add(new Option("All markets",""));for(const s of options)sel.add(new Option(pretty(s),s));sel.value=st.market||defaults;
 sel.onchange=()=>{st.market=sel.value;rerenderKeepFocus("Prop market")};
 inp.type="search";inp.setAttribute("aria-label","Search player or team");inp.placeholder="Search player or team";inp.value=st.search;
 inp.oninput=()=>{st.search=inp.value;rerenderKeepFocus("Search player or team",inp.selectionStart)};
 bar.append(sel,inp);host.append(bar)
}
function rerenderKeepFocus(label,selection){renderPane();const x=$("pane").querySelector('[aria-label="'+label+'"]');x?.focus();if(x?.type==="search"&&Number.isFinite(selection))x.setSelectionRange(selection,selection)}
function propsPane(g,host,f){
 if(window.NflPropHistory?.mountPicker){
  const details=el("details",undefined,"methodology-drawer nfl-prop-browser");
  details.append(el("summary","DraftKings Player Over/Under History"));
  const panel=el("div");details.append(panel);host.append(details);
  details.addEventListener("toggle",()=>{
   if(details.open&&!clearPropPicker)clearPropPicker=window.NflPropHistory.mountPicker(panel,{season:st.season});
  });
 }
 paperPropsPane(g,host);
 if(window.NflPropView){
  fetchDirectory();
  clearPropView=window.NflPropView.render(host,{game:g,forecast:f,history:hist,directory,archive:sourcedPropArchive,
    filters:st.propFilters,profileHref:(id)=>href({player:id}),onFiltersChange:filters=>{st.propFilters=filters},
    archivePanel:(where,game)=>propArchive(game,where)});
  return
 }
 host.append(el("h2","NFL Player Prop Challenger"));
 const all=f?.rows||[];
 if(!all.length){empty(host,"No Player Prop Challenger predictions are published for this game.");propArchive(g,host);return}
 if(all.some(r=>r.basis==="unweighted_receiving_yards_history_v1"))host.append(el("p","Eligible receiving-yards ranges use up to 12 prior same-team games. Other prop markets use the original forecast. Projection view; paper picks are tracked separately above.","nfl-faint"));

 const markets=[...new Set(all.map(x=>x.market))].sort();filterControls(host,markets);
 const search=keyText(st.search);
 const rows=all.filter(x=>(!st.market||x.market===st.market)&&(!search||keyText(x.player+" "+x.team).includes(search))).slice(0,st.allPlayers?1000:36);
 const verified=rows.some(x=>Number.isFinite(x.line));
 host.append(el("p",verified?"Ranges are bottom-up projections. The separate market and blend columns use matched sharp-book prices only.":"Projection only: no verified sharp prop prices were matched here. DraftKings odds, Over/Under probabilities and market blends are not invented.","nfl-faint"));
 if(!rows.length){empty(host,"No players match that filter.");return}
 table(host,["Player","Market","P10 / P50 / P90","Mean",...(verified?["Line","Raw Over","Market Over","Blend Over"]:[])],rows.map(x=>[x.player_id?profileLink(x.player_id,x.team,x.player+" · "+x.team):x.player+" · "+x.team,marketName(x),range(x),n(x.mean),...(verified?[n(x.line),p(x.p_over),p(x.market_p_over),p(x.blend_p_over)]:[])]));
 if(!st.allPlayers&&rows.length===36)host.append(btn("Show all matching forecasts",false,()=>{st.allPlayers=true;renderPane()}));
 propArchive(g,host);
}
function paperPropsPane(g,host){
 if(paperProps?.policy!=="nfl-props-paper-v1")return;
 const section=el("details",undefined,"methodology-drawer");
 section.append(el("summary","NFL Challenger · Paper Props"));
 section.append(el("p","Simulated only. Exact DraftKings pregame Over/Under prices are locked with one paper unit per qualifying prop. No bets are placed.","nfl-faint"));
 const current=(paperProps.entries||[]).filter(x=>x.event_id===g.id&&x.real_wager===false);
 if(current.length){
  table(section,["Player","Market","Pick","Price","Result","Paper units"],current.map(x=>[x.player,x.market,x.side+" "+x.line,amt(x.price),x.result,x.units==null?"—":amt(Number(x.units.toFixed(2)))]));
 } else {
  section.append(el("p","No qualifying paper picks for this matchup. Picks are not backdated, and need a matched two-way quote and verified game-day reports.","nfl-faint"));
 }
 const rankings=(paperProps.rankings||[]).filter(x=>x.season===g.season);
 if(rankings.length){
  section.append(el("h3","Paper units by market","nfl-sub"));
  const sel=el("select"), report=el("div");sel.setAttribute("aria-label","Paper props week");
  const all=el("option","Season to date");all.value="";sel.append(all);
  const weeks=[...new Set(rankings.map(x=>x.week).filter(Number.isFinite))].sort((a,b)=>b-a);
  for(const w of weeks){const o=el("option","Week "+w);o.value=String(w);sel.append(o)}
  const show=()=>{
   report.replaceChildren();
   const rows=rankings.filter(x=>sel.value?String(x.week)===sel.value:x.week==null).sort((a,b)=>b.units-a.units||a.market.localeCompare(b.market));
   table(report,["Market","W–L","Push / Void","Pending","Unmatched","Paper units"],rows.map(x=>[x.market,x.wins+"–"+x.losses,x.pushes+" / "+x.voids,x.pending,x.unmatched,amt(Number(x.units.toFixed(2)))]));
  };
  sel.addEventListener("change",show);section.append(sel,report);show();
 }
 host.append(section);
}
function propArchive(g,host){
 const pane=el("details",undefined,"methodology-drawer");pane.append(el("summary","Posted prop history"));
 const rows=(hist.props||[]).filter(x=>(x.event_id??x.game_id)===g.id);
 const archived=sourcedPropArchive?.games?.[g.id]||[];
 if(!rows.length&&!archived.length)empty(pane,"No verified historical player-prop quotes captured for this game.");
 if(rows.length)table(pane,["Player","Market","Book","Line","Result"],rows.map(x=>[x.player||x.player_name||x.player_id,marketName(x),pretty(x.book),n(x.line),x.result||"—"]));
 if(archived.length){
  const origin=sourcedPropArchive?.source_by_game?.[g.id];
  if(origin?.source==="DraftKings screen recording")pane.append(el("p","Source: DraftKings screen recording. Times reflect when the prices appeared in the recording, not when the book updated them.","nfl-faint"));
  if(archived.some(x=>x.source!=="DraftKings screen recording")){
   const attribution=el("a","PropLine archive · CC BY 4.0");attribution.href="https://huggingface.co/datasets/propline/graded-player-props-sample";attribution.rel="noopener noreferrer";pane.append(attribution);
  }
  pane.append(el("p","First and last pregame captures in this archive. Includes alternate thresholds; these are not paper picks or official bookmaker closes.","nfl-faint"));
  for(const [phase,label] of [["first_observed","First observed · screen recording"],["pregame_followup","6 p.m. pregame · screen recording"],["pregame_645","6:45 p.m. pregame · screen recording"],["opening","Opening · first observed"],["closing","Closing · last observed"]]){
   const list=archived.filter(x=>x.phase===phase);
   if(!list.length)continue;
   const d=el("details",undefined,"methodology-drawer");d.append(el("summary",label+" · "+list.length+" paired lines"));pane.append(d);
   const names={player_pass_yds:"Passing yards",player_rush_yds:"Rushing yards",player_reception_yds:"Receiving yards",player_receptions:"Receptions"};
   table(d,["Player","Market","Line","Over","Under","Seen"],list.map(x=>{const ids=[...new Set((hist.players||[]).filter(r=>r.event_id===g.id&&keyText(r.name)===keyText(x.player)).map(r=>r.id))];return [ids.length===1?profileLink(ids[0],x.team,x.player):x.player,names[x.market]||pretty(x.market),(Number.isFinite(x.line)?String(x.line):"—"),x.over>0?"+"+x.over:String(x.over),x.under>0?"+"+x.under:String(x.under),time(x.observed_at)]}));
  }
 }
 host.append(pane);
}
function statsPane(g,host){
 const t=st.team||g.home, team=hist.teams?.[t];
 host.append(el("h2","Teams & Players"));
 const b=el("div",undefined,"nfl-actions");for(const k of [g.away,g.home])b.append(btn(hist.teams?.[k]?.name||k,t===k,()=>{st.team=k;st.search="";renderPane()}));host.append(b);
 const historyRows=prior(g,t);
 cards(host,[["Entering game",records(count(historyRows,t))],["Last five",records(count(historyRows.slice(0,5),t))],["Home",records(count(historyRows.filter(x=>x.home===t&&!x.neutral),t))],["Away",records(count(historyRows.filter(x=>x.away===t&&!x.neutral),t))]]);
 table(host,["Week","Matchup","Final"],historyRows.slice(0,5).map(x=>[x.week,x.away+" @ "+x.home,x.away_score+"–"+x.home_score]));
 const q=keyText(st.search),inp=el("input");inp.type="search";inp.placeholder="Search past player games";inp.setAttribute("aria-label","Search past player games");inp.value=st.search;inp.oninput=()=>{st.search=inp.value;rerenderKeepFocus("Search past player games",inp.selectionStart)};host.append(el("h3","Player game logs","nfl-sub"),inp);
 const logs=(hist.players||[]).filter(r=>r.team===t&&r.season===g.season&&r.week<g.week&&(!q||keyText(r.name).includes(q))).sort((a,b)=>b.week-a.week||a.name.localeCompare(b.name)).slice(0,st.allPlayers?250:24);
 if(!logs.length)empty(host,"No matching player games before this week.");
 table(host,["Player","Week","Pass yds","Rush yds","Rec yds","Receptions","Targets","Carries"],logs.map(x=>[x.name,x.week,x.passing_yards,x.rushing_yards,x.receiving_yards,x.receptions,x.targets,x.carries]));
 if(logs.length===24&&!st.allPlayers)host.append(btn("Show more player history",false,()=>{st.allPlayers=true;renderPane()}));
}
function research(host){
 host.append(el("h2","Research & validation"));const v=model?.validation||{},c=hist.coverage||{};
 host.append(el("h3","EPA Ridge · held-out results","nfl-sub"));
 cards(host,[["Moneyline Brier",n(v.moneyline?.brier,4)],["Moneyline log loss",n(v.moneyline?.log_loss,4)],["Margin MAE",n(v.margin_mae,2)],["Total MAE",n(v.total_mae,2)],["Graded decisions",n(v.moneyline?.n,0)]]);
 const bench=v.sharp_close||v.sharp_benchmark||v.benchmark;
 const verified=(bench?.verified_pairs??bench?.n??0)>0;
 empty(host,verified?bench.status||"Verified matched sharp closes in the separate benchmark.":"Sharp closing-line benchmark unavailable. No matched, verified sharp closes are in this build; current Circa snapshots and unlabeled historical consensus are not treated as sharp closes.");
 if(v.design)host.append(el("p",v.design,"nfl-faint"));
 if(v.reliability?.length)table(host,["Probability band","Games","Avg. forecast","Actual rate"],v.reliability.map(x=>[p(x.low)+"+",x.n,p(x.predicted),p(x.observed)]));
 if(props?.validation){
  host.append(el("h3","Player Prop Challenger · held-out distribution error","nfl-sub"));
  if(props.validation.scope)host.append(el("p",props.validation.scope+" · Lower CRPS is better.","nfl-faint"));
  table(host,["Market","Graded","Challenger CRPS","Recent-history CRPS"],Object.entries(props.validation.markets||{}).map(([k,v])=>[k,v.n,n(v.crps,3),n(v.baseline_crps,3)]));
  if(!props.validation.strict_sharp_closing_overlap)empty(host,"No eligible sharp prop closes for Brier, log loss, or closing-line comparison.");
 }
 if(sim?.validation){
  const full=sim.full_holdout_2024_2025,agg=full?.validation||sim.validation.aggregate;
  host.append(el("h3","Snap simulator · historical calibration check","nfl-sub"));
  if(full){
   host.append(el("p","Launch engine · 2024–25 holdout · "+agg.games+" games × "+full.draws_per_game.toLocaleString()+" trials. Research only, with no sharp-close comparison.","nfl-faint"));
   cards(host,[["Win Brier",n(agg.win_brier,4)],["Margin MAE",n(agg.margin_mae,2)],["Total MAE",n(agg.total_mae,2)]]);
  }else if(sim.validation.label)host.append(el("p",sim.validation.label,"nfl-faint"));
  if(agg?.metrics)table(host,["Measure","Simulated","Observed"],Object.entries(agg.metrics).map(([k,v])=>[pretty(k),k==="overtime"?p(v.simulated):n(v.simulated,2),k==="overtime"?p(v.observed):n(v.observed,2)]));
  if(full){const download=el("a","View full simulator validation report");download.href="./data/snap-holdout-2024-2025.json";host.append(download);}
  else if(agg?.games)host.append(el("p",agg.games+" held-out games sampled · diagnostic, not full-season validation.","nfl-faint"));
  if(sim.coverage?.notes)disclosure(host,"Snap engine data and limits",sim.coverage.notes.join(" "));
 }
 disclosure(host,"Coverage",`Game archive: ${c.game_archive_rows??"—"} games since ${c.game_archive_from??"—"}. Player logs: ${c.player_rows??0}. Verified prop odds: ${c.props_rows??0}. Live game quote rows: ${c.market_quote_rows??0}.`);
}
document.addEventListener("DOMContentLoaded",async()=>{
 const motion=$("scenery-motion"),mast=$("pulse-masthead"),motionMode=matchMedia("(prefers-reduced-motion: reduce)");let pause=false;
 try{pause=localStorage.getItem("pulse-scenery-paused")==="1"}catch{}
 const sync=()=>{mast.dataset.sceneryPaused=String(pause||motionMode.matches);motion.hidden=motionMode.matches;motion.setAttribute("aria-pressed",String(pause));motion.setAttribute("aria-label",pause?"Play scenery":"Pause scenery")};
 motion.onclick=()=>{pause=!pause;try{localStorage.setItem("pulse-scenery-paused",pause?"1":"0")}catch{}sync()};motionMode.addEventListener?.("change",sync);sync();
 document.addEventListener("keydown",e=>{if(e.key==="Escape"&&researchOpen){researchOpen=false;renderMobile();$("mobile-nav").querySelector('[data-nav="research"]')?.focus()}});
 document.addEventListener("click",e=>{if(researchOpen&&!$("mobile-nav").contains(e.target)){researchOpen=false;renderMobile()}});
 try{
  [hist,model,props,sim,venueWeather,sourcedPropArchive,paperProps]=await Promise.all([read("./data/history.json"),read("./data/model.json"),read("./data/props.json").catch(()=>null),read("./data/sim.json").catch(()=>null),read("./data/venue-weather.json").catch(()=>null),read("./data/prop-archive.json").catch(()=>null),read("./data/paper-props.json").catch(()=>null)]);
  games=hist.game_history||[];if(!games.length)throw Error("schedule unavailable");
  st.season=st.season||model.season||Math.max(...games.map(x=>x.season));st.week=st.week||model.week||1;
  $("built").textContent="Board checked "+time(hist.coverage?.updated_at);
  $("coverage").textContent=(hist.coverage?.props_status||"Prop history coverage unavailable")+" · "+(hist.coverage?.sharp_close_status||"Sharp-close coverage unavailable")+" · Updated "+time(hist.coverage?.updated_at)+".";
  render();
  window.addEventListener("hashchange",()=>{const next=route();Object.assign(st,next);reset();render();if(next.tab==="stats"&&matchMedia("(max-width:760px)").matches)$("detail").scrollIntoView({block:"start"})});
 }catch(e){$("status").textContent="NFL data couldn’t load. Refresh to try again.";console.error(e)}
});
