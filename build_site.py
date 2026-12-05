"""Build the private NBA website from timestamped feeds, no sportsbook credentials."""
import argparse, csv, gzip, json, re, sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parent
from sources import game_state, canon, row_id, day_of, ESPN, stamp, team, num
MOON="https://moonshotparlays.com"
ANCHOR=date(2026,10,19)
PACIFIC=ZoneInfo("America/Los_Angeles")
CT=ZoneInfo("America/Chicago")

def week(day):
    d=date.fromisoformat(day)
    return (d-ANCHOR).days//7+1

def clean(s):
    return " ".join(unescape(re.sub(r"<[^>]*>"," ",s)).split())

class PropTable(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.heading=False;self.h=[];self.team_text=[];self.in_team=False;self.player="";self.row=None;self.cell=None;self.results=[]
    def handle_starttag(self,tag,attrs):
        cls=dict(attrs).get("class","")
        if tag=="h3":self.heading=True;self.h=[];self.team_text=[];self.in_team=False
        if self.heading and tag=="span" and cls=="tm":self.in_team=True
        if tag=="tr":self.row=[]
        if tag=="td" and self.row is not None:self.cell=[]
        if tag=="br" and self.cell is not None:self.cell.append(" ")
    def handle_data(self,data):
        if self.heading and self.in_team:self.team_text.append(data)
        elif self.heading and not self.team_text:self.h.append(data)
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag=="span" and self.in_team:self.in_team=False
        if tag=="h3" and self.heading:
            p,t="".join(self.h),"".join(self.team_text)
            self.player=p.strip() if re.fullmatch(r"[A-Z]{2,4}",t.strip()) else ""
            self.club=canon(t.strip()) if self.player else ""
            self.heading=False
        if tag=="td" and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()));self.cell=None
        if tag=="tr" and self.row is not None:
            if self.player and len(self.row)>=2:
                desc,prices=self.row[:2]
                d=re.fullmatch(r"(.+?)\s+(\d+(?:\.\d+)?)",desc)
                odds=re.findall(r"\b([OU])\s*([+-]\d{3,6})\b",prices.replace("−","-"))
                if d and odds:
                    self.results.append(dict(player=self.player,team=self.club,market=d[1],line=float(d[2]),prices={k:int(v) for k,v in odds}))
            self.row=None

def pacific_fields(x,anchor):
    # The publisher shows PT and omits the year. Choose the closest date to this slate.
    options=[]
    for y in (anchor.year-1,anchor.year,anchor.year+1):
        try:
            t=datetime.strptime(f"{x}, {y}","%a, %b %d at %I:%M %p, %Y").replace(tzinfo=PACIFIC)
            options.append(t)
        except ValueError: pass
    if not options:raise ValueError("Malformed local timestamp")
    return min(options,key=lambda t:abs(t.date()-anchor))

def parse_props(html,url,now):
    lead=re.search(r'<p class="lede">(.*?)</p>',html,re.S)
    if not lead:raise ValueError("No matchup header")
    p=clean(lead[1])
    m=re.search(r"^(.+?) at (.+?), tip-off (\w{3}, \w{3} \d+ at \d{1,2}:\d{2} [AP]M) PT",p)
    ts=re.search(r"Lines pulled (\w{3}, \w{3} \d+ at \d{1,2}:\d{2} [AP]M) PT",p)
    if not m or not ts or "DraftKings" not in p:raise ValueError("Missing verified bookmaker/timestamps")
    a,h=team(m[1]),team(m[2])
    if not a or not h:raise ValueError("Unknown teams")
    tip=pacific_fields(m[3],now.astimezone(PACIFIC).date())
    quote=pacific_fields(ts[1],tip.date())
    if not tip-timedelta(days=3)<=quote<tip or quote>now:raise ValueError("Wrong prop date")
    section=re.search(r"<h2>Every .+? prop</h2>(.*?)(?:</main>|</article>)",html,re.S)
    if not section:raise ValueError("Full prop table missing")
    parser=PropTable();parser.feed(section[1])
    rows=[r for r in parser.results if r["team"] in (a,h)]
    if not rows:raise ValueError("No matched player props")
    key=row_id(day_of(tip.isoformat()),h,a)
    return key,dict(source=url,quote=quote.isoformat(),tip=tip.isoformat(),rows=rows)

