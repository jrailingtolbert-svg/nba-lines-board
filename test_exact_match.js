const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const target=fs.readFileSync("index.template.html","utf8");
const start=target.indexOf("const pct=");
const end=target.indexOf("const weeks=");
const source=target.slice(start,end);
const ctx=vm.createContext({money:String});
vm.runInContext(source+";this.match={fitGame,showPaperAt,sortSimProps}",ctx);
// Use fixed examples: live board data can change without breaking deployment.
const asof="2026-12-05T17:00:00Z";
const lines=[
 {market:"spreads",side:"DET",line:5.5,p:.55},
 {market:"totals",side:"over",line:207.5,p:.51}
];
const pick={model:"Challenger v0.1 / open paper v2",real_wager:false,book:"draftkings",market:"spreads",side:"DET",line:5.5,price:-109};
const g={model_report:{
 games:["Challenger v0.1","Prop Lab","Pace + Injury"].map(model=>({model,asof,lines})),
 props:[{book:"draftkings",player:"Jayson Tatum",team:"BOS",market:"Points + Rebounds + Assists",line:40.5,over:.4247,asof}]
}};
assert.equal(ctx.match.fitGame(g,"spreads","DET",5.5).length,1);
assert.equal(ctx.match.fitGame(g,"spreads","DET",4.5).length,0);
assert.equal(ctx.match.fitGame(g,"totals","over",207.5).length,1);
assert.equal(ctx.match.fitGame(g,"totals","over",199.5).length,0);
const ticket={side:"DET",line:5.5};
for(const result of ["PENDING","L","W","PUSH"]){
 const board={model_report:{paper:[
  {...pick,result},
  {...pick,result:"W",real_wager:true},
  {...pick,result:"W",line:4.5}
 ]}};
 assert.equal(ctx.match.showPaperAt(board,"draftkings","spreads",ticket),result+" @ -109");
 assert.equal(ctx.match.showPaperAt(board,"fanduel","spreads",ticket),"—");
 const otherBook={model_report:{paper:[{...pick,book:"fanduel",result}]}};
 assert.equal(ctx.match.showPaperAt(otherBook,"draftkings","spreads",ticket),"—");
 assert.equal(ctx.match.showPaperAt(board,"draftkings","spreads",{side:"BOS",line:-5.5}),"—");
 assert.equal(ctx.match.showPaperAt(board,"draftkings","spreads",{side:"DET",line:3.5}),"—");
 assert.equal(ctx.match.showPaperAt(board,"draftkings","totals",ticket),"—");
}
console.log("Exact match and paper provenance checks passed.");

const rows=[
 {player:"A",market:"Points",line:25.5,p_over:.3,p_under:.65},
 {player:"B",market:"Points",line:25.5,p_over:.7,p_under:.25},
 {player:"C",market:"Points",line:25.5,p_over:null,p_under:null},
 {player:"D",market:"Points",line:25.5,p_over:0,p_under:1}
];
const ranked=mode=>ctx.match.sortSimProps(rows,mode).map(x=>x.player).join("");
assert.equal(ranked("over"),"BADC");
assert.equal(ranked("under"),"DABC");
assert.equal(ranked("player"),"ABCD");
assert.equal(ctx.match.showPaperAt({model_report:{paper:[{...pick,model:"AI Paper",result:"W"}]}},
  "draftkings","spreads",ticket),"—");
console.log("Original simulator probability sort checks passed.");

async function verifyAlternates(){
 const start=target.indexOf("const alternateCache=");
 const end=target.indexOf("function renderPane(",start);
 const empty=(n,value)=>n.append({content:value});
 const el=(tag,content)=>({tag,content,value:"",children:[],isConnected:true,
  append(...values){this.children.push(...values);if(this.tag==="select"&&values.length&&this.children.length===values.length)this.value=values[0].value;},
  replaceChildren(){this.children=[];},setAttribute(k,v){this[k]=v;}});
 const observed=[];
 let payload={date:"2026-12-07",version:"v0.2-frozen-22647",unverified:true,games:{
  "2026-12-07:BKN@CHI":{asof:"2026-12-07T15:00Z",rows:[
   {player:"Player A",team:"CHI",market:"PTS",side:"over",line:22.5,p:.61},
   {player:"Player B",team:"BKN",market:"REB",side:"under",line:6.5,p:.84}
  ]}
 }};
 const audit=vm.createContext({el,empty,note:empty,text:empty,ts:String,names:{},caps:String,pct:x=>Math.round(x*100)+"%",
  PulseMedia:{player:(name,team,showTeam)=>name+(showTeam?" · "+team:"")},
  searchControl:()=>({field:el("div"),input:el("input")}),
  fetch:async()=>({ok:true,json:async()=>payload}),table:(_,headers,rows)=>observed.push({headers,rows})});
 vm.runInContext(target.slice(start,end)+";this.open=alternates",audit);
 const parent=el("section");
 await audit.open({date:"2026-12-07",id:"2026-12-07:BKN@CHI"},parent);
 assert.match(parent.children[0].content,/^Unverified:/);
 assert.equal(observed[0].rows[0][0],"Player B · BKN");
 assert.equal(observed[0].rows[0][2],6.5);
 const side=parent.children[1].children[1].children[2];
 side.value="over";side.onchange();
 assert.equal(observed[1].rows.length,1);
 assert.equal(observed[1].rows[0][0],"Player A · CHI");
 const missing=el("section");
 await audit.open({date:"2026-12-07",id:"2026-12-07:AAA@BBB"},missing);
 assert.match(missing.children[1].children[0].content,/No alternate forecasts/);
 console.log("Verified unverified warning, generated threshold, sorting, filter, and empty match.");
}
verifyAlternates().catch(err=>{console.error(err);process.exitCode=1;});

