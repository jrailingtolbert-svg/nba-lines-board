/* PULSE NFL scoreboard: read-only, verified single-event ESPN tracker. */
(function (root) {
  "use strict";
  const origin = "https://site.api.espn.com/apis/site/v2/sports/football/nfl";
  const A = {LAR:"LA", STL:"LA", SD:"LAC", OAK:"LV", JAC:"JAX", WSH:"WAS", WFT:"WAS"};
  const preWindow = 12 * 60 * 1000, poll = 30 * 1000, lag = 90 * 1000, noMovement = 6 * 60 * 1000;
  const et = new Intl.DateTimeFormat("en-US", {timeZone:"America/New_York",year:"numeric",month:"2-digit",day:"2-digit"});
  const ct = new Intl.DateTimeFormat("en-US", {timeZone:"America/Chicago",hour:"numeric",minute:"2-digit",second:"2-digit"});
  const kickoffFmt = new Intl.DateTimeFormat("en-US", {timeZone:"America/Chicago",month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
  const arr = x=>Array.isArray(x)?x:[];
  const clean = x=>typeof x==="string"?x.trim().slice(0,500):"";
  const code = x=>{const v=clean(x).toUpperCase();return A[v]||v;};
  const ms = x=>typeof x==="string"?Date.parse(x):NaN;
  const providerID = x=>typeof x==="string"&&/^\d{7,12}$/.test(x);
  const score = x=>{const ok=typeof x==="number"||typeof x==="string"&&/^\d{1,3}$/.test(x);const num=ok?Number(x):NaN;return Number.isInteger(num)&&num>=0&&num<=200?num:null;};
  const stamp = x=>Number.isFinite(x)?ct.format(new Date(x))+" CT":"time unknown";
  const validClock=x=>/^\d{1,2}:\d{2}$/.test(clean(x))?clean(x):"";
  const kickoff = g=>ms(g.kickoff||g.kickoff_utc);
  function etDate(x) {
    if(!Number.isFinite(x))return "";
    const bits=Object.fromEntries(et.formatToParts(new Date(x)).map(x=>[x.type,x.value]));
    return bits.year+bits.month+bits.day;
  }
  function competitionMatches(c,g,fallback) {
    const cs=arr(c?.competitors);
    if(cs.length!==2||new Set(cs.map(x=>x.homeAway)).size!==2)return false;
    const h=cs.find(x=>x.homeAway==="home"),a=cs.find(x=>x.homeAway==="away");
    if(!code(g.home)||!code(g.away)||code(h?.team?.abbreviation)!==code(g.home)||code(a?.team?.abbreviation)!==code(g.away))return false;
    const expected=kickoff(g), actual=ms(c.date||c.startDate||fallback);
    return Number.isFinite(expected)&&Number.isFinite(actual)&&Math.abs(expected-actual)<=20*60*1000;
  }
  function matchEvent(list,g) {
    const matches=[];
    for(const e of arr(list?.events)){
      const ss=arr(e?.competitions);
      if(!providerID(e?.id)||ss.length!==1)continue;
      if(e.season?.year!=null&&Number(e.season.year)!==Number(g.season||String(g.id).slice(0,4)))continue;
      const c=ss[0];
      if(!c||c.id!==e.id||!competitionMatches(c,g,e.date))continue;
      matches.push({id:e.id,e,c});
    }
    return matches.length===1?matches[0]:null;
  }
  function safeSummary(payload,match,g) {
    const head=payload?.header, s=arr(head?.competitions);
    if(!head||head.id!==match.id||s.length!==1||s[0]?.id!==match.id||!competitionMatches(s[0],g,match.e.date))return null;
    return payload;
  }
  function status(x,g) {
    const t=x?.type||{}, key=clean(t.name).toUpperCase(), label=clean(t.shortDetail||t.description||t.detail);
    if(/POSTPON|CANCEL|SUSPEND|DELAY/.test(key))return {state:"interrupted",label:label||"Delayed",clock:"",period:0};
    const period=Number.isInteger(x?.period)&&x.period>0&&x.period<=9?x.period:0;
    if(t.completed===true||t.state==="post")return {state:"final",label:label||"Final",clock:"",period};
    if(t.state==="in")return {state:"running",label:/HALFTIME/.test(key)?"Halftime":label||"In progress",clock:validClock(x.displayClock),period};
    if(t.state==="pre")return {state:"pregame",label:label||"Pregame",clock:"",period:0};
    if(g.status==="final")return {state:"archive",label:"Recorded final",clock:"",period:0};
    return {state:"unknown",label:Date.now()>=kickoff(g)?"Awaiting provider update":"Pregame",clock:"",period:0};
  }
  const phase=q=>q>=5?(q===5?"OT":q-4+"OT"):q?"Q"+q:"";
  function teamMap(c){
    return Object.fromEntries(arr(c.competitors).filter(x=>x?.team?.id!=null).map(x=>[String(x.team.id),code(x.team.abbreviation)]));
  }
  function summaryPlays(sum,comp) {
    const map=teamMap(comp);
    const norm=p=>{
      const text=clean(p?.text||p?.description);
      if(!text)return null;
      const team=code(p?.team?.abbreviation)||map[String(p?.team?.id??p?.start?.team?.id??"")]||"";
      const period=score(p?.period?.number)||0, clock=validClock(p?.clock?.displayValue);
      const [mm,ss]=clock.split(":").map(Number);
      return {text,id:clean(p?.id)||[text,period,clock].join("|"),when:ms(p?.wallclock),seq:Number(p?.sequenceNumber)||0,period,clock,seconds:clock?mm*60+ss:NaN,team,away:score(p?.awayScore),home:score(p?.homeScore)};
    };
    const sort=(a,b)=>{
      if(a.seq&&b.seq&&a.seq!==b.seq)return b.seq-a.seq;
      if(Number.isFinite(a.when)&&Number.isFinite(b.when)&&a.when!==b.when)return b.when-a.when;
      if(a.period!==b.period)return b.period-a.period;
      if(Number.isFinite(a.seconds)&&Number.isFinite(b.seconds))return a.seconds-b.seconds;
      return 0;
    };
    function group(list) {
      const m=new Map();
      for(const p of list){const x=norm(p);if(x&&!m.has(x.id))m.set(x.id,x);}
      return [...m.values()].sort(sort);
    }
    const drives=arr(sum?.drives?.previous), current=sum?.drives?.current;
    return {plays:group([...(current?arr(current.plays):[]),...drives.slice().reverse().flatMap(d=>arr(d?.plays))]),
            scoring:group(arr(sum?.scoringPlays))};
  }
  function situation(c,sum,st) {
    if(st.state!=="running"||st.label==="Halftime")return null;
    const s=c?.situation||sum?.header?.competitions?.[0]?.situation||sum?.situation;
    if(!s)return null;
    const teams=teamMap(c); const possession=teams[String(s.possession??"")]||"";
    const dd=clean(s.downDistanceText||s.shortDownDistanceText||s.possessionText);
    return possession||dd?{possession,dd}:null;
  }
  const STAT_ROWS=[["totalYards","Total yards"],["yardsPerPlay","Yards / play"],["netPassingYards","Net pass yards"],["rushingYards","Rush yards"],["firstDowns","First downs"],["thirdDownEff","3rd downs"],["fourthDownEff","4th downs"],["turnovers","Turnovers"],["possessionTime","Possession time"]];
  function teamStats(sum,g){
    const src=arr(sum?.boxscore?.teams);
    const stats=side=>{
      const matching=src.filter(t=>code(t?.team?.abbreviation)===code(g[side]));
      return matching.length===1?Object.fromEntries(arr(matching[0].statistics).map(x=>[x?.name,clean(x?.displayValue)])):{};
    };
    const a=stats("away"),h=stats("home");
    return STAT_ROWS.map(([k,name])=>[name,a[k]||"—",h[k]||"—"]).filter(([,a,h])=>a!=="—"||h!=="—");
  }
  function stateOf(match,sum,g) {
    const comp=match.c, st=status(comp.status||match.e.status,g);const p=summaryPlays(sum,comp);
    const current=arr(comp.competitors);
    const h=current.find(x=>x.homeAway==="home"),a=current.find(x=>x.homeAway==="away");
    const base={home:st.state!=="pregame"?score(h?.score):null,away:st.state!=="pregame"?score(a?.score):null};
    return {...st,...base,...p,situation:situation(comp,sum,st),provider:match.id,stats:teamStats(sum,g)};
  }
  function node(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=String(text);if(cls)n.className=cls;return n;}
  function label(x){return x==null?"—":String(x);}
  function gameLink(id){
    if(!providerID(id))return null;
    const a=node("a","ESPN gamecast ↗","pulse-nfl-live-link");
    a.href="https://www.espn.com/nfl/game/_/gameId/"+id;a.target="_blank";a.rel="noopener noreferrer";return a;
  }
  let currentMount=null;
  function unmount(){if(currentMount)currentMount.stop();}
  function mount(host,g,options){
    unmount();
    if(!host||!g||typeof document==="undefined")return ()=>{};
    const cfg=options||{},now=typeof cfg.now==="function"?cfg.now:()=>Date.now();
    const network=typeof cfg.fetch==="function"?cfg.fetch:(...x)=>root.fetch(...x);
    const panel=node("section",null,"pulse pulse-nfl-live");panel.setAttribute("aria-label","NFL game tracker");
    const badge=node("span","Pregame","pill pulse-nfl-live-status");
    badge.setAttribute("role","status");
    const card=node("div",null,"live-scoreboard pulse-nfl-live-score"),line=node("small",null,"pulse-nfl-live-line");
    card.setAttribute("aria-label","Score, game clock and point differential");
    const center=node("div",null,"live-center"), lead=node("div",null,"lead-copy");
    center.append(badge,line,lead);
    const squads={}, margins={};
    for(const side of ["away","home"]){
      const item=node("div",null,side==="home"?"pulse-home":"pulse-away");
      const team=code(g[side])||"Unknown team";
      const name=cfg.teamLink?.(side,team,g)||node("span",team,"team-text");
      const points=node("strong","—","pulse-nfl-live-number"), diff=node("small","","team-name");
      item.append(name,points,diff);
      const rec=cfg.teamRecord?.(side,team,g);if(rec)item.append(rec);
      card.append(item);squads[side]=points;margins[side]=diff;
      if(side==="away")card.append(center);
    }
    const bar=node("div",null,"lead-line");bar.setAttribute("aria-hidden","true");
    bar.title="Score margin, not win probability";bar.append(node("i"),node("i"));card.append(bar);
    const latest=node("div",null,"latest-play");latest.hidden=true;
    const latestText=node("span");latest.append(node("b","Latest play"),latestText);
    const feed=node("strong","Checking the public scoreboard…","pulse-nfl-live-feed");
    const retry=node("button","Refresh tracker","pulse-nfl-live-refresh");retry.type="button";
    const buttons=node("div",null,"freshness pulse-nfl-live-controls");
    const addedLink=node("span");buttons.append(feed,retry,addedLink);
    const live=node("div",null,"pulse-nfl-live-details");panel.append(card,latest,buttons,live);host.append(panel);
    const animate=(n,k)=>{n.classList.remove(k);if(root.matchMedia?.("(prefers-reduced-motion: reduce)").matches)return;void n.offsetWidth;n.classList.add(k);};
    let priorPlay="",publication="";
    let dead=false,timer,controller,busy=false,matched=null,lookupAt=0,last=null,lastScoreAt=0,lastDetailsAt=0,detailsCache=null,err="",detailErr="";
    let latestSignature="",latestUpdate=0,detailsSignature="";
    let shown={scoring:6,plays:10};
    const open={scoring:false,plays:false,stats:false};
    function stop(){
      dead=true;clearTimeout(timer);controller?.abort();
      document.removeEventListener("visibilitychange",visible);retry.removeEventListener("click",manual);
      if(currentMount?.stop===stop)currentMount=null;
    }
    currentMount={stop};
    function still(){return !dead&&panel.isConnected;}
    function schedule(delay){
      clearTimeout(timer);if(still()&&!document.hidden)timer=setTimeout(tick,delay);
    }
    function visible(){
      clearTimeout(timer);
      if(document.hidden){controller?.abort();return;}
      if(still())tick();
    }
    function manual(){if(still())tick(true);}
    document.addEventListener("visibilitychange",visible);retry.addEventListener("click",manual);
    async function req(url){
      const res=await network(url,{cache:"no-store",credentials:"omit",signal:controller.signal,headers:{Accept:"application/json"}});
      if(!res.ok)throw Error("provider response");
      return res.json();
    }
    function renderDetails(data){
      const sig=JSON.stringify([data.provider,data.scoring.slice(0,shown.scoring),data.plays.slice(0,shown.plays),
        data.scoring.length,data.plays.length,data.stats,!!detailErr,shown.scoring,shown.plays]);
      if(sig===detailsSignature)return;
      detailsSignature=sig;live.replaceChildren();
      for(const [id,title,records] of [["scoring","Scoring plays",data.scoring],["plays","Recent plays",data.plays]]){
        if(!records.length)continue;
        const d=node("details",null,"pulse-plays pulse-nfl-live-drawer");d.open=open[id];d.ontoggle=()=>{open[id]=d.open;};
        d.append(node("summary",title+" ("+records.length+")"));
        const list=node("ol",null,"pulse-nfl-live-plays");
        for(const x of records.slice(0,shown[id])){
          const row=node("li");
          const meta=[phase(x.period),x.clock,x.team].filter(Boolean).join(" · ");
          row.append(node("small",meta||"Game event"),node("span",x.text));
          if(id==="scoring"&&x.away!=null&&x.home!=null)row.append(node("b",x.away+"–"+x.home));
          list.append(row);
        }
        d.append(list);
        if(records.length>shown[id]){
          const more=node("button","Show more "+title.toLowerCase(),"pulse-nfl-live-refresh");more.type="button";
          more.onclick=()=>{shown[id]+=20;open[id]=true;renderDetails(data);live.querySelectorAll("details summary")[id==="scoring"||!data.scoring.length?0:1]?.focus();};
          d.append(more);
        }
        live.append(d);
      }
      if(data.stats?.length){
        const d=node("details",null,"pulse-plays pulse-nfl-live-drawer");d.open=open.stats;d.ontoggle=()=>{open.stats=d.open;};
        d.append(node("summary","Team stats"));
        const table=node("table",null,"pulse-nfl-live-stats");
        const head=node("thead"),h=node("tr");
        for(const x of ["Metric",code(g.away),code(g.home)]){const n=node("th",x);n.scope="col";h.append(n);}
        head.append(h);table.append(head);
        const body=node("tbody");
        for(const [key,a,b] of data.stats){const row=node("tr");const th=node("th",key);th.scope="row";row.append(th,node("td",a),node("td",b));body.append(row);}
        table.append(body);d.append(table);live.append(d);
      }
      if(!data.scoring.length&&!data.plays.length&&["running","final","archive"].includes(data.state)){
        live.append(node("p",detailErr?"Play details temporarily unavailable.":"No verified plays available for this game yet.","pulse-nfl-live-feed"));
      }
    }
    function view(){
      if(!still())return;
      const ts=now(),gState=status(null,g);
      const arch={state:gState.state,label:gState.label,period:0,clock:"",home:g.status==="final"?score(g.home_score):null,away:g.status==="final"?score(g.away_score):null,
        scoring:[],plays:[],situation:null,provider:null};
      const d=last||arch;
      const stale=d.state==="running"&&(!!err||ts-lastScoreAt>lag||ts-latestUpdate>noMovement);
      // An unchanged live clock may also be a replay review/timeout. Never call it current.
      let tag=d.label;
      if(stale)tag="Live feed may be delayed";
      else if(d.state==="running"&&d.label!=="Halftime")tag="LIVE";
      else if(err&&d.state==="archive")tag="Recorded final";
      else if(err&&d.state!=="pregame")tag="Live feed unavailable";
      else if(d.state==="pregame")tag="Pregame";
      if(badge.textContent!==tag)badge.textContent=tag;
      badge.dataset.state=stale?"stale":d.state;
      badge.classList.toggle("true-live",tag==="LIVE");
      badge.classList.toggle("true-final",["final","archive"].includes(d.state));
      badge.classList.toggle("warn",stale||d.state==="interrupted");
      card.dataset.stage=["pregame","unknown"].includes(d.state)?"pregame":"other";
      const diff=d.home==null||d.away==null?null:d.home-d.away;
      bar.dataset.hasScore=String(diff!==null);
      bar.dataset.lead=diff===null?"":diff===0?"tie":diff>0?"home":"away";
      bar.style.setProperty("--away-share",Math.max(16,Math.min(84,50-2*(diff??0)))+"%");
      lead.textContent=diff===null?"":diff===0?"Tied":code(g[diff>0?"home":"away"])+(["final","archive"].includes(d.state)?" won by ":" leads by ")+Math.abs(diff);
      const play=d.plays[0];
      if(play&&play.id!==priorPlay){
        latestText.textContent=[phase(play.period),play.clock,play.team,play.text].filter(Boolean).join(" · ");
        latest.hidden=false;if(priorPlay)animate(latest,"play-arrive");priorPlay=play.id;
      }
      for(const side of ["away","home"]){
        if(squads[side].textContent!==label(d[side])){
          const had=squads[side].textContent!=="—";squads[side].textContent=label(d[side]);
          if(had)animate(squads[side],"score-pop");
        }
        const gap=diff===null?null:side==="home"?diff:-diff;
        margins[side].textContent=gap===null?"":gap>0?"+"+gap:String(gap);
      }
      const playState=d.state==="running"?[phase(d.period),d.clock,d.situation?.possession?"Possession: "+d.situation.possession:"",d.situation?.dd].filter(Boolean).join(" · "):"";
      line.textContent=(["final","archive"].includes(d.state)?"Game complete":playState?((stale?"Last known · ":"")+playState):Number.isFinite(kickoff(g))?kickoffFmt.format(new Date(kickoff(g)))+" CT":"Kickoff time unverifiable");
      buttons.dataset.state=err||stale?"error":last?"fresh":"pending";
      const a=last?.provider;
      if(a&&addedLink.dataset.provider!==a){addedLink.replaceChildren(gameLink(a));addedLink.dataset.provider=a;}
      if(err)feed.textContent=(last?"Feed unavailable · last successful scoreboard check "+stamp(lastScoreAt):g.status==="final"?"Showing PULSE's recorded result; live archive unavailable.":"Could not verify this matchup on the public score feed.")+".";
      else if(last){
        const messages=["ESPN scoreboard checked "+stamp(lastScoreAt)];
        if(detailErr)messages.push(lastDetailsAt?"play refresh unavailable; last verified details "+stamp(lastDetailsAt):"play details unavailable");
        else if(lastDetailsAt)messages.push("plays checked "+stamp(lastDetailsAt));
        feed.textContent=messages.join(" · ")+".";
      }else if(!Number.isFinite(kickoff(g)))feed.textContent="This archive row has no verified kickoff to match against ESPN.";
      else if(kickoff(g)-ts>preWindow)feed.textContent="Live scoreboard checks begin shortly before kickoff.";
      else feed.textContent="Checking the public scoreboard…";
      renderDetails(d);
      const packetKey=[lastScoreAt,lastDetailsAt,d.state,d.provider,tag,stale,!!err,!!detailErr].join("|");
      if(packetKey!==publication && typeof cfg.onUpdate==="function"){
        publication=packetKey;
        try{
          cfg.onUpdate({...d,gameId:g.id,statusLabel:tag,stale,liveFresh:!!last&&d.state==="running"&&!stale,
            verified:!!last,scoreCheckedAt:lastScoreAt,playsCheckedAt:lastDetailsAt});
        }catch(_){/* optional consumer */}
      }
    }
    async function tick(force=false){
      if(!still()||document.hidden||busy)return;
      clearTimeout(timer);
      const ts=now(), tip=kickoff(g);
      if(!Number.isFinite(tip)||!code(g.away)||!code(g.home)){view();return;}
      if(!force&&g.status!=="final"&&tip-ts>preWindow){view();schedule(Math.min(60000,Math.max(1000,tip-ts-preWindow)));return;}
      busy=true;retry.disabled=true;controller=new AbortController();
      const deadline=setTimeout(()=>controller.abort(),12000);
      try{
        const daily=await req(origin+"/scoreboard?dates="+etDate(tip)+"&limit=100");
        if(!still()||document.hidden)return;
        const next=matchEvent(daily,g);
        if(!next)throw Error("unverified matchup");
        if(matched&&matched.id!==next.id){detailsCache=null;lastDetailsAt=0;latestSignature="";latestUpdate=0;}
        matched=next;lookupAt=now();lastScoreAt=lookupAt;err="";
        const nextSt=status(next.c.status||next.e.status,g);
        if(nextSt.state==="running"||nextSt.state==="final"||nextSt.state==="interrupted"){
          try {
            const data=await req(origin+"/summary?event="+encodeURIComponent(next.id));
            if(!still()||document.hidden)return;
            const safe=safeSummary(data,next,g);
            if(!safe)throw Error("unverified summary");
            detailsCache=safe;lastDetailsAt=now();detailErr="";
          }catch(e){if(!still()||document.hidden)return;detailErr="details unavailable";}
        }else {detailsCache=null;lastDetailsAt=0;detailErr="";}
        const d=stateOf(next,detailsCache,g);
        const sig=[d.state,d.home,d.away,d.period,d.clock,d.plays[0]?.id,d.scoring[0]?.id].join("|");
        if(sig!==latestSignature){latestSignature=sig;latestUpdate=now();}
        last=d;
      }catch(e){if(!still()||document.hidden)return;err="score unavailable";}
      finally{
        clearTimeout(deadline);busy=false;retry.disabled=false;
        if(still()&&!document.hidden){
          view();
          if(last?.state!=="final"||detailErr)schedule(g.status==="final"&&err?60000:poll);
        }
      }
    }
    view();tick();return stop;
  }
  const api={mount,unmount};
  root.PulseNFLTracker=api;
  if(typeof module==="object"&&module.exports)module.exports={matchEvent,safeSummary,summaryPlays,situation,stateOf,status,etDate};
})(typeof window!=="undefined"?window:globalThis);
