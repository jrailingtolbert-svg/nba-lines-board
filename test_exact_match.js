const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const target=fs.readFileSync("index.template.html","utf8");
const start=target.indexOf("const pct=");
const end=target.indexOf("const weeks=");
const source=target.slice(start,end);
const ctx=vm.createContext({money:String});
vm.runInContext(source+";this.match={fitGame,fitProp,showPaperAt,rankPropRows}",ctx);
// Use fixed examples: live board data can change without breaking deployment.
const asof="2026-12-05T17:00:00Z";
const lines=[
 {market:"spreads",side:"DET",line:5.5,p:.55},
 {market:"totals",side:"over",line:207.5,p:.51}
];
const pick={real_wager:false,book:"draftkings",market:"spreads",side:"DET",line:5.5,price:-109};
const g={model_report:{
 games:["Model A","Model B","Model C"].map(model=>({model,asof,lines})),
 props:[{book:"draftkings",player:"Jayson Tatum",team:"BOS",market:"Points + Rebounds + Assists",line:40.5,over:.4247,asof}]
}};
assert(ctx.match.fitGame(g,"spreads","DET",5.5).length>=3);
assert.equal(ctx.match.fitGame(g,"spreads","DET",4.5).length,0);
assert(ctx.match.fitGame(g,"totals","over",207.5).length>=3);
assert.equal(ctx.match.fitGame(g,"totals","over",199.5).length,0);
const r={player:"Jayson Tatum",team:"BOS",market:"Pts + Reb + Ast",line:40.5};
assert.equal(ctx.match.fitProp(g,"draftkings",r).over,.4247);
assert.equal(ctx.match.fitProp(g,"draftkings",{...r,line:39.5}),undefined);
assert.equal(ctx.match.fitProp(g,"draftkings",{...r,team:"DET"}),undefined);
assert.equal(ctx.match.fitProp(g,"fanduel",r),undefined);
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
 {player:"A",market:"Points",line:25.5},{player:"B",market:"Points",line:25.5},
 {player:"C",market:"Points",line:25.5},{player:"D",market:"Points",line:25.5}
];
const fits={
 A:{over:.3,under:.65,base_over:.8,base_under:.2},
 B:{over:.7,under:.25,base_over:.3,base_under:.7},
 D:{base_over:0,base_under:1}
};
const ranked=mode=>ctx.match.rankPropRows(rows,x=>fits[x.player],mode).map(x=>x.row.player).join("");
assert.equal(ranked("over"),"BACD");
assert.equal(ranked("under"),"ABCD");
assert.equal(ranked("base_over"),"ABDC"); // a real 0% sorts above an unpriced row
assert.equal(ranked("base_under"),"DBAC");
assert.equal(ranked("player"),"ABCD");
const exact=ctx.match.rankPropRows([{...r,line:39.5},r],x=>ctx.match.fitProp(g,"draftkings",x),"over");
assert.equal(exact[0].rank,.4247);
assert.equal(exact[1].rank,-1);
console.log("Probability sort checks passed.");
