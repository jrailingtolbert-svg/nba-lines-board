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
