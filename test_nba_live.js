const assert=require("node:assert/strict"), l=require("./nba-live.js");
const g={id:"2026-12-05:BOS@DET",espn_id:"401909452",away:"BOS",home:"DET",start:"2026-12-06T00:30:00Z",state:"in",
 lines:[{book:"draftkings",market:"totals",quote:"2026-12-06T00:20:00Z",sides:[{side:"over",line:205.5,american:-110},{side:"under",line:205.5,american:-110}]}],
 props:{rows:[{player:"Late first capture",team:"BOS",market:"Points",line:2.5,prices:{O:-115}}]}};
const pre="2026-12-06T00:29:00Z";
const props={player:"Jayson Tatum",team:"BOS",market:"Pts + Reb + Ast",line:20.5,prices:{O:-105,U:-115}};
const h=[{seen:pre,quote:pre,rows:[props,{...props,market:"First Quarter Points",line:4.5}]},
         {seen:"2026-12-06T00:40:00Z",quote:pre,rows:[{...props,player:"Late first capture"}]}];
const mock={header:{competitions:[{id:"401909452",status:{type:{state:"in",completed:false}},competitors:[
 {homeAway:"home",team:{abbreviation:"DET"},score:"52"},{homeAway:"away",team:{abbreviation:"BOS"},score:"50"}]}]},
 boxscore:{players:[{team:{abbreviation:"BOS"},statistics:[{labels:["MIN","PTS","REB","AST","3PT"],athletes:[
 {athlete:{displayName:"Jayson Tatum",id:"1"},didNotPlay:false,stats:["12","15","4","3","3-7"]}]}]}]}};
const x=l.readGame(mock,g);
const rows=l.snapshotRows(g,h,[],Date.parse("2026-12-06T00:45:00Z"));
assert.equal(rows.length,6);
assert.equal(l.grade(g,rows[0],x).result,"Behind now");
assert.equal(l.grade(g,rows[1],x).result,"Ahead now");
assert.equal(l.grade(g,rows[2],x).actual,22);
assert.equal(l.grade(g,rows[2],x).result,"Ahead now");
assert.equal(l.grade(g,rows[4],x).result,"Not graded (market)");
assert.equal(l.grade(g,rows[2],{...x,final:true,state:"post"}).result,"Win");
assert.equal(l.marked([{...rows[0],real_wager:false}],rows[0]),true);
assert.equal(l.marked([{...rows[0],real_wager:true}],rows[0]),false);
assert.throws(()=>l.readGame(mock,{...g,espn_id:"999"}),/mismatch/);
assert.equal(l.snapshotRows(g,h,[{stage:"close",market:"totals",sides:[{side:"under",line:206.5,american:-112}]}],Date.parse("2026-12-06T00:45:00Z"))[0].line,206.5);
console.log("Verified live scores, sides, combo props, closing archive and pre-tip capture guard.");
const spread={market:"spreads",side:"BOS",line:-5.5};
assert.deepEqual(l.describe(spread,l.grade(g,spread,x)),{label:"Not covering",detail:"7.5 pts short of cover",tone:"minus"});
assert.equal(l.describe({...spread,line:"-5.5"},l.grade(g,{...spread,line:"-5.5"},x)).detail,"7.5 pts short of cover");
assert.equal(l.describe({...spread,side:"DET",line:-2},l.grade(g,{...spread,side:"DET",line:-2},x)).label,"On the spread");
assert.equal(l.describe({market:"h2h",side:"DET"},l.grade(g,{market:"h2h",side:"DET"},x)).detail,"2 pts ahead");
assert.equal(l.describe(rows[0],l.grade(g,rows[0],x)).label,"Over short");
assert.equal(l.describe(rows[1],l.grade(g,rows[1],x)).label,"Under holding");
assert.equal(l.describe(rows[1],l.grade(g,rows[1],x)).detail,"102 pts now · 103.5 below");
assert.equal(l.describe(rows[2],l.grade(g,rows[2],x)).label,"Over reached");
assert.equal(l.describe(rows[2],l.grade(g,rows[2],{...x,final:true,state:"post"})).detail,"22 final · 1.5 above");
assert.equal(l.describe(rows[2],l.grade(g,rows[2],{...x,state:"pre"})).label,"Not started");
assert.equal(l.describe(rows[4],l.grade(g,rows[4],x)).label,"Not tracked");
console.log("Verified explicit captured-line status for moneylines, spreads, totals, and props.");