def read(p,default):return json.loads(p.read_text()) if p.exists() else default
def write(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,indent=2,ensure_ascii=False,allow_nan=False)+"\n")
def http(url):
    req=Request(url,headers={"User-Agent":"NBA Research Board/1.0","Accept":"text/html,application/json"})
    with urlopen(req,timeout=12) as f:
        if url.startswith(MOON) and not f.url.startswith(MOON+"/"):raise ValueError("Unexpected source redirect")
        return f.read(4*1024*1024).decode("utf-8")
def upcoming(today,fixture=None):
    def fetch(d):
        key=d.strftime("%Y%m%d")
        raw=(fixture/f"scoreboard-{key}.json").read_text() if fixture else http(ESPN+"?dates="+key)
        return game_state(json.loads(raw)["events"])
    out={}
    with ThreadPoolExecutor(max_workers=6) as pool:
        q=[pool.submit(fetch,today+timedelta(days=i)) for i in range(8)]
        for f in q:
            try:out.update(f.result())
            except Exception:pass # current scoreboard/odds coverage may be partial
    return out
def latest_history(db):
    grouped=defaultdict(dict)
    for path in sorted((db/"quotes").glob("*.ndjson")):
        for line in path.read_text().splitlines():
            q=json.loads(line)
            if q.get("market") not in ("h2h","spreads","totals"):continue
            key=(q["book"],q["market"],q["quote"])
            value=dict(book=q["book"],market=q["market"],quote=q["quote"],source=q.get("observation",""),sides=q["sides"])
            grouped[q["event"]][key]=value
    return {k:sorted(v.values(),key=lambda x:stamp(x["quote"]),reverse=True) for k,v in grouped.items()}
def github_json(repository,path):
    import base64, hashlib
    meta=json.loads(http(f"https://api.github.com/repos/{repository}/contents/{path}"))
    raw=base64.b64decode(meta["content"])
    if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=meta.get("sha"):
        raise ValueError("Feed blob mismatch")
    return json.loads(raw)

def add_public_lines(state,schedule,now):
    source=github_json("kevbowl/odds-fetcher","odds/nba.json")
    history=read(state/"market_history.json",{})
    for e in source:
        if e.get("sport_key")!="basketball_nba":continue
        h,a=team(e["home_team"]),team(e["away_team"])
        if not h or not a:continue
        key=row_id(day_of(e["commence_time"]),h,a)
        g=schedule.get(key)
        if not g or g["state"]!="pre" or g["cancelled"] or now>=min(stamp(g["start"]),stamp(e["commence_time"])):continue
        rows=history.setdefault(key,[])
        known={(r["book"],r["market"],r["quote"]) for r in rows}
        for bk in e["bookmakers"]:
            for m in bk["markets"]:
                if m["key"] not in ("h2h","spreads","totals"):continue
                quote=m.get("last_update") or bk.get("last_update")
                group=(bk["key"],m["key"],quote)
                if not quote or stamp(quote)>now or group in known:continue
                side=[]
                for x in m["outcomes"]:
                    p=num(x.get("price"))
                    k=team(x["name"]) if x["name"] not in ("Over","Under") else x["name"].lower()
                    if k and p is not None and abs(p)>=100:
                        side.append(dict(side=k,line=num(x.get("point")),american=p))
                if side:rows.append(dict(book=bk["key"],market=m["key"],quote=quote,sides=side,source="PUBLIC_DK_RELAY"))
        history[key]=sorted(rows,key=lambda x:stamp(x["quote"]),reverse=True)
    write(state/"market_history.json",history)

