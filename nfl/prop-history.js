/* Display-only historical DraftKings prop results. No forecast or picking code. */
(function(root){
  'use strict';
  const labels = {
    player_pass_yds:'Passing Yards', player_rush_yds:'Rushing Yards',
    player_reception_yds:'Receiving Yards', player_receptions:'Receptions'
  };
  const aliases={
    passingyards:'player_pass_yds', passingyds:'player_pass_yds', passyards:'player_pass_yds',
    rushingyards:'player_rush_yds', rushingyds:'player_rush_yds', rushyards:'player_rush_yds',
    receivingyards:'player_reception_yds', receivingyds:'player_reception_yds', recyards:'player_reception_yds', receptionyards:'player_reception_yds',
    receptions:'player_receptions', catches:'player_receptions'
  };
  let data=null, names=new Map(), loading=null, failed=false;
  const nkey = s => String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\b(jr|sr|ii|iii|iv)\b/g,'').replace(/[^a-z0-9]/g,'');
  const esc = s => String(s==null?'':s).replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
  const price = n=>n>0?'+'+n:String(n);
  function marketKey(m) {return labels[m]?m:aliases[nkey(m)]||null;}
  function setData(payload){
    if(!payload||payload.version!==1||!payload.players||!payload.games||!Array.isArray(payload.row_fields)){
      throw new Error('Unknown PULSE prop history format');
    }
    data=payload; names=new Map(); failed=false;
    Object.entries(data.players).forEach(([id,p])=>{
      [p.name,...(p.aliases||[])].forEach(n=>{
        const key=nkey(n);
        if(!key) return;
        if (!names.has(key)) names.set(key,id);
        else if (names.get(key)!==id) names.set(key,null);
      });
    });
    return api;
  }
  function playerKey(p){
    if(!data||!p)return null;
    if(typeof p==='object')p=p.gsis_id||p.player_id||p.id||p.name||p.player;
    return Object.prototype.hasOwnProperty.call(data.players,p)?p:names.get(nkey(p))||null;
  }
  function score(p,market,options={}){
    const id=playerKey(p),key=marketKey(market);
    if(!id||!key)return null;
    const byM=data.players[id].markets[key]||[];
    const exact=(options.line!==''&&options.line!==null&&options.line!==undefined)?Number(options.line):null;
    if(exact!==null&&!Number.isFinite(exact))return null;
    const seen=new Set(), rows=[];
    for(const tuple of byM){
      if(!Array.isArray(tuple))continue;
      const r=Object.fromEntries(data.row_fields.map((field,i)=>[field,tuple[i]]));
      if(exact===null?!r.default:Number(r.line)!==exact)continue;
      if(seen.has(r.game)||!['O','U','P'].includes(r.outcome)||!data.games[r.game])continue;
      const g=data.games[r.game];
      if(options.excludeGame===r.game)continue;
      if(options.before&&Date.parse(g.kickoff_utc)>=Date.parse(options.before))continue;
      seen.add(r.game); rows.push({...g,...r});
    }
    const wins=rows.filter(r=>r.outcome==='O').length, losses=rows.filter(r=>r.outcome==='U').length, pushes=rows.filter(r=>r.outcome==='P').length;
    return {id,name:data.players[id].name,market:key,book:data.book,line:exact,overs:wins,unders:losses,pushes,games:rows.length,overRate:wins+losses?wins/(wins+losses):null,rows};
  }
  function piece(s,title){
    if(!s||!s.games){
      return '<div class="nfl-prop-history nfl-prop-history-empty">'+esc(title||'DK Prop History')+': No verified results'+(s&&s.line!==null?' at '+esc(s.line):'')+'.</div>';
    }
    const count=s.overs+'–'+s.unders+(s.pushes?'–'+s.pushes:'');
    const op=s.overRate===null?'All pushes':Math.round(100*s.overRate)+'% Over';
    const key=s.line===null?'Recorded lines':'At '+s.line;
    const top=title||'DK Prop History';
    const rows=s.rows.map(x=>'<li class="nfl-prop-history-row"><span>W'+esc(x.week)+' · '+esc(x.away)+' @ '+esc(x.home)+'</span><span>Line '+esc(x.line)+' · Actual '+esc(x.actual)+' · <strong>'+({O:'Over',U:'Under',P:'Push'}[x.outcome])+'</strong></span><small>DK: O '+esc(price(x.over_price))+' / U '+esc(price(x.under_price))+'</small></li>').join('');
    return '<details class="nfl-prop-history"><summary><span>'+esc(top)+'</span><strong aria-label="'+s.overs+' overs, '+s.unders+' unders, '+s.pushes+' pushes">'+esc(count)+'</strong><small>'+esc(op+(s.games<3?' · Low sample':''))+'</small></summary><p>'+esc(key)+' · O–U'+(s.pushes?'–P':'')+' · '+s.games+(s.games===1?' game':' games')+'</p><ul>'+rows+'</ul><small>Last recorded pregame DraftKings pairs with matched final stats. Main/alternate tags unavailable. '+esc(data.attribution||'')+'</small></details>';
  }
  function render(player,market,options={}){
    if(!data)return failed?'<div class="nfl-prop-history nfl-prop-history-empty">DK Prop History unavailable.</div>':'';
    const id=playerKey(player);
    if (market!==undefined&&market!==null&&market!=='') {
      return piece(score(id,market,options));
    }
    const mk=id?Object.keys(data.players[id].markets):[];
    if(!mk.length)return piece(null);
    return mk.map(k=>piece(score(id,k,options),labels[k]+' · DK History')).join('');
  }
  function load(url='./data/prop-history.json'){
    if(data)return Promise.resolve(api);
    if(!loading)loading=root.fetch(url,{cache:'no-cache'}).then(res=>{
      if(!res.ok)throw new Error('Cannot fetch PULSE prop history: '+res.status);
      return res.json();
    }).then(setData).catch(()=>{
      failed=true;
      return api;
    }).finally(()=>{
      loading=null;
      if(typeof root.dispatchEvent==='function'&&typeof root.Event==='function')root.dispatchEvent(new root.Event('nfl-prop-history-ready'));
    });
    return loading;
  }
  function players(options={}){
    if(!data)return [];
    return Object.entries(data.players).filter(([id,p])=>
      (!options.team||(p.teams||[]).includes(options.team))&&
      (!options.season||Object.values(p.markets).some(ls=>ls.some(x=>String(x[0]).startsWith(String(options.season)+'_'))))
    ).map(([id,p])=>({id,name:p.name,teams:p.teams||[],markets:Object.keys(p.markets)})).sort((a,b)=>a.name.localeCompare(b.name));
  }
  function markets(player){
    const id=playerKey(player);
    return id?Object.keys(data.players[id].markets).map(id=>({id,label:labels[id]})):[];
  }
  function lines(player,market){
    const id=playerKey(player),k=marketKey(market);
    return id&&k?[...new Set((data.players[id].markets[k]||[]).map(x=>x[1]))].sort((a,b)=>a-b):[];
  }
  function coverage(){return data?.coverage||null;}
  function mountPicker(host,options={}){
    if(!host||typeof host.querySelector!=='function')return ()=>{};
    let active=true, selected=playerKey(options.player), mk=marketKey(options.market), line='';
    const key=options=>'<option value="'+esc(options.id)+'">'+esc(options.name||options.label)+'</option>';
    function update(){
      if(!active)return;
      if(!data){host.innerHTML=failed?'<p>DK Prop History unavailable.</p>':'<p>Loading DK Prop History…</p>';return;}
      const people=players(options);
      if(!people.length){host.innerHTML='<p>No verified DK prop history for this selection.</p>';return;}
      if(!people.some(p=>p.id===selected))selected=people[0].id;
      const mkts=markets(selected);
      if(!mkts.some(m=>m.id===mk))mk=mkts[0]?.id||null;
      const allLines=lines(selected,mk);
      if(!allLines.some(x=>String(x)===line))line='';
      const cov=coverage();
      host.innerHTML='<div class="nfl-prop-history-picker"><label>Player <select data-prop-player>'+people.map(key).join('')+'</select></label><label>Market <select data-prop-market>'+mkts.map(key).join('')+'</select></label><label>Threshold <select data-prop-line><option value="">Last recorded line by game</option>'+allLines.map(x=>key({id:x,label:String(x)})).join('')+'</select></label></div>'+
        '<p><small>'+esc(data.book)+' archive · '+esc(cov.games)+' games'+(cov.weeks?.length?' · Weeks '+esc(cov.weeks.join(', ')):'')+'. Two-way pairs only. Games with ambiguous latest thresholds are omitted from the combined record; choose an exact threshold to include them.</small></p>'+
        render(selected,mk,line===''?{}:{line});
      const ps=host.querySelector('[data-prop-player]'),ms=host.querySelector('[data-prop-market]'),ls=host.querySelector('[data-prop-line]');
      ps.value=selected;ms.value=mk;ls.value=line;
      ps.onchange=()=>{selected=ps.value;line='';update();host.querySelector('[data-prop-player]')?.focus?.();};
      ms.onchange=()=>{mk=ms.value;line='';update();host.querySelector('[data-prop-market]')?.focus?.();};
      ls.onchange=()=>{line=ls.value;update();host.querySelector('[data-prop-line]')?.focus?.();};
    }
    if(data)update();else{update();load().then(()=>{if(!selected)selected=playerKey(options.player);update();});}
    return ()=>{active=false;};
  }
  const api={setData,load,score,render,marketKey,players,markets,lines,coverage,mountPicker};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  if(typeof document!=='undefined'){
    root.NflPropHistory=api;
    load();
  }
})(typeof window!=='undefined'?window:globalThis);
