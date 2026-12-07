const assert=require("node:assert/strict"),p=require("./paper-explanation.js");
const event="2026-12-07:MIA@IND",asof="2026-12-07T13:03:49Z",before_date="2026-12-07";
const x={event,asof,market:"spreads",side:"MIA",price:-110,line:1.5,p:.51240011};
const dates=["2026-12-02","2026-12-01","2026-11-30"],g1={date:"2026-03-29",away:"MIA",home:"IND",ap:118,hp:135,neutral:false};
const g2={date:"2026-01-10",away:"MIA",home:"IND",ap:99,hp:123,neutral:false};
const g3={date:"2026-10-30",away:"IND",home:"MIA",ap:125,hp:145,neutral:false};
const role={n:3,dates,min:33.3,pts:29.2};
const old={published_at:"2026-12-07T13:00:00Z",source:"https://ak-static.cms.nba.com/referee/injury/Injury-Report_test.pdf",
 teams:{MIA:{players:[{name:"Giannis Antetokounmpo",status:"Questionable"}]}}};
const r={event,date:before_date,away:"MIA",home:"IND",snapshots:[{before_date,teams:{MIA:{last5:{...role,w:2,l:1,margin:2,ppg:113},
 venue:{...role,w:2,l:1,margin:-2,ppg:114}},IND:{venue:{...role,w:1,l:2,margin:-5.8,ppg:104.9}}},
 players:{MIA:{giannisantetokounmpo:{recent:role}}},h2h:{games:[g1,g2,g3,{...g1,date:before_date}]},style:{MIA:{through:dates[0],own:{ft_rate:36.4,three_rate:46.1,efg:57.4,tov:13.4}},
 IND:{through:dates[0],own:{ft_rate:26.7,efg:53,tov:12.4},allowed:{efg:56,three_rate:44}}}}],
 injuries:[old,{...old,published_at:"2026-12-07T13:04:00Z",teams:{MIA:{players:[{name:"Giannis Antetokounmpo",status:"Out"}]}}}]};
const packet={date:before_date,games:{[event]:r}},e=p.read(packet,x,{});
assert.equal(e.h.length,3);assert.equal(e.risk.status,"Questionable");
const {pro,con}=p.analyze(x,e),s=JSON.stringify(pro),c=JSON.stringify(con);
assert.match(s,/104.9 PPG/);assert.match(s,/36.4 FTA/);assert.match(s,/46.1%/);
assert.match(c,/−17.0 points.*−24.0 points/);assert.doesNotMatch(s,/Oct 30/);assert.match(c,/12.4/);
assert.match(p.mechanics(x),/loss by at most 1 point covers/);
const forecast={model:"Challenger v0.1",away:118.2,home:115.2,asof:"2026-12-07T05:22:00Z",lines:[{market:"spreads",side:"MIA",line:1.5,p:.63}]};
assert.equal(p.modelRef(x,{model_report:{games:[forecast,{...forecast,asof:"2026-12-07T13:04:00Z"}]}},null),forecast);
assert.equal(p.modelRef({...x,line:2},{model_report:{games:[forecast]}},null),null);
const m=p.lockedMath(x);assert.ok(m.gap<0);assert.equal(m.implied,110/210);
assert.match(p.time("2026-12-07T02:00:00Z"),/Dec 6, 8:00 PM CT/);
assert.equal(p.read(packet,{...x,asof:"2026-12-07T02:16:00Z"},{}),null);
const q={...x,market:"PROP:Points",side:"over",player:"Giannis Antetokounmpo",line:25.5};
const playerLog={...role,games:dates.map((date,i)=>({date,pts:[28,27,22][i]})),stat_n:{pts:3}};
r.snapshots[0].players.MIA.giannisantetokounmpo.recent=playerLog;
assert.match(JSON.stringify(p.analyze(q,p.read(packet,q,{})).pro),/2 hit, 1 missed/);
console.log("Verified separate lock math, venue evidence, injury/forecast lookahead rejection, and exact prop counts.");

assert.equal(p.edgeTone(m.gap),"negative");
assert.equal(p.edgeTone(p.lockedMath({...x,price:-114,p:.5390480072777681}).gap),"positive");
assert.equal(p.edgeTone(0),"neutral");
assert.equal(p.edgeTone(.0000001),"neutral");
assert.equal(p.edgeTone(null),"neutral");
assert.equal(p.bulletins([old],Date.parse("2026-12-07T12:59:00Z"),NaN).report,null);
assert.equal(p.bulletins([old],Date.parse("2026-12-07T12:59:00Z"),NaN).later,old.published_at);
assert.equal(p.bulletins([old],Date.parse(old.published_at),NaN).report,old);
assert.equal(e.report.published_at,"2026-12-07T13:00:00Z");
assert.equal(e.later,"2026-12-07T13:04:00Z");