def paper_state(report,game):
    """Settle only already-published hypothetical entries from the final game score."""
    cleaned=[]
    for p in report.get("paper",[]):
        if p.get("real_wager") is not False:continue
        v=dict(p)
        # The private ledger wins if it has already posted a result.
        if v.get("result")=="PENDING" and game.get("state")=="post" and v.get("market") in {"h2h","spreads","totals"}:
            h,a=game.get("hp"),game.get("ap")
            if h is not None and a is not None and h!=a and v.get("stake")==1 and abs(v["price"])>=100:
                if v["market"]=="totals" and v["side"] in ("over","under"):
                    edge=(h+a-v["line"])*(1 if v["side"]=="over" else -1)
                elif v["side"] in (game["home"],game["away"]):
                    edge=(h-a)*(1 if v["side"]==game["home"] else -1)+(v["line"] or 0)
                else:edge=None
                if edge is not None:
                    v["result"]="W" if edge>0 else "L" if edge<0 else "PUSH"
                    v["units"]=round(v["price"]/100 if v["price"]>0 else -100/v["price"],6) if edge>0 else -1 if edge<0 else 0
        if v.get("result")=="PENDING" and game.get("state")=="cancelled":
            v.update(result="VOID",units=0)
        cleaned.append(v)
    return {**report,"paper":cleaned}