vm.runInContext("this.quoteUi={propPriceText,visiblePropQuotes}",ctx);
const paired={prices:{O:-120,U:110},is_two_way:true,no_vig:{O:.5339,U:.4661}};
const one={prices:{O:180},is_two_way:false,no_vig:null,raw_implied:{O:1/2.8}};
assert.match(ctx.quoteUi.propPriceText(paired,"O"),/^53.4%/);
assert.match(ctx.quoteUi.propPriceText(one,"O"),/^35.7% \(raw\)/);
assert.equal(ctx.quoteUi.propPriceText(one,"U"),"—");
assert.equal(ctx.quoteUi.visiblePropQuotes([paired,one],true,false).length,1);
assert.equal(ctx.quoteUi.visiblePropQuotes([paired,one],true,true).length,2);
console.log("Verified no-vig pairs, one-way raw display and the default filter.");

const scoreSource=target.slice(target.indexOf("function challengerScoreData"),target.indexOf("function challengerScore(g,"));
const scoreContext=vm.createContext({names:{BOS:"Celtics",DET:"Pistons"},ORIGINAL_MODEL:"Challenger v0.1"});
vm.runInContext(scoreSource+";this.score=challengerScoreData",scoreContext);
const sample=[
 {model:"Challenger v0.1",asof:"2026-12-05T20:00Z",away:116.1,home:103.9},
 {model:"Different model",asof:"2026-12-05T20:45Z",away:101,home:120},
 {model:"Challenger v0.1",asof:"2026-12-05T21:00Z",away:122,home:108.4}
];
const final=scoreContext.score({away:"BOS",home:"DET",state:"post",ap:110,hp:114},sample);
assert.equal(final.teams[0].name,"Celtics");
assert.equal(final.teams[0].score,"122.0");
assert.equal(final.teams[1].score,"108.4");
assert.equal(final.teams[1].actual,114);
assert.equal(final.projected,"Celtics by 13.6 points");
assert.equal(final.actual,"Pistons won by 4 points");
const pre=scoreContext.score({away:"BOS",home:"DET",state:"pre",ap:0,hp:0},sample);
assert.equal(pre.actual,null);
assert.equal(pre.teams[0].actual,null);
assert.equal(scoreContext.score({away:"BOS",home:"DET",state:"in",ap:32,hp:30},sample).actual,null);
const tie=scoreContext.score({away:"BOS",home:"DET",state:"pre"},[{...sample[0],away:100.02,home:100.04}]);
assert.equal(tie.projected,"Even at the displayed precision");
console.log("Verified Challenger team labels, latest original projection, margin and separate final result.");

const simUi=target.slice(target.indexOf("const BOX_HEADERS="),target.indexOf("async function simulator(g,p)"));
const boxCtx=vm.createContext({});
vm.runInContext(simUi+";this.box=simulatorBoxData",boxCtx);
const archive=boxCtx.box({player_props:[
 {player:"Test",team:"BOS",market:"Points",projected:21.5,book:"draftkings",status:"recent_game_history"},
 {player:"Test",team:"BOS",market:"Points",projected:24,book:"fanduel",status:"recent_game_history"},
 {player:"Test",team:"BOS",market:"Assists",projected:null}
]});
assert.equal(archive.archived,true);
assert.equal(archive.teams.BOS[0].stats.PTS,21.5);
assert.equal(archive.teams.BOS[0].stats.AST,undefined);
assert.equal(boxCtx.box({box_score:{BOS:[]}}).archived,false);
assert.match(target,/Projected Box Score/);
console.log("Verified projected box score archive, source precedence, and missing stat handling.");

