(function(root){
"use strict";
const N=x=>typeof x==="number"&&Number.isFinite(x)?x:typeof x==="string"&&/^-?\d+(?:\.\d+)?$/.test(x.trim())?Number(x):null;
const norm=x=>String(x||"").normalize("NFKD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]/g,"");
const team=x=>({BRK:"BKN",GS:"GSW",NO:"NOP",NY:"NYK",SA:"SAS",UTAH:"UTA",WSH:"WAS",PHO:"PHX",CHO:"CHA"}[x]||x);
const scopes={
 points:["PTS"],rebounds:["REB"],assists:["AST"],threes:["3PM"],threepointersmade:["3PM"],"3pointersmade":["3PM"],
 "3pointfieldgoals":["3PM"],"3pointersattempted":["3PA"],steals:["STL"],blocks:["BLK"],turnovers:["TO"],
 fieldgoalsmade:["FGM"],fieldgoalsattempted:["FGA"],freethrowsmade:["FTM"],freethrowsattempted:["FTA"],
 offensiverebounds:["OREB"],defensiverebounds:["DREB"],ptsrebast:["PTS","REB","AST"],ptsrebsasts:["PTS","REB","AST"],
 pointsreboundsassists:["PTS","REB","AST"],ptsreb:["PTS","REB"],rebpts:["PTS","REB"],pointsrebounds:["PTS","REB"],
 reboundspoints:["PTS","REB"],pointsassists:["PTS","AST"],ptsast:["PTS","AST"],rebast:["REB","AST"],
 reboundsassists:["REB","AST"],assistsrebounds:["REB","AST"],blockssteals:["BLK","STL"],stealsblocks:["BLK","STL"],
 doubledouble:["DD"],torecordadoubledouble:["DD"],tripledouble:["TD"],torecordatripledouble:["TD"]
};
const kind=m=>(scopes[norm(m)]||[]).slice().sort().join("+")||norm(m);
function readGame(raw,g){
 const c=raw?.header?.competitions?.[0], st=c?.status;
 const a=c?.competitors?.find(x=>x.homeAway==="away"),h=c?.competitors?.find(x=>x.homeAway==="home");
 if(!st||String(c.id||raw.header.id)!==String(g.espn_id)||team(a?.team?.abbreviation)!==g.away||team(h?.team?.abbreviation)!==g.home)throw Error("ESPN matchup mismatch");
 const ms=new Map(),who=new Map();
 for(const group of raw.boxscore?.players||[]){
  const club=team(group.team?.abbreviation);if(club!==g.away&&club!==g.home)continue;
  for(const list of group.statistics||[]){
   const ix=new Map((list.names||list.labels||[]).map((v,i)=>[v,i]));
   for(const a of list.athletes||[]){
    const person=a.athlete?.displayName;if(!person)continue;
    const k=club+"|"+norm(person),cur=ms.get(k)||{played:false,stats:{}};
    const statMap={};
    for(const stat of ["PTS","REB","AST","TO","STL","BLK","OREB","DREB"]){
     const v=N(a.stats?.[ix.get(stat)]);if(v!==null)statMap[stat]=v;
    }
    for(const [x,m,y] of [["FG","FGM","FGA"],["3PT","3PM","3PA"],["FT","FTM","FTA"]]){
     const pair=String(a.stats?.[ix.get(x)]||"").match(/^(\d+)-(\d+)$/);
     if(pair){statMap[m]=Number(pair[1]);statMap[y]=Number(pair[2]);}
    }
    const minutes=a.stats?.[ix.get("MIN")];
    const hasPlayed=a.didNotPlay===false&&(Object.keys(statMap).length>0||N(minutes)>0||/^\d+:\d+$/.test(String(minutes)));
    if(hasPlayed)cur.played=true;
    cur.dnp=!cur.played&&a.didNotPlay===true;
    Object.assign(cur.stats,statMap);
    ms.set(k,cur);who.set(String(a.athlete.id),person);
   }
  }
 }
 const plays=(raw.plays||[]).slice(-7).reverse().map(p=>({period:p.period?.displayValue,clock:p.clock?.displayValue,
   action:p.type?.text||p.shortDescription||"Play",player:who.get(String(p.participants?.[0]?.athlete?.id)),
   away:N(p.awayScore),home:N(p.homeScore)}));
 return {away:N(a.score),home:N(h.score),state:st.type?.state,final:st.type?.completed===true&&st.type?.state==="post",
   cancelled:/CANCEL|POSTPONED/.test(st.type?.name||""),detail:st.type?.detail||st.type?.description||"ESPN update",
   stats:ms,plays};
}
function snapshotRows(g,history,close,now){
 const obs=Date.parse(g.start), atTip=Number.isFinite(obs)&&now>=obs||g.state==="in"||g.state==="post"||g.state==="cancelled";
 const rows=[];
 const core=g.lines||[], official=new Set();
 // The independent closing archive may only appear after the final. Prefer it for matching core markets.
 for(const r of (close||[]).filter(x=>x.stage==="close")){
  official.add(r.market);
  for(const s of r.sides||[])rows.push({book:"draftkings",market:r.market,...s,origin:"ESPN archive close / last"});
 }
 for(const r of core){
  if(r.book==="draftkings"&&official.has(r.market))continue;
  if(Number.isFinite(obs)&&Date.parse(r.quote)>=obs)continue;
  for(const s of r.sides||[])rows.push({book:r.book,market:r.market,...s,quote:r.quote,origin:atTip?"Last observed pregame":"Latest pregame"});
 }
 const extra=(g.alternate_book_props||[]).filter(x=>!atTip||Number.isFinite(obs)&&Date.parse(x.seen)<obs);
 let props=[];
 if(atTip){
  // Only captured pre-tip changes, not a matchup table first discovered midgame.
  const feeds=new Map();
  for(const s of history||[]){
   const dt=Date.parse(s.seen);
   if(!Number.isFinite(dt)||!Number.isFinite(obs)||dt>=obs||s.quote&&Date.parse(s.quote)>=obs)continue;
   const id=s.source?.includes("thedropcoverage")?"supplement":"primary";
   const p=feeds.get(id);
   if(!p||Date.parse(s.quote||s.seen)>Date.parse(p.quote||p.seen))feeds.set(id,s);
  }
  for(const id of ["primary","supplement"]){const s=feeds.get(id);if(s)props.push(...s.rows.map(r=>({...r,book:r.book||"draftkings",quote:r.quote??s.quote,seen:s.seen})));}
 }else{props=(g.props?.rows||[]).map(r=>({...r,book:r.book||"draftkings"}));}
 const unique=new Set();
 for(const r of [...props,...extra]){
  const key=[r.book,r.team,norm(r.player),kind(r.market),r.line].join("|");if(unique.has(key))continue;unique.add(key);
  for(const [side,p] of [["over",r.prices?.O],["under",r.prices?.U]])if(N(p)!==null)
   rows.push({book:r.book,market:r.market,player:r.player,team:r.team,line:r.line,side,american:p,quote:r.quote,seen:r.seen,origin:atTip?"Last observed pregame":"Latest pregame"});
 }
 return rows;
}
function grade(g,r,x){
 if(x?.cancelled)return {result:"No game / postponed",actual:null,margin:null};
 if(!x||x.state==="pre")return {result:"Pregame",actual:null,margin:null};
 let a=null,margin=null;
 if(!r.player){
  if(x.away===null||x.home===null)return {result:"Score unavailable",actual:null,margin:null};
  if(r.market==="totals"){a=x.home+x.away;if(N(r.line)!==null)margin=(a-r.line)*(r.side==="under"?-1:1);}
  else if(r.market==="h2h"||r.market==="spreads"){
   if(r.side!==g.away&&r.side!==g.home)return {result:"Not graded",actual:null,margin:null};
   a=(x.home-x.away)*(r.side===g.home?1:-1);
   if(r.market==="h2h"||N(r.line)!==null)margin=a+(r.market==="h2h"?0:N(r.line));
  }
 }else{
  const k=scopes[norm(r.market)];
  if(!k)return {result:"Not graded (market)",actual:null,margin:null};
  const p=x.stats.get(r.team+"|"+norm(r.player));
  if(!p||!p.played)return {result:x.final?(p?.dnp?"DNP (check book rules)":"No matched player stats"):"No playing stats yet",actual:null,margin:null};
  const stats=p.stats;
  if(k[0]==="DD"||k[0]==="TD"){
   const vals=["PTS","REB","AST","BLK","STL"].map(t=>stats[t]);if(vals.every(Number.isFinite))a=Number(vals.filter(v=>v>=10).length>=(k[0]==="DD"?2:3));
  }else if(k.every(t=>Number.isFinite(stats[t])))a=k.reduce((sum,t)=>sum+stats[t],0);
  if(a!==null&&N(r.line)!==null)margin=(a-r.line)*(r.side==="under"?-1:1);
 }
 if(!Number.isFinite(margin))return {result:"Stats unavailable",actual:a,margin:null};
 return {actual:a,margin,result:x.final?(margin>1e-8?"Win":margin< -1e-8?"Loss":"Push"):(margin>1e-8?"Ahead now":margin< -1e-8?"Behind now":"At line now")};
}
function describe(r,a){
 const actual=a.actual, margin=a.margin;
 if(!Number.isFinite(margin)){
  const labels={
   "Pregame":["Not started","No live result yet"],
   "No game / postponed":["No game","Cancelled or postponed"],
   "No playing stats yet":["Waiting for stats","No playing stats yet"],
   "DNP (check book rules)":["Did not play","Check book rules"],
   "No matched player stats":["Stats unavailable","No matching box score"],
   "Not graded (market)":["Not tracked","This market isn’t graded"],
   "Not graded":["Not tracked","No grade for this side"],
   "Stats unavailable":["Stats unavailable","No verified result yet"],
   "Score unavailable":["Score unavailable","No verified score yet"]
  };
  const [label,detail]=labels[a.result]||["Not tracked",""];
  return {label,detail,tone:"neutral"};
 }
 const ml=!r.player&&r.market==="h2h",spread=!r.player&&["spreads","alternate_spreads"].includes(r.market);
 const unit=r.player?"":" pts",dist=Math.abs(margin);
 const final=["Win","Loss","Push"].includes(a.result);
 const tone=margin>0?"plus":margin<0?"minus":"even";
 let lead,context;
 if(ml){
  lead=margin>0?"Leading":margin<0?"Trailing":"Tied";
  context=margin===0?"Level score":dist+" pts "+(margin>0?"ahead":"back");
 }else if(spread){
  lead=margin>0?"Covering":margin<0?"Not covering":"On the spread";
  context=margin===0?"Exactly on the spread":dist+" pts "+(margin>0?"clear of spread":"short of cover");
 }else{
  const above=margin*(r.side==="under"?-1:1)>0;
  lead=margin===0?"On the line":r.side==="under"?(above?"Under behind":"Under holding"):(above?"Over reached":"Over short");
  context=Number.isFinite(actual)?actual+unit+(final?" final":" now")+(margin===0?" · on line":" · "+dist+" "+(above?"above":"below")):"";
 }
 return {label:final?"Final: "+a.result.toLowerCase():lead,detail:context,tone};
}
function marked(papers,r){return !r.player&&(papers||[]).some(p=>p.real_wager===false&&p.book===r.book&&p.market===r.market&&p.side===r.side&&p.line===r.line);}
const api={readGame,snapshotRows,grade,describe,marked};
if(typeof module!=="undefined")module.exports=api;else root.NBALive=api;
})(globalThis);
