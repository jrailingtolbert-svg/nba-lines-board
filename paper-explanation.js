/* Shared, display-only paper pick explanation. All evidence is filtered at the lock. */
globalThis.PulsePaper=(()=>{
"use strict";
const paperTeamNames=Object.freeze({ATL:"Atlanta Hawks",BOS:"Boston Celtics",BKN:"Brooklyn Nets",CHA:"Charlotte Hornets",CHI:"Chicago Bulls",CLE:"Cleveland Cavaliers",DAL:"Dallas Mavericks",DEN:"Denver Nuggets",DET:"Detroit Pistons",GSW:"Golden State Warriors",HOU:"Houston Rockets",IND:"Indiana Pacers",LAC:"LA Clippers",LAL:"Los Angeles Lakers",MEM:"Memphis Grizzlies",MIA:"Miami Heat",MIL:"Milwaukee Bucks",MIN:"Minnesota Timberwolves",NOP:"New Orleans Pelicans",NYK:"New York Knicks",OKC:"Oklahoma City Thunder",ORL:"Orlando Magic",PHI:"Philadelphia 76ers",PHX:"Phoenix Suns",POR:"Portland Trail Blazers",SAC:"Sacramento Kings",SAS:"San Antonio Spurs",TOR:"Toronto Raptors",UTA:"Utah Jazz",WAS:"Washington Wizards"});
const paperTeam=t=>paperTeamNames[t]||t||"Unknown team";
const paperMetric={points:["pts"],rebounds:["reb"],assists:["ast"],"3-pointers made":["fg3m"],steals:["stl"],blocks:["blk"],turnovers:["to"],"points + rebounds":["pts","reb"],"points + assists":["pts","ast"],"rebounds + assists":["reb","ast"],"pts + rebs + asts":["pts","reb","ast"],"blocks + steals":["blk","stl"]};
const paperPlayerKey=s=>String(s||"").normalize("NFKD").toLowerCase().replace(/[^a-z0-9]/g,"");
function paperObservedProp(x,group,cutoff,keys,market){
 if(!group||!Array.isArray(group.games)||!Number.isFinite(x.line))return null;
 const metric=market.toLowerCase();
 const flags=metric==="to record a double double"?"dd":metric==="to record a triple double"?"td":null;
 if(flags&&x.line!==.5)return null;
 const values=group.games.flatMap(g=>{
  if(!paperDate(g.date)||g.date>=cutoff)return [];
  if(flags)return g[flags]===0||g[flags]===1?[g[flags]]:[];
  return keys&&keys.every(k=>Number.isFinite(g[k]))?[keys.reduce((n,k)=>n+g[k],0)]:[];
 });
 if(!values.length)return null;
 const w=values.filter(v=>x.side==="over"?v>x.line:v<x.line).length,p=values.filter(v=>v===x.line).length;
 return {w,p,n:values.length};
}
const paperDate=d=>typeof d==="string"&&/^\d{4}-\d\d-\d\d$/.test(d);
const stamp=s=>typeof s==="string"&&/^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:\d\d)$/.test(s)?Date.parse(s):NaN;
const ct=new Intl.DateTimeFormat("en-US",{timeZone:"America/Chicago",month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
const et=new Intl.DateTimeFormat("sv-SE",{timeZone:"America/New_York",year:"numeric",month:"2-digit",day:"2-digit"});
const dayFmt=new Intl.DateTimeFormat("en-US",{timeZone:"UTC",month:"short",day:"numeric",year:"numeric"});
const day=d=>paperDate(d)?dayFmt.format(new Date(d+"T00:00:00Z")):"Unavailable";
const time=s=>Number.isFinite(stamp(s))?ct.format(new Date(stamp(s)))+" CT":"Unavailable";
const one=n=>Number.isFinite(n)?n.toFixed(1):"—";
const signed=(n,d=1)=>!Number.isFinite(n)?"—":(n>0?"+":n<0?"−":"")+Math.abs(n).toFixed(d);
const margin=n=>signed(n)+" "+(Math.abs(n)===1?"point":"points");
const pct=n=>Number.isFinite(n)?(100*n).toFixed(2)+"%":"Unavailable";
const range=(n,min,max)=>Number.isFinite(n)&&n>=min&&n<=max;
const record=(r,cut)=>r&&Number.isInteger(r.n)&&r.n>0&&Array.isArray(r.dates)&&r.dates.length===r.n&&r.dates.every(d=>paperDate(d)&&d<cut)?r:null;
const wl=r=>r&&Number.isInteger(r.w)&&Number.isInteger(r.l)?r.w+"–"+r.l:"—";
const site=(which,r)=>r?.label==="neutral"?"neutral":which;
const bullet=(label,text)=>({label,text});
const pp=n=>signed(n*100,2)+" pp";
function eventParts(event){return typeof event==="string"?/^(\d{4}-\d\d-\d\d):([A-Z]{3})@([A-Z]{3})$/.exec(event):null;}
function lockedMath(x){
 const price=Number.isFinite(x.price)&&Math.abs(x.price)>=100?x.price:Number.isFinite(x.american)&&Math.abs(x.american)>=100?x.american:null;
 const p=range(x.p,0,1)?x.p:null;
 const implied=price===null?null:price<0?-price/(100-price):100/(100+price);
 return {price,p,implied,gap:p!==null&&implied!==null?p-implied:null};
}
function mechanics(x){
 const p=x.market.startsWith("PROP:"),who=x.player||"The player",l=x.line;
 const points=n=>n+" "+(n===1?"point":"points");
 if(x.market==="h2h")return paperTeam(x.side)+" must win outright.";
 if(!Number.isFinite(l))return "No exact grading threshold was stored.";
 if(x.market==="spreads"){
  if(l===0)return "An outright win is required to cover.";
  return l>0?"An outright win or a loss by at most "+points(Math.ceil(l)-1)+" covers.":"A win by at least "+points(Math.floor(-l)+1)+" covers.";
 }
 return (p?who+"’s "+x.market.slice(5).toLowerCase():"Combined points")+" must finish "+(x.side==="over"?"above ":"below ")+l+".";
}
function modelRef(x,g,archive){
 const locked=stamp(x.asof),tip=stamp(g?.start);
 return [...(g?.model_report?.games||[]),...(archive?.model_refs||[])]
  .filter(v=>v?.model==="Challenger v0.1"&&stamp(v.asof)<=locked&&(!Number.isFinite(tip)||stamp(v.asof)<tip)&&
   range(v.away,0,250)&&range(v.home,0,250)&&Array.isArray(v.lines)&&
   v.lines.some(z=>z.market===x.market&&z.side===x.side&&z.line===x.line&&range(z.p,0,1)))
  .sort((a,b)=>stamp(b.asof)-stamp(a.asof))[0]||null;
}
function bulletins(rows,locked,tip){
 const history=(Array.isArray(rows)?rows:[]).filter(v=>Number.isFinite(stamp(v?.published_at))&&
  /^https:\/\/ak-static\.cms\.nba\.com\/referee\/injury\/Injury-Report_[^/?#]+\.pdf$/.test(v.source||""))
  .sort((a,b)=>stamp(a.published_at)-stamp(b.published_at));
 const report=history.filter(v=>stamp(v.published_at)<=locked&&(!Number.isFinite(tip)||stamp(v.published_at)<tip)).at(-1)||null;
 // A later timestamp explains a missing pre-lock bulletin, never supplies a status.
 const later=history.find(v=>stamp(v.published_at)>locked)?.published_at||null;
 return {report,later};
}
function read(payload,x,g){
 const event=x.event||g?.id,m=eventParts(event),locked=stamp(x.asof),tip=stamp(g?.start);
 if(!m||!Number.isFinite(locked)||Number.isFinite(tip)&&locked>=tip||payload?.date!==m[1])return null;
 const [,date,away,home]=m,archive=payload.games?.[event];
 if(archive?.event!==event||archive.date!==date||archive.home!==home||archive.away!==away)return null;
 const lockDay=et.format(new Date(locked)),cut=lockDay<date?lockDay:date;
 const s=(archive.snapshots||[]).filter(v=>paperDate(v?.before_date)&&v.before_date<=cut).sort((a,b)=>b.before_date.localeCompare(a.before_date))[0];
 if(!s)return null;
 const clubs=[away,home], r={},styles={};
 for(const [i,t] of clubs.entries()){
  const which=archive.neutral_site===true?"neutral":i===0?"away":"home";
  r[t]={recent:record(s.teams?.[t]?.last5,s.before_date),venue:record(s.teams?.[t]?.venue,s.before_date),which};
  const z=s.style?.[t];if(paperDate(z?.through)&&z.through<s.before_date){styles[t]=z;}
 }
 const h=(s.h2h?.games||[]).filter(v=>paperDate(v?.date)&&v.date<s.before_date&&
  (v.home===home&&v.away===away||v.home===away&&v.away===home)&&Number.isFinite(v.hp)&&Number.isFinite(v.ap))
  .sort((a,b)=>b.date.localeCompare(a.date));
 const {report,later}=bulletins(archive.injuries,locked,tip);
 const injuries=clubs.flatMap(t=>(report?.teams?.[t]?.players||[]).filter(p=>typeof p.name==="string"&&typeof p.status==="string").map(p=>{
  const recent=record(s.players?.[t]?.[paperPlayerKey(p.name)]?.recent,s.before_date);
  return {...p,team:t,recent,isProp:!!x.player&&paperPlayerKey(p.name)===paperPlayerKey(x.player)};
 })).sort((a,b)=>Number(b.isProp)-Number(a.isProp)||((b.recent?.min||0)-(a.recent?.min||0)));
 const risk=injuries.find(p=>p.isProp&&["Out","Doubtful","Questionable","Probable"].includes(p.status))||
  injuries.find(p=>["Out","Doubtful","Questionable"].includes(p.status)&&p.recent?.n>=3&&p.recent.min>=22)||null;
 return {away,home,date,s,archive,r,styles,h,report,later,injuries,risk};
}
function analyze(x,e){
 const pro=[],con=[],facts=[];
 if(!e)return {pro,con:[bullet("Coverage","No verified pregame basketball snapshot was available by this lock.")],facts};
 const {away,home,r,s,h,styles,risk,archive}=e,t=[away,home].includes(x.side)?x.side:null,opp=t===away?home:away;
 const own=c=>styles[c]?.own, allowed=c=>styles[c]?.allowed;
 const scoring=(label,text,ok)=>(ok?pro:con).push(bullet(label,text));
 if(t&&["spreads","h2h"].includes(x.market)){
  const requested=x.market==="spreads"&&Number.isFinite(x.line)?-x.line:0;
  const recent=r[t].recent,a=r[t].venue,b=r[opp].venue;
  if(recent&&Number.isFinite(recent.margin)){
   const win=recent.w>recent.l&&recent.margin>requested;
   scoring("Recent form",paperTeam(t)+" went "+wl(recent)+" over "+recent.n+" games with an average margin of "+margin(recent.margin)+".",win);
  }
  if(b&&Number.isFinite(b.margin))scoring("Opponent venue split",paperTeam(opp)+" went "+wl(b)+" in "+b.n+" "+r[opp].which+" games, scoring "+one(b.ppg)+" PPG with an average margin of "+margin(b.margin)+".",-b.margin>requested);
  if(a&&Number.isFinite(a.margin))scoring("Pick-side venue split",paperTeam(t)+" went "+wl(a)+" in "+a.n+" "+r[t].which+" games, with an average margin of "+margin(a.margin)+".",a.margin>requested);
  const nowVenue=h.filter(v=>archive.neutral_site===true?v.neutral===true:v.neutral===false&&v.home===home&&v.away===away);
  if(nowVenue.length){
   for(const win of [true,false]){
    const ms=nowVenue.map(v=>({v,m:v.home===t?v.hp-v.ap:v.ap-v.hp})).filter(o=>win?o.m>requested:o.m<requested);
    if(ms.length)scoring("Same-venue history",paperTeam(t)+" posted "+ms.map(({m,v})=>margin(m)+" ("+day(v.date)+")").join(" and ")+" in "+(archive.neutral_site===true?"neutral-site meetings":"meetings at "+paperTeam(home))+
      ". "+(ms.length===1?"One meeting is a small sample.":"Separate from games at the other venue."),win);
   }
  }else facts.push(bullet("Venue history","No verified prior meeting at this venue in the available sample."));
  const o=own(t), q=own(opp), d=allowed(opp);
  if(Number.isFinite(o?.ft_rate)&&Number.isFinite(q?.ft_rate)&&o.ft_rate!==q.ft_rate)
   scoring("Free-throw rate",t+" averaged "+one(o.ft_rate)+" FTA per 100 FGA vs. "+one(q.ft_rate)+" for "+opp+". Free throws add scoring chances without a made field goal.",o.ft_rate>q.ft_rate);
  if([o?.three_rate,d?.three_rate,o?.efg,d?.efg,own(opp)?.efg].every(Number.isFinite))
   scoring("Shot profile",t+" took "+one(o.three_rate)+"% of attempts from three ("+one(o.efg)+"% eFG). "+opp+" opponents took "+one(d.three_rate)+"% from three ("+one(d.efg)+"% eFG). These are separate samples, not shot-quality or matchup forecasts.",o.efg>=own(opp)?.efg);
  if(Number.isFinite(o?.tov)&&Number.isFinite(q?.tov)&&o.tov!==q.tov)
   scoring("Ball security",t+" recorded "+one(o.tov)+" player turnovers per game vs. "+one(q.tov)+" for "+opp+". Fewer turnovers preserve possessions; these are not turnover rates.",o.tov<q.tov);
 }else if(x.market==="totals"&&Number.isFinite(x.line)){
  for(const c of [away,home]){
   const a=r[c].venue||r[c].recent;
   if(!a||![a.ppg,a.opp_ppg].every(Number.isFinite))continue;
   const total=a.ppg+a.opp_ppg;
   if(total!==x.line)scoring(paperTeam(c)+" scoring environment",a.n+" "+(r[c].venue?r[c].which:"recent")+" games averaged "+one(total)+" combined points, "+(total>x.line?"above ":"below ")+x.line+".",x.side==="over"?total>x.line:total<x.line);
  }
  if([away,home].every(c=>Number.isFinite(own(c)?.ft_rate)))facts.push(bullet("Free throws",away+" "+one(own(away).ft_rate)+" and "+home+" "+one(own(home).ft_rate)+" FTA per 100 FGA. These observed rates are distinct from how many possessions a game has."));
 }else if(x.market.startsWith("PROP:")){
  const player=paperPlayerKey(x.player),clubs=[away,home].filter(c=>s.players?.[c]?.[player]),market=x.market.slice(5),m=market.toLowerCase(),keys=paperMetric[m];
  if(clubs.length!==1)con.push(bullet("Player coverage","No unambiguous pre-lock player log for this matchup. No minutes, role, or positional advantage is assumed."));
  else{
   const c=clubs[0],other=c===away?home:away,l=s.players[c][player];
   for(const [k,label] of [["recent","Recent games"],["versus","Games vs. "+other]]){
    const a=record(l[k],s.before_date),o=paperObservedProp(x,a,s.before_date,keys,market);
    if(!o){if(k==="versus")facts.push(bullet(label,"No verified sample for this exact stat."));continue;}
    const misses=o.n-o.w-o.p;
    const stats=keys?.every(k=>a.stat_n?.[k]===a.n&&Number.isFinite(a[k]))?keys.reduce((n,k)=>n+a[k],0):null;
    const workload=Number.isFinite(a.min)?" · "+one(a.min)+" MIN/game":"";
    const avg=stats!==null?" · "+one(stats)+" "+market.toLowerCase()+"/game":"";
    const desc=o.w+" hit, "+misses+" missed"+(o.p?", "+o.p+" pushed":"")+" at "+x.line+" across "+o.n+" recorded games"+workload+avg+". Observed results, not a forecast.";
    if(o.w===misses)facts.push(bullet(label,desc));else scoring(label,desc,o.w>misses);
   }
   const candidate=/rebounds/.test(m)?["fg_misses","opponent field goals missed/game"]:/3-point/.test(m)?["three_rate","opponent three-point attempt share (%)"]:/turnovers/.test(m)?["tov","opponent player turnovers/game"]:null;
   if(candidate&&Number.isFinite(own(other)?.[candidate[0]]))
    facts.push(bullet("Opponent sample",other+" recorded "+one(own(other)[candidate[0]])+" "+candidate[1]+". The sample does not assign opportunities to this player."));
  }
 }
 if(risk)con.push(bullet("Availability",risk.name+" was "+risk.status.toLowerCase()+" at lock. "+(risk.recent?.min?"The "+one(risk.recent.min)+" recent MIN/game describe the player’s past role, not a replacement rotation.":"No verified workload adjustment was saved.")));
 return {pro,con,facts};
}
function node(tag,text,cls){const d=document.createElement(tag);if(text!==undefined)d.textContent=text;if(cls)d.className=cls;return d;}
function cell(tag,text,scope){const x=node(tag,text);if(scope)x.scope=scope;return x;}
function anchor(label,url){const a=node("a",label);a.href=url;a.target="_blank";a.rel="noopener noreferrer";return a;}
const odds=n=>n===null?"Unavailable":(n>0?"+":"")+n;
const edgeTone=n=>n===null||Number((n*100).toFixed(2))===0?"neutral":n>0?"positive":"negative";
const metric=(label,val,kind,tone)=>{const d=node("div",undefined,"paper-key paper-key-"+kind);if(tone)d.dataset.tone=tone;d.append(node("b",val),node("span",label));return d;};
function pickTitle(x){
 if(x.market==="h2h")return x.side+" moneyline";
 if(x.market==="spreads")return x.side+" "+signed(x.line,Number.isInteger(x.line)?0:1);
 return (x.player?x.player+" · ":"Game total · ")+(x.side==="over"?"Over ":"Under ")+(x.line??"—")+(x.player?" "+x.market.slice(5).toLowerCase():"");
}
function summary(x,g,e,isAI){
 const m=lockedMath(x),d=node("section",undefined,"paper-verdict"),ref=modelRef(x,g,e?.archive);
 d.append(node("h4",pickTitle(x)));
 const k=node("div",undefined,"paper-keys");
 const label=x.market==="h2h"?"Locked win chance":x.market==="spreads"?"Locked cover chance":"Locked side chance";
 k.append(metric(label,pct(m.p),"prob"),metric("Break-even",pct(m.implied),"break-even"),metric("Locked DK price",odds(m.price),"price"),metric("Net edge vs. break-even",m.gap===null?"Unavailable":edgeTone(m.gap)==="neutral"?"0.00 pp":pp(m.gap),"edge",edgeTone(m.gap)));
 d.append(k);
 if(ref){
  const [,,away,home]=eventParts(x.event||g?.id)||[];
  const line=ref.lines.find(v=>v.market===x.market&&v.side===x.side&&v.line===x.line);
  d.append(node("p","Original Challenger: "+away+" "+one(ref.away)+" · "+home+" "+one(ref.home)+" · "+pct(line.p)+" at this line"+(isAI?" (separate reference, not the AI blend).":" (raw forecast, not the paper-rule probability)."),"paper-sub"));
 }else if(x.model==="Challenger Props v0.1"&&x.sample){
  d.append(node("p",x.sample.games+" pre-lock appearances · "+one(x.sample.minutes)+" MIN/game (weighted) · observed range "+x.sample.observed_low+"–"+x.sample.observed_high+".","paper-sub"));
 }else d.append(node("p","No exact-line, pre-lock Challenger score reference was verified.","paper-sub"));
 if(e?.risk){
  const p=e.risk,why=p.reason?.replace(/^Injury\/Illness\s*[-–]\s*/i,""),stats=[Number.isFinite(p.recent?.min)?one(p.recent.min)+" MIN/game":null,Number.isFinite(p.recent?.pts)?one(p.recent.pts)+" PPG":null].filter(Boolean);
  const chip=node("div",undefined,"paper-risk");
  chip.append(node("strong",p.team+" · "+p.name+" ("+p.status+")"));
  chip.append(node("span",["Bulletin at lock: "+time(e.report.published_at),why,stats.length?stats.join(" · ")+" recently":null].filter(Boolean).join(" · "),"paper-risk-meta"));
  d.append(chip);
 }else if(e){
  const coverage=[e.away,e.home].filter(t=>!["submitted","confirmed_clear"].includes(e.report?.teams?.[t]?.status));
  if(e.report&&coverage.length===0)d.append(node("p","Injury bulletin at lock: "+time(e.report.published_at)+".","paper-sub"));
  else if(e.report)d.append(node("div","Bulletin at lock: "+time(e.report.published_at)+" · "+coverage.join(" / ")+" availability unverified.","paper-risk"));
  else d.append(node("div",e.later?"Only a post-lock injury bulletin was archived ("+time(e.later)+"). Status excluded.":"No verified injury bulletin at lock.","paper-risk"));
 }
 if(Number.isInteger(x.line))d.append(node("p","Probability and break-even are compared on non-push outcomes.","paper-sub"));
 return d;
}
function list(parent,items,fallback){
 if(!items.length){parent.append(node("p",fallback,"paper-sub"));return;}
 const ul=node("ul");for(const b of items){const li=node("li");li.append(node("strong",b.label+": "),b.text);ul.append(li);}parent.append(ul);
}
function cases(x,analysis){
 const d=node("section",undefined,"paper-case"),left=node("div"),right=node("div");
 left.append(node("h4","Case for "+(x.market==="h2h"||x.market==="spreads"?x.side:"this side")));
 right.append(node("h4","Counterpoints & risks"));
 list(left,analysis.pro,"The available sample does not establish a distinct advantage.");
 list(right,analysis.con,"No clear counter-signal in the available rows. Matchup, lineup, and sampling risk remain.");
 const rule=node("p",mechanics(x),"paper-rule");
 if(Number.isInteger(x.line))rule.append(" An exact tie at the line is not a win.");
 d.append(left,right,rule);return d;
}
function snapshot(e,analysis){
 const section=node("section",undefined,"paper-snapshot");section.append(node("h4","Form & Four Factors"));
 if(!e){section.append(node("p","No point-in-time snapshot available.","paper-sub"));return section;}
 const {away,home,r,styles,s}=e,clubs=[away,home];
 const table=node("table"),thead=node("thead"),head=node("tr");head.append(cell("th","Metric","col"),...clubs.map(t=>cell("th",t,"col")));thead.append(head);table.append(thead);
 const tbody=node("tbody");
 function row(label,short,f){
  const tr=node("tr"),th=cell("th",undefined,"row");th.setAttribute("aria-label",label);th.title=label;
  th.append(node("span",label,"paper-label-full"),node("span",short,"paper-label-compact"));
  tr.append(th,...clubs.map(t=>cell("td",f(t))));tbody.append(tr);
 }
 const paired=(t,key,suffix="")=>{
  const v=styles[t];return [v?.own?.[key],v?.allowed?.[key]].map(n=>Number.isFinite(n)?one(n)+suffix:"—").join(" / ");
 };
 const renderForm=a=>a?wl(a)+" · "+signed(a.margin):"—";
 row("Recent W–L · margin","Recent W–L · Margin",t=>renderForm(r[t].recent));
 row("Away / home W–L · margin","Venue W–L · Margin",t=>renderForm(r[t].venue));
 row("Venue points scored / allowed","Venue PPG",t=>r[t].venue?one(r[t].venue.ppg)+" / "+one(r[t].venue.opp_ppg):"—");
 row("eFG% · own / opponent","eFG%",t=>paired(t,"efg","%"));
 row("Player turnovers/game · own / opp.","TOV / Game",t=>paired(t,"tov"));
 row("Off. rebound % · own / opp.","OREB%",t=>paired(t,"oreb_rate","%"));
 row("FTA per 100 FGA · own / opp.","FTA / 100 FGA",t=>paired(t,"ft_rate"));
 row("3PA share · own / opponent","3PA Share",t=>paired(t,"three_rate","%"));
 row("Estimated pace · poss/48 min","Hist. Pace",t=>{
  const z=styles[t]?.own;return Number.isFinite(z?.pace)?one(z.pace)+" ("+z.pace_games+" g)":"—";
 });
 row("Full rest days before tip","Rest Days",t=>{
  const z=s.rest?.[t];return Number.isInteger(z?.days_off)?(z.days_off===0?"0 · back-to-back":z.days_off+" · last "+day(z.last_date)):
    paperDate(z?.last_date)?"Unverified · last "+day(z.last_date):"Unverified";
 });
 row("Reconciled box games","Box Games",t=>styles[t]?.own?.games??"—");
 table.append(tbody);section.append(table,node("p","Own / opponent = recorded team output / output allowed. Pace estimates use prior box scores, not a projected game tempo. A dash means the metric was not verified.","paper-sub"));
 if(analysis.facts.length)list(section,analysis.facts,"");
 return section;
}
function audit(x,e,g,isAI){
 const d=node("details",undefined,"paper-audit");
 d.append(node("summary","Audit Trail & Sources"));
 const box=node("div",undefined,"paper-audit-body");
 const add=(label,text)=>{const p=node("p");p.append(node("strong",label+": "),text);box.append(p);};
 const ref=modelRef(x,g,e?.archive);
 add("Locked",time(x.asof));
 if(ref)add("Raw Challenger forecast captured",time(ref.asof)+"; exact market, side, and line. This reference does not establish which forecast the AI blend actually used.");
 add("Evidence cutoff",e?"Completed game dates strictly before "+day(e.s.before_date)+" Eastern. Availability uses the latest official report published by lock.":"No verified, time-matched basketball sample.");
 const w={model:"model ×4",simulation:"simulation ×3",history:"history ×2",quote:"DraftKings quote ×1"};
 const model=isAI?(x.inputs||[]).map(k=>w[k]).filter(Boolean).join(", "):
  x.model==="Challenger Props v0.1"?"Independent recency-weighted exact-threshold player history with symmetric smoothing. Quotes are used to rank estimated paper return, not to set probabilities. No minimum edge; one selection per player and market. Not the original team Challenger, AI Paper, or the frozen alternate model.":
  x.model?.endsWith("/ paper spread rules v1")?"Original spread rules v1 blends one quarter of the raw model’s gap from the no-vig market and uses a 0.5 pp entry threshold.":"Open Paper v2 evaluates projected win / loss / push outcomes and the locked price.";
 add("Model logic",isAI?(model?"Logged input labels: "+model+". Individual component values were not saved here.":"The input breakdown wasn’t saved.")+" The AI ranked sides by estimated paper return at the lock.":model);
 const gaps=Array.isArray(x.coverage_gaps)?x.coverage_gaps.filter(k=>["model","simulation","game_history","prop_history","injury_report","availability_uncertain"].includes(k)):[];
 if(gaps.length)add("Input gaps",gaps.map(k=>k.replaceAll("_"," ")).join(", ")+".");
 add("Market math","Break-even uses the locked American price, with vig. The gap compares the locked estimate to that price; it is not a no-vig market estimate, proven edge, or actual return. No opposite quote was inferred.");
 if(e?.h.length){
  const title=node("p",undefined);title.append(node("strong",e.h.length+" verified prior "+(e.h.length===1?"meeting":"meetings")+" in this sample"));box.append(title);
  const ul=node("ul");for(const v of e.h)ul.append(node("li",day(v.date)+": "+v.away+" "+v.ap+(v.neutral===false?" at ":" vs. ")+v.home+" "+v.hp+(v.neutral===true?" (neutral)":v.neutral!==false?" (venue unverified)":"")));box.append(ul);
 }else add("Head-to-head","No verified earlier meetings were available in this sample.");
 if(e?.report){
  for(const t of [e.away,e.home]){
   const team=e.report.teams?.[t],notes=e.injuries.filter(p=>p.team===t);
   add(t+" injury report",notes.length?notes.map(p=>p.name+" ("+p.status+(p.reason?": "+p.reason.replace(/^Injury\/Illness\s*[-–]\s*/i,""):"")+")").join("; "):
    team?.status==="confirmed_clear"?"No injuries listed.":team?.status==="not_submitted"?"Not submitted at lock.":"Availability not established.");
  }
  const src=node("p");src.append(anchor("Official report · "+time(e.report.published_at),e.report.source));box.append(src);
 }else add("Injury report",e?.later?"First archived bulletin was post-lock ("+time(e.later)+"); no status from it was used.":"No official report verified by this lock.");
 add("Estimated-only / unverified","Historical pace ≈ mean of both teams’ FGA + 0.44 × FTA − offensive rebounds + summed player turnovers, scaled to 48 minutes. No individual defensive assignments, replacement minutes, or projected game script were verified.");
 const src=node("p");src.append(anchor("ESPN results","https://www.espn.com/nba/schedule")," · ",anchor("NBA box-score archive","https://github.com/llimllib/nba_data")," · ",anchor("NBA statistical glossary","https://www.nba.com/stats/help/glossary"));
 box.append(src);d.append(box);return d;
}
const batches=new Map();
function fetchDay(day){
 if(!batches.has(day))batches.set(day,fetch("./paper-context/"+encodeURIComponent(day)+".json",{cache:"no-cache"}).then(r=>r.ok?r.json():null).catch(()=>null));
 return batches.get(day);
}
function explanation(x,isAI=false,g){
 const wrap=node("details",undefined,"paper-why"),box=node("div",undefined,"paper-context paper-evidence");
 wrap.dataset.paperKey=JSON.stringify([x.event||g?.id,x.market,x.player,x.side,x.line,x.price??x.american,x.asof,x.p,x.model]);
 wrap.append(node("summary","Why this paper pick"),box);
 const fill=()=>{
  if(!wrap.open||box.dataset.started)return;
  box.dataset.started="true";
  box.replaceChildren(summary(x,g,null,isAI),node("p","Checking the pre-lock evidence…","paper-sub"));
  const date=eventParts(x.event||g?.id)?.[1];
  (date?fetchDay(date):Promise.resolve(null)).then(payload=>{
   const e=read(payload,x,g),a=analyze(x,e);
   box.replaceChildren(summary(x,g,e,isAI),cases(x,a),snapshot(e,a),audit(x,e,g,isAI));
  });
 };
 wrap.addEventListener("toggle",fill);return wrap;
}
return Object.freeze({explanation,lockedMath,read,analyze,modelRef,mechanics,time,pickTitle,edgeTone,bulletins});
})();
if(typeof module!=="undefined")module.exports=globalThis.PulsePaper;