def run(out,db,webout,state,now,fixture=None,public=False,source_fixture=None):
    today=now.astimezone(CT).date()
    props=read(state/"dk_props.json",{})
    stamp_stats={}
    def web_fetch(url):
        if source_fixture:
            name="moonshot-home.html" if url.endswith("/nba/") else url.rstrip("/").split("/")[-1]+".html"
            return (source_fixture/name).read_text()
        return http(url)
    try:
        html=web_fetch(MOON+"/nba/")
        links=sorted(set(re.findall(r'href="(/props/nba/[a-z0-9-]+/)"',html)))[:16]
        stamp_stats["discover"]=len(links)
        with ThreadPoolExecutor(max_workers=4) as p:
            pages={path:p.submit(web_fetch,urljoin(MOON,path)) for path in links}
            for path,f in pages.items():
                try:
                    key,s=parse_props(f.result(),urljoin(MOON,path),now)
                    if key not in props or stamp(s["quote"])>=stamp(props[key]["quote"]):props[key]=s
                except Exception as err:stamp_stats[path]=str(err)
    except Exception as err:stamp_stats["props_feed"]=str(err)
    games={}
    hist=out/"game_history.csv.gz"
    if hist.exists():
        with gzip.open(hist,"rt") as f:
            for r in csv.DictReader(f):
                if int(r["season"])!=2027 or date.fromisoformat(r["date"])<ANCHOR:continue
                k=row_id(r["date"],r["home"],r["away"])
                games[k]=dict(home=canon(r["home"]),away=canon(r["away"]),start=None,hp=int(r["home_pts"]),ap=int(r["away_pts"]),state="post")
    schedule=read(state/"schedule.json",{})
    schedule.update(read(db/"final_games.json",{}))
    schedule.update(upcoming(today,fixture))
    if public and not fixture:
        # Yesterday is queried after midnight to move yesterday's final scores into the archive.
        try:
            yp=(today-timedelta(days=1)).strftime("%Y%m%d")
            schedule.update(game_state(json.loads(http(ESPN+"?dates="+yp))["events"]))
        except Exception as e:stamp_stats["results"]=str(e)
    for k,r in schedule.items():
        games[k]=dict(home=r["home"],away=r["away"],start=r["start"],hp=r["hp"] if r["final"] else None,ap=r["ap"] if r["final"] else None,
                      state="cancelled" if r["cancelled"] else r["state"])
    histories=latest_history(db)
    if public and not fixture:
        try:
            add_public_lines(state,schedule,now)
        except Exception as err:stamp_stats["game_feed"]=str(err)
    public_history=read(state/"market_history.json",{})
    if public:histories=public_history
    else:
        for k,qs in public_history.items():histories.setdefault(k,qs)
    ft=read(state/"model.json",{}) if not public else {}
    if not public:
        for r in read(out/"game_board.json",[]):
            if r["book"]!="draftkings":continue
            k=row_id(day_of(r["commence_time"]),r["home"],r["away"])
            f=ft.setdefault(k,{})
            f.update(home_pts=r["projected_home"],away_pts=r["projected_away"],features_through=r["features_through"])
            if r["market"]=="h2h" and team(r["side"])==canon(r["home"]):f["home_win"]=r["model_win"]
    for k,p in props.items():
        if k not in games:
            d,ab=k.split(":");a,h=ab.split("@")
            games[k]=dict(home=h,away=a,start=p["tip"],hp=None,ap=None,state="pre" if stamp(p["tip"])>now else "archived")
    for k,hs in histories.items():
        if k not in games:
            d,ab=k.split(":");a,h=ab.split("@")
            games[k]=dict(home=h,away=a,start=None,hp=None,ap=None,state="archived")
    u=defaultdict(list)
    watch=read(out/"prop_watch.json",[])
    if public and not fixture:
        try:
            arc=github_json("macassvic-cmd/arc-lab","data/board_latest.json")
            if arc.get("platform")!="underdog" or arc.get("league")!="NBA":raise ValueError("Unexpected pick'em payload")
            watch=[{**x,"source_quote_utc":arc["source_updated_at"]} for x in arc["entries"] if x.get("game_status")=="scheduled"]
        except Exception as err:stamp_stats["underdog_feed"]=str(err)
    for r in watch:
        if " @ " not in r["game"]:continue
        a,h=r["game"].split(" @ ");k=row_id(day_of(r["scheduled_at"]),h,a)
        u[k].append(dict(player=r["player"],team=r["team"],market=r["market"],line=r["line"],quote=r["source_quote_utc"]))
    archive_ud=read(state/"underdog.json",{})
    archive_ud.update(u)
    published=read(ROOT/"site-model-data.json",{})
    for key,r in games.items():
        hs=histories.get(key,[])
        current={}
        for x in hs:current.setdefault((x["book"],x["market"]),x)
        r.update(id=key,date=key.split(":")[0],week=week(key.split(":")[0]),lines=list(current.values()),history=hs,
                 props=props.get(key),other_props=archive_ud.get(key,[]))
        if key in ft:r["model"]=ft[key]
        if key in published:r["model_report"]=paper_state(published[key],r)
    data=dict(generated=now.isoformat(),default_week=week(today.isoformat()),coverage=stamp_stats,
              games=sorted((r for r in games.values() if r["week"]>0),key=lambda r:(r["date"],r["start"] or "",r["away"])))
    write(state/"dk_props.json",props);write(state/"underdog.json",archive_ud)
    write(state/"schedule.json",schedule)
    if not public:write(state/"model.json",ft)
    template=(ROOT/"index.template.html").read_text()
    datajs=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<","\\u003c")
    webout.mkdir(parents=True,exist_ok=True);(webout/"index.html").write_text(template.replace("/*__NBA_DATA__*/",datajs))
    (webout/".nojekyll").touch()
    print(json.dumps(dict(games=len(data["games"]),weeks=len({r["week"] for r in data["games"]}),draftkings_props=sum(len(x["rows"]) for x in props.values()),covered_dk_games=len(props),sources=stamp_stats)))
    return data

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--out",type=Path,default=Path("out"));ap.add_argument("--db",type=Path,default=Path("tracking"))
    ap.add_argument("--site",type=Path,default=Path("site_build"));ap.add_argument("--state",type=Path,default=Path("tracking/web_state"))
    ap.add_argument("--fixtures",type=Path);ap.add_argument("--source-fixtures",type=Path);ap.add_argument("--at")
    ap.add_argument("--public",action="store_true",help="Exclude model projections. Does not publish or change visibility.")
    a=ap.parse_args()
    if a.at and not (a.fixtures and a.source_fixtures):ap.error("--at requires both fixture inputs")
    run(a.out,a.db,a.site,a.state,stamp(a.at) if a.at else datetime.now(timezone.utc),a.fixtures,a.public,a.source_fixtures)
