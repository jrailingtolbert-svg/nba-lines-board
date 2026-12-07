/* Display-only ESPN media. No fuzzy matches, and no provider HTML. */
globalThis.PulseMedia=(()=>{
 "use strict";
 const marks="ATL BOS BKN CHA CHI CLE DAL DEN DET GS HOU IND LAC LAL MEM MIA MIL MIN NO NY OKC ORL PHI PHX POR SAC SA TOR UTAH WSH".split(" ");
 const logos=new Map(marks.map(s=>[({GS:"GSW",NO:"NOP",NY:"NYK",SA:"SAS",UTAH:"UTA",WSH:"WAS"})[s]||s,s.toLowerCase()]));
 const base="https://a.espncdn.com/combiner/i?img=/i/", idPattern=/^[1-9]\d{0,10}$/;
 let byTeam=new Map();
 const failed=new Set();
 const key=name=>String(name??"").normalize("NFC").trim().replace(/\s+/g," ").toLowerCase();
 function setPortraits(rows){
  byTeam=new Map();
  for(const [team,players] of Object.entries(rows||{})){
   if(!logos.has(team)||!Array.isArray(players))continue;
   const index=new Map();
   for(const entry of players){
    if(!Array.isArray(entry))continue;
    const [name,id]=entry;
    if(typeof name!=="string"||!key(name)||!idPattern.test(id))continue;
    const k=key(name), value=String(id);
    if(!index.has(k))index.set(k,value);
    else if(index.get(k)!==value)index.set(k,null);
   }
   byTeam.set(team,index);
  }
 }
 function node(tag,className){const e=document.createElement(tag);e.className=className;return e;}
 function apply(slot,url,fallback=""){
  slot.replaceChildren();
  if(url&&!failed.has(url)){
   const img=node("img","espn-image");
   img.alt="";img.width=64;img.height=64;img.loading="lazy";img.decoding="async";img.referrerPolicy="no-referrer";
   img.addEventListener("error",()=>{
    if(img.parentNode===slot){failed.add(url);slot.textContent=fallback;}
   },{once:true});
   img.src=url;slot.append(img);
  }else slot.textContent=fallback;
  return slot;
 }
 function logo(team,cls=""){
  const slot=node("span","espn-mark team-logo"+(cls?" "+cls:""));slot.setAttribute("aria-hidden","true");
  const mark=logos.get(team);
  return apply(slot,mark?base+"teamlogos/nba/500-dark/"+mark+".png&w=96&h=96":null,mark?team:"");
 }
 function fillPortrait(slot,name,team){
  const id=byTeam.get(team)?.get(key(name));
  const initials=String(name??"").trim().split(/\s+/).filter(Boolean).slice(0,2).map(part=>Array.from(part)[0]).join("").toUpperCase();
  return apply(slot,id?base+"headshots/nba/players/full/"+id+".png&w=96&h=96":null,initials||"·");
 }
 function player(name,team,showTeam=false){
  const outer=node("span","player-identity"),face=node("span","espn-mark headshot"),label=node("span","player-identity-label");
  face.setAttribute("aria-hidden","true");outer.dataset.portraitName=name??"";outer.dataset.portraitTeam=team??"";
  label.textContent=String(name??"")+(showTeam&&team?" · "+team:"");
  outer.append(fillPortrait(face,name,team),label);return outer;
 }
 function hydrate(container){
  for(const p of container.querySelectorAll(".player-identity")){
   const slot=p.firstElementChild;
   if(slot&&!slot.querySelector("img"))fillPortrait(slot,p.dataset.portraitName,p.dataset.portraitTeam);
  }
 }
 return Object.freeze({setPortraits,logo,player,hydrate});
})();