async function testVisibleBoxEntry(){
 const make=(tag,value)=>({tag,value,attrs:{},children:[],isConnected:true,hidden:false,
  append(...nodes){this.children.push(...nodes);},replaceChildren(){this.children=[];},setAttribute(k,v){this.attrs[k]=v;}});
 const app={simView:"original"};
 const c=vm.createContext({el:make,state:app,sethash:()=>{}, entryObservers:new WeakMap(),animateCardEntry:()=>{},
  methodology:p=>{const d=make("details");p.append(d);return d;},empty:(p,s)=>p.append(make("p",s)),
  tab:(p,label,on,fn)=>{const n=make("button",label);n.click=fn;p.append(n);return n;}});
 const a=target.indexOf("async function simulator(g,p)"),b=target.indexOf("async function archiveHistory",a);
 vm.runInContext(target.slice(a,b)+";this.open=simulator",c);
 const root=make("root");
 await c.open({sim_ready:false},root);
 const [nav,drawer,original,box]=root.children[0].children;
 assert.equal(drawer.tag,"details");
 assert.equal(nav.children[1].value,"Projected Box Score");
 assert.equal(box.hidden,true);
 nav.children[1].click();
 assert.equal(box.hidden,false);
 assert.equal(original.hidden,true);
 assert.match(box.children[0].value,/No projected box score for this matchup/);
 assert.match(target,/jump=el\("button","Projected Box Score"/);
 assert.match(target,/box-score-quick.*quick.append\(boxScoreJump\(\)\)/);
 assert.match(target,/addEventListener\("hashchange"/);
 console.log("Verified the box shortcut, nested tabs before data loads, and hash navigation.");
}
testVisibleBoxEntry().catch(err=>{console.error(err);process.exitCode=1;});

function testSharedMethodology(){
 const node=(tag,value,className)=>({tag,value,className,children:[],parentNode:null,attrs:{},
  append(...items){for(const x of items){x.parentNode=this;this.children.push(x);}},
  setAttribute(k,v){this.attrs[k]=v;},replaceChildren(){for(const x of this.children)x.parentNode=null;this.children=[];}});
 const mock=vm.createContext({el:node,text:(dst,s)=>dst.append(node("p",s)),
  document:{createTextNode:s=>node("#text",s)}});
 const start=target.indexOf("const methodologyBodies="),end=target.indexOf("function empty(",start);
 vm.runInContext(target.slice(start,end)+";this.helpers={note,methodology}",mock);
 const p=node("main"),h=mock.helpers;
 const body=h.methodology(p,"First rule");
 h.note(p,"Second rule");h.note(p,"Unverified",{visible:true});
 assert.equal(p.children.length,2);
 assert.equal(body.children.length,2);
 assert.equal(p.children[0].tag,"details");
 assert.equal(p.children[1].tag,"p");
 assert.equal(p.children[1].value,"Unverified");
 p.replaceChildren();h.note(p,"Third rule");
 assert.equal(p.children.length,1);
 assert.equal(p.children[0].children[1].children[0].value,"Third rule");
 console.log("Verified shared methodology deduplication, rerender and visible alerts.");
}
testSharedMethodology();

function testMatchupRecordLinks(){
 const elem=(tag,value,className)=>({tag,value,className,children:[],attrs:{},
  setAttribute(k,v){this.attrs[k]=v;},append(...xs){this.children.push(...xs);},replaceChildren(...xs){this.children=xs;}});
 const mock=vm.createContext({URLSearchParams,state:{pane:"sim",simView:"box"},names:{CHI:"Bulls",BKN:"Nets"},el:elem});
 const a=target.indexOf("function teamHref("),b=target.indexOf("function status(",a);
 vm.runInContext(target.slice(a,b)+";this.records={teamHref,teamRecord,recordText}",mock);
 const g={id:"2026-12-07:BKN@CHI",week:8,away:"BKN",home:"CHI",team_records:{
  away:{season:{w:9,l:13},last5:{w:2,l:3},away:{w:3,l:7},home:{w:6,l:6}},
  home:{season:{w:11,l:11},last5:{w:4,l:1},home:{w:7,l:4}}}};
 const away=mock.records.teamRecord(g,"away"),home=mock.records.teamRecord(g,"home");
 assert.equal(away.children[2].children[0].value,"Away");assert.equal(away.children[2].children[1].value,"3–7");
 assert.equal(home.children[2].children[0].value,"Home");assert.equal(home.children[2].children[1].value,"7–4");
 assert.equal(mock.records.recordText(null),"—");
 assert.equal(mock.records.teamRecord({...g,neutral_site:true},"away").children[2].children[0].value,"Neutral");
 assert.match(mock.records.teamHref(g,"BKN"),/^\.\/team\.html\?team=BKN&week=8&game=2026-12-07%3ABKN%40CHI&tab=sim&view=box$/);
 console.log("Verified matchup venue records, unavailable states and team links.");
}
testMatchupRecordLinks();
