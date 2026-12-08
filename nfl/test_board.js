"use strict";
const fs=require("node:fs"),assert=require("node:assert/strict"),vm=require("node:vm"),path=require("node:path");
const dir=process.argv[2];
if(!dir)throw Error("usage: node test_board.js /path/to/published/nfl");
class Node {
 constructor(tag="div"){this.tagName=tag;this.children=[];this.listeners={};this.dataset={};this.attributes={};this.style={};this.classList={add(){}};this._text=""}
 append(...x){this.children.push(...x)}
 set textContent(x){this._text=String(x);this.children=[]}
 get textContent(){return this._text+this.children.map(x=>x?.textContent??x).join("")}
 setAttribute(k,v){this.attributes[k]=String(v)}
 replaceChildren(...x){this.children=x;this._text=""}
 addEventListener(k,f){this.listeners[k]=f}
 add(x){this.append(x)}
}
const doc=new Node(),nodes=new Map(),loc={hash:"#season=2026&week=14&tab=live"};
doc.createElement=t=>new Node(t);
doc.getElementById=id=>{if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id)};
const data={};
const context={
 document:doc,location:loc,URLSearchParams,Intl,Date,console,
 history:{replaceState(a,b,c){loc.hash=c}},
 Option:class extends Node{constructor(t,v){super("option");this.textContent=t;this.value=v}},
 matchMedia:()=>({matches:false}),
 fetch:async name=>({ok:true,json:async()=>data[name]??=(JSON.parse(fs.readFileSync(path.join(dir,name),"utf8")))})
};
(async()=>{
 vm.runInNewContext(fs.readFileSync(path.join(dir,"board.js"),"utf8"),context);
 await doc.listeners.DOMContentLoaded();
 const g=doc.getElementById("games"),p=doc.getElementById("pane"),tabs=doc.getElementById("tabs");
 assert.equal(doc.getElementById("status").textContent,"");
 assert(g.children.length>=14);
 const tab=name=>tabs.children.find(b=>b.textContent===name).onclick();
 assert.match(p.textContent,/Matchup overview/);
 tab("Game Lines");assert.match(p.textContent,/Moneyline/);
 tab("Model");assert.match(p.textContent,/EPA Ridge Model/);
 tab("Player Props");assert.match(p.textContent,/P10 \/ P50 \/ P90/);assert.match(p.textContent,/Projection only/);
 tab("Simulator");assert.match(p.textContent,/Play-by-play Simulator/);assert.match(p.textContent,/Overtime/);
 tab("Teams & Players");assert.match(p.textContent,/Player game logs/);
 tab("Research");assert.match(p.textContent,/Moneyline Brier/);assert.match(p.textContent,/Sharp closing-line benchmark unavailable/);
 assert.match(loc.hash,/tab=research/);
 console.log("NFL board verified against the packaged Week 14 datasets in all core views.");
})().catch(e=>{console.error(e);process.exitCode=1});
