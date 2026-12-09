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
function table(host,head,rows){
 if(!rows.length)return;
 const wrap=el("div",undefined,"tablewrap nfl-table"),t=el("table"),h=el("thead"),hr=el("tr"),b=el("tbody");
 for(const label of head){const th=el("th",label);th.scope="col";hr.append(th)}
 h.append(hr);
 for(const row of rows){const tr=el("tr");row.forEach((v,i)=>{const td=el("td");if(v&&typeof v==="object"&&v.nodeType)td.append(v);else td.textContent=v??"—";td.dataset.label=head[i];tr.append(td)});b.append(tr)}
 t.append(h,b);wrap.append(t);host.append(wrap);
}
function cards(host,items){
 const row=el("div",undefined,"nfl-pair");
 for(const [label,value] of items){const c=el("div",undefined,"nfl-kpi");c.append(el("small",label),el("b",value));row.append(c)}
 host.append(row);
}
function disclosure(host,label,body){const d=el("details",undefined,"methodology-drawer");d.append(el("summary",label),el("p",body,"note"));host.append(d)}
function range(row){return [row?.p10,row?.p50,row?.p90].map(x=>n(x)).join(" / ")}
function keyText(k){return String(k??"").toLowerCase().replace(/[^a-z0-9]/g,"")}
function records(rec){return rec?[rec.wins,rec.losses,...(rec.ties?[rec.ties]:[])].join("–"):"—"}
const marketName=x=>pretty(x.market??x.stat??"");
function packetRows(packet,id){const g=packet?.games?.[id]||(Array.isArray(packet?.games)?packet.games.find(x=>x.id===id):null);return g||null}
const controls=[["live","Scoreboard"],["lines","Game Lines"],["props","Player Props"],["history","Line History"],["sim","Simulator"],["model","Model"],["stats","Teams & Players"],["research","Research"]];
const validTab=tab=>controls.some(([id])=>id===tab)?tab:"live";
const route=()=>{const q=new URLSearchParams(location.hash.slice(1));return {season:Number(q.get("season"))||null,week:Number(q.get("week"))||null,id:q.get("game")||"",tab:validTab(q.get("tab")),profileTeam:q.get("team")||"",profilePlayer:q.get("player")||""}};
const st={...route(),book:"",search:"",market:"",team:"",sort:"",allPlayers:false};
let hist,model,props,sim, games=[], current=null, directory=null, directoryLoad=null;
function href(params={}){
 const q={season:st.season,week:st.week,game:st.id,tab:"stats",...params};
 return "#"+new URLSearchParams(Object.entries(q).filter(([,v])=>v!=null&&v!=="")).toString();
}
function url(push=false){const next=href({tab:st.tab,team:st.tab==="stats"?st.profileTeam:"",player:st.tab==="stats"?st.profilePlayer:""});if(location.hash!==next)history[push?"pushState":"replaceState"](null,"",next)}
function reset(){st.search="";st.market="";st.sort="";st.team="";st.allPlayers=false}
function profileLink(player,team,name){
 const a=el("a",name,"nfl-profile-link");a.href=href({player,team});
 return a;
}
function btn(label,active,action,css=""){const b=el("button",label,css);b.type="button";b.setAttribute("aria-pressed",String(active));if(active)b.classList.add("active");b.onclick=action;return b}
function onTab(id){st.tab=id;st.profileTeam="";st.profilePlayer="";reset();render(true);if(matchMedia("(max-width:760px)").matches)$("detail").scrollIntoView({block:"start"})}
function status(g){return g.status==="final"?"Final":Number.isFinite(Date.parse(g.kickoff))&&Date.parse(g.kickoff)<=Date.now()?"Awaiting final":"Pregame"}
function venueRecord(g,club,venue){
 if(!g||g.neutral)return "Neutral site";
 const all=games.filter(x=>x.season===g.season&&x.status==="final"&&x[venue]===club&&Date.parse(x.kickoff)<Date.parse(g.kickoff));
 return venue[0].toUpperCase()+venue.slice(1)+" "+records(count(all,club));
}
function count(rows,team){
 return rows.reduce((o,g)=>{const home=g.home===team;const a=home?g.home_score:g.away_score,b=home?g.away_score:g.home_score;if(Number.isFinite(a)&&Number.isFinite(b))o[a>b?"wins":a<b?"losses":"ties"]++;return o},{wins:0,losses:0,ties:0});
}
function prior(g,code){return games.filter(x=>x.season===g.season&&x.status==="final"&&(x.home===code||x.away===code)&&Date.parse(x.kickoff)<Date.parse(g.kickoff)).sort((a,b)=>Date.parse(b.kickoff)-Date.parse(a.kickoff))}
let venueWeather=null, sourcedPropArchive=null;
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
function addMatch(g){
 const host=$("header");host.replaceChildren();
 if(!g){empty(host,"No games for this week.");return}
 host.append(el("p",time(g.kickoff)+" · "+status(g)+(g.stadium?" · "+g.stadium:""),"nfl-faint"));
 venueContext(host,g);
 const row=el("div",undefined,"nfl-match");
 for(const [v,team] of [["away",g.away],["home",g.home]]){
  const r=prior(g,team);
  const b=el("a",undefined,"nfl-team");b.href=href({team});
  b.append(el("strong",(hist.teams?.[team]?.name||team)+(g.status==="final"?" "+g[v+"_score"]:"")),el("span",team+" · "+records(count(r,team))+" entering game · Last 5 "+records(count(r.slice(0,5),team))),el("span",venueRecord(g,team,v)));
  row.append(b)
 }
 host.append(row);
}
function render(push=false){
 document.body.classList.toggle("nfl-profile-page",st.tab==="stats"&&!!window.PulseNFLProfiles);
 const seasons=[...new Set(games.map(g=>g.season))].sort((a,b)=>b-a);
 if(!seasons.includes(st.season))st.season=model?.season||seasons[0];
 const weekList=games.filter(g=>g.season===st.season&&(!g.type||g.type==="REG"));
 const weeks=[...new Set(weekList.map(g=>g.week))].sort((a,b)=>a-b);
 if(!weeks.includes(st.week))st.week=weeks.at(-1);
 const gs=weekList.filter(g=>g.week===st.week).sort((a,b)=>Date.parse(a.kickoff)-Date.parse(b.kickoff));
 current=gs.find(g=>g.id===st.id)||gs[0]||null;st.id=current?.id||"";url(push);
 $("season-label").textContent=st.season+" NFL season · Week "+st.week+" · Research";
 const seasonMenu=el("select");seasonMenu.setAttribute("aria-label","Season");for(const yr of seasons)seasonMenu.add(new Option(yr,yr));seasonMenu.value=st.season;
 seasonMenu.onchange=()=>{st.season=Number(seasonMenu.value);st.week=st.season===model?.season?model.week:null;st.id="";reset();render()};
 const weekNodes=weeks.map(w=>btn("Week "+w,w===st.week,()=>{st.week=w;st.id="";reset();render()},"week"));$("weeks").replaceChildren(seasonMenu,...weekNodes);
 $("slate").textContent="Week "+st.week+" Games";
 $("games").replaceChildren(...gs.map(g=>{const b=btn(g.away+" @ "+g.home+" · "+(g.status==="final"?g.away_score+"–"+g.home_score:time(g.kickoff)),g.id===st.id,()=>{st.id=g.id;reset();render()},"game");b.title=status(g);return b}));
 $("tabs").replaceChildren(...controls.map(([id,name])=>{const b=btn(name,id===st.tab,()=>onTab(id),"tab");b.setAttribute("role","tab");b.setAttribute("aria-selected",String(id===st.tab));return b}));
 $("mobile-nav").replaceChildren(...[["live","Board"],["props","Props"],["sim","Sim"],["model","Model"],["stats","Teams"],["research","Research"]].map(([id,name])=>btn(name,id===st.tab,()=>onTab(id),"nfl-navitem")));
 addMatch(current);renderPane();
}
let clearPropPicker=null;
function renderPane(){
 window.PulseNFLTracker?.unmount();
 if(clearPropPicker){clearPropPicker();clearPropPicker=null}
 const host=$("pane");host.replaceChildren();const g=current;
 if(st.tab==="research"){research(host);return}
 if(st.tab==="stats"){
  if(window.PulseNFLProfiles){
   if(!directoryLoad){
    directoryLoad=Promise.allSettled([read("./data/nfl-rosters.json"),read("./data/nfl-profile-stats.json")]).then(([rosters,stats])=>{
     directory={...(rosters.value||{}),rows:stats.value?.rows||[]};
     if(st.tab==="stats")renderPane();
    });
   }
   if(!directory&&st.profilePlayer){empty(host,"Loading player profile…");return}
   window.PulseNFLProfiles.render(host,{history:hist,season:st.season,team:st.profileTeam,player:st.profilePlayer,href,directory});
   return
  }
  if(g)statsPane(g,host);return
 }
 if(!g){empty(host,"Select a game.");return}
 const f=packetRows(model,g.id);
 if(st.tab==="model"){modelPane(g,host,f);return}
 if(st.tab==="sim"){simPane(g,host,packetRows(sim,g.id));return}
 if(st.tab==="props"){propsPane(g,host,packetRows(props,g.id));return}
 if(st.tab==="lines"||st.tab==="history"){linePane(g,host,st.tab==="history");return}
 if(window.PulseNFLTracker){const live=el("div");host.append(live);window.PulseNFLTracker.mount(live,g)}
 host.append(el("h2","Matchup overview"));
 if(g.status==="final")cards(host,[[g.away+" final",n(g.away_score,0)],[g.home+" final",n(g.home_score,0)],["Total",n(g.away_score+g.home_score,0)]]);
 else if(f)cards(host,[[g.away+" projected",n(f.projected_away)],[g.home+" projected",n(f.projected_home)],["Projected total",n(f.projected_total)]]);
 else empty(host,"No pregame forecast published for this matchup.");
 const tool=el("div",undefined,"nfl-actions");for(const [id,label] of [["lines","See captured lines"],["props","Player Prop Challenger"],["sim","Play-by-play simulator"]])tool.append(btn(label,false,()=>onTab(id)));host.append(tool);
 const all=(hist.market_quotes||[]).filter(q=>q.event_id===g.id&&q.book==="draftkings").length;
 host.append(el("p",all?all+" DraftKings game-side quotes captured for this matchup.":"No DraftKings game lines captured for this matchup.","nfl-faint"));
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
function linePane(g,host,archive){
 host.append(el("h2",archive?"Captured line history":"Game Lines"));
 const all=(hist.market_quotes||[]).filter(x=>x.event_id===g.id);
 if(!all.length){empty(host,"No captured sportsbook quotes for this game.");return}
 const books=[...new Set(all.map(x=>x.book))].sort((a,b)=>a==="draftkings"?-1:b==="draftkings"?1:a.localeCompare(b));
 if(!books.includes(st.book))st.book=books[0];
 const picker=el("div",undefined,"nfl-actions");for(const b of books)picker.append(btn(pretty(b),b===st.book,()=>{st.book=b;renderPane()}));host.append(picker);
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
 else host.append(el("p","Captured pregame quotes, not official closing lines. The model does not use these prices.","nfl-faint"));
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
function simPane(g,host,f){
 host.append(el("h2","Play-by-play Simulator"));
 if(!f){empty(host,"No validated play-by-play simulation available for this matchup.");return}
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
 const pl=(f.players||[]).filter(r=>!avail?.unconditional_players_hidden?.includes(r.player_id));
 if(pl.length){host.append(el("h3","Simulated player outcomes","nfl-sub"));table(host,["Player","Team","Market","P10 / P50 / P90","Mean"],pl.slice(0,40).map(x=>[x.player,x.team,marketName(x),range(x),n(x.mean)]))}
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
 host.append(el("h2","NFL Player Prop Challenger"));
 const all=f?.rows||[];
 if(!all.length){empty(host,"No Player Prop Challenger predictions are published for this game.");propArchive(g,host);return}
 if(all.some(r=>r.basis==="unweighted_receiving_yards_history_v1"))host.append(el("p","Eligible receiving-yards ranges use up to 12 prior same-team games. Other prop markets use the original forecast. Projection only; no paper picks.","nfl-faint"));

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
function propArchive(g,host){
 const pane=el("details",undefined,"methodology-drawer");pane.append(el("summary","Posted prop history"));
 const rows=(hist.props||[]).filter(x=>(x.event_id??x.game_id)===g.id);
 const archived=sourcedPropArchive?.games?.[g.id]||[];
 if(!rows.length&&!archived.length)empty(pane,"No verified historical player-prop quotes captured for this game.");
 if(rows.length)table(pane,["Player","Market","Book","Line","Result"],rows.map(x=>[x.player||x.player_name||x.player_id,marketName(x),pretty(x.book),n(x.line),x.result||"—"]));
 if(archived.length){
  const attribution=el("a","PropLine archive · CC BY 4.0");attribution.href="https://huggingface.co/datasets/propline/graded-player-props-sample";attribution.rel="noopener noreferrer";pane.append(attribution);
  pane.append(el("p","First and last pregame captures in this archive. Includes alternate thresholds; these are not paper picks or official bookmaker closes.","nfl-faint"));
  for(const [phase,label] of [["opening","Opening · first observed"],["closing","Closing · last observed"]]){
   const list=archived.filter(x=>x.phase===phase);
   if(!list.length)continue;
   const d=el("details",undefined,"methodology-drawer");d.append(el("summary",label+" · "+list.length+" paired lines"));pane.append(d);
   const names={player_pass_yds:"Passing yards",player_rush_yds:"Rushing yards",player_reception_yds:"Receiving yards",player_receptions:"Receptions"};
   table(d,["Player","Market","Line","Over","Under","Seen"],list.map(x=>{const ids=[...new Set((hist.players||[]).filter(r=>r.event_id===g.id&&keyText(r.name)===keyText(x.player)).map(r=>r.id))];return [ids.length===1?profileLink(ids[0],x.team,x.player):x.player,names[x.market]||pretty(x.market),n(x.line),x.over>0?"+"+x.over:String(x.over),x.under>0?"+"+x.under:String(x.under),time(x.observed_at)]}));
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
 const motion=$("scenery-motion");motion.onclick=()=>{const h=$("pulse-masthead"),pause=h.dataset.sceneryPaused!=="true";h.dataset.sceneryPaused=String(pause);motion.textContent=pause?"▶":"Ⅱ";motion.setAttribute("aria-pressed",String(pause));motion.setAttribute("aria-label",pause?"Play scenery":"Pause scenery")};
 try{
  [hist,model,props,sim,venueWeather,sourcedPropArchive]=await Promise.all([read("./data/history.json"),read("./data/model.json"),read("./data/props.json").catch(()=>null),read("./data/sim.json").catch(()=>null),read("./data/venue-weather.json").catch(()=>null),read("./data/prop-archive.json").catch(()=>null)]);
  games=hist.game_history||[];if(!games.length)throw Error("schedule unavailable");
  st.season=st.season||model.season||Math.max(...games.map(x=>x.season));st.week=st.week||model.week||1;
  $("coverage").textContent=(hist.coverage?.props_status||"Prop history coverage unavailable")+" · "+(hist.coverage?.sharp_close_status||"Sharp-close coverage unavailable")+" · Updated "+time(hist.coverage?.updated_at)+".";
  render();
  window.addEventListener("hashchange",()=>{const next=route();Object.assign(st,next);reset();render();if(next.tab==="stats"&&matchMedia("(max-width:760px)").matches)$("detail").scrollIntoView({block:"start"})});
 }catch(e){$("status").textContent="NFL data couldn’t load. Refresh to try again.";console.error(e)}
});
