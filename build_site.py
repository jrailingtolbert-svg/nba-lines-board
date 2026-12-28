"""Build the private NBA website from timestamped feeds, no sportsbook credentials."""
import argparse, csv, gzip, hashlib, json, os, re, sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parent
from sources import game_state, canon, row_id, day_of, ESPN, stamp, team, num, ET
from book_extension import fetch_extended
from archive_odds import collect_archive
from nba_injuries import fetch_injury_report, injuries_for_game
from player_history import collect as collect_history, for_game as player_game_history, read_table as read_player_table
from player_prop_context import collect_context
from slate_simulator import simulate_game
from original_only import challenger_report, slate
from alternate_display import public_day
from public_snapshots import capture_drop, supplemental_for_game, merge_props
from prop_quote import annotate, quote_identity
from paper_publish import publish_paper_context
from challenger_props import publish as publish_challenger_props
from team_stats import collect_team_data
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
                    offer=annotate(dict(player=self.player,team=self.club,market=d[1],line=float(d[2]),prices=dict(odds)))
                    if offer["prices"]:self.results.append(offer)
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
    try:
        meta=json.loads(http(f"https://api.github.com/repos/{repository}/contents/{path}"))
    except HTTPError as err:
        # Known public relays only. A GitHub API quota error should not strand the board.
        allowed={("kevbowl/odds-fetcher","odds/nba.json"),("macassvic-cmd/arc-lab","data/board_latest.json")}
        if (repository,path) not in allowed or err.code not in (403,429,500,502,503,504):raise
        url=f"https://raw.githubusercontent.com/{repository}/main/{path}"
        req=Request(url,headers={"User-Agent":"NBA Research Board/1.0","Accept":"application/json"})
        with urlopen(req,timeout=12) as resp:
            if resp.geturl()!=url:raise ValueError("Unexpected raw feed redirect")
            raw=resp.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:raise ValueError("Raw feed too large")
        data=json.loads(raw)
        if repository=="kevbowl/odds-fetcher":
            if not isinstance(data,list) or any(not isinstance(x,dict) or x.get("sport_key")!="basketball_nba"
                                               or not isinstance(x.get("bookmakers"),list) for x in data):
                raise ValueError("Raw NBA odds schema mismatch")
        elif not isinstance(data,dict) or data.get("platform")!="underdog" or data.get("league")!="NBA" or not isinstance(data.get("entries"),list):
            raise ValueError("Raw Underdog schema mismatch")
        return data
    raw=base64.b64decode(meta["content"])
    if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=meta.get("sha"):
        raise ValueError("Feed blob mismatch")
    return json.loads(raw)

from pregame_guard import guarded, phase_ok
from dk_capture import timestamps, record_total, finalized
from market_history import read_history, write_history

def add_public_lines(state,schedule,now,totals_capture=None,clock=None):
    source=github_json("kevbowl/odds-fetcher","odds/nba.json")
    now=clock() if clock else now
    history=read_history(state)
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
                if not phase_ok(e,bk,m) or not guarded(quote,now,now,g["start"],e["commence_time"],trusted_pregame=True):continue
                side=[]
                for x in m["outcomes"]:
                    p=num(x.get("price"))
                    k=team(x["name"]) if x["name"] not in ("Over","Under") else x["name"].lower()
                    if k and p is not None and abs(p)>=100:
                        side.append(dict(side=k,line=num(x.get("point")),american=p))
                if side:
                    row=dict(book=bk["key"],market=m["key"],quote=quote,observed_at=now.isoformat(),phase="prematch",
                        start=g["start"],sides=side,source="PUBLIC_DK_RELAY",is_main_line=True,
                        **timestamps(now, quote=m.get("last_update"), quote_kind="provider_market_last_update"))
                    if totals_capture is not None:
                        record_total(totals_capture,key,row,now,g["start"],e["commence_time"])
                    if group not in known:
                        rows.append(row)
                        known.add(group)
        history[key]=sorted(rows,key=lambda x:stamp(x["quote"]),reverse=True)
    write_history(state,history)

def archive_dk_props(state,webout,props,schedule,now,resight):
    """Keep the exact relayed pregame snapshots; don't pass off a late import as a quote capture."""
    index=state/"dk_prop_history"
    index.mkdir(parents=True,exist_ok=True)
    changes={}
    for key,item in props.items():
        g=schedule.get(key)
        if not g or not g.get("start") or g.get("cancelled"):continue
        seen=item.get("seen")
        observed=seen or now
        if not phase_ok(item) or not guarded(item.get("quote"),observed,observed,g["start"],trusted_pregame=bool(seen) or g.get("state")=="pre"):continue
        if seen and stamp(seen)>now:continue
        if not (item["source"].startswith(MOON+"/props/nba/") or item["source"]=="https://the-odds-api.com/sports/nba-odds.html"):continue
        valid_rows=[row for row in item["rows"] if phase_ok(row) and guarded(row.get("quote") or item.get("quote"),observed,observed,g["start"],trusted_pregame=True)]
        if not valid_rows:continue
        # The relay's "Lines pulled" time is a publisher snapshot, not a book quote.
        relay=item["source"].startswith(MOON+"/props/nba/")
        normalized=[]
        for row in valid_rows:
            row_relay=relay or row.get("source")=="Moonshot Parlays"
            normalized.append({
                **row,
                **timestamps(row.get("observed_at_utc") or observed,
                             quote=None if row_relay else row.get("quote_time_utc"),
                             quote_kind=None if row_relay else row.get("quote_time_kind"),
                             snapshot=(row.get("quote") or item["quote"]) if row_relay else row.get("source_snapshot_at_utc")),
                "is_main_line": None if row_relay else row.get("is_main_line"),
                "line_type_source": "unverified" if row_relay else row.get("line_type_source","unverified"),
            })
        valid_rows=[annotate(row) for row in normalized]
        digest_rows=[{k:v for k,v in quote_identity(row).items() if k!="observed_at_utc"} for row in valid_rows]
        digest=hashlib.sha256(json.dumps(digest_rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        day=key.split(":",1)[0]
        if day not in changes:changes[day]=read(index/(day+".json"),{})
        known=changes[day].setdefault(key,[])
        if not any(r["quote"]==item["quote"] and r["digest"]==digest for r in known):
            known.append(dict(book="draftkings",quote=item["quote"],seen=seen or now.isoformat(),phase="prematch",start=g["start"],
                source=item["source"],**timestamps(observed, snapshot=item["quote"] if relay else None),
                record_type="PREGAME_CAPTURE" if key in resight or seen else "RETAINED_PREGAME_TABLE",
                digest=digest,rows=valid_rows))
    for day,data in changes.items():write(index/(day+".json"),data)
    counts={}
    supplement=state/"supplemental_props"
    for filename in sorted({p.name for directory in (index,supplement) for p in directory.glob("????-??-??.json")}):
        data=read(index/filename,{})
        for game,items in read(supplement/filename,{}).items():
            data.setdefault(game,[]).extend({**s,"rows":[r for r in s["rows"] if r["book"]=="draftkings"]}
                for s in items if any(r["book"]=="draftkings" for r in s["rows"]))
        for key,items in data.items():
            counts[key]=len(items)
            data[key]=[{**s,"rows":[annotate(r) for r in s["rows"]]} for s in items]
        webpath=webout/"prop-history"/filename
        webpath.parent.mkdir(parents=True,exist_ok=True)
        webpath.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")
    return counts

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
    today=now.astimezone(ET).date()
    props=read(state/"dk_props.json",{})
    stamp_stats={};resight=set()
    def web_fetch(url):
        if source_fixture:
            name="moonshot-home.html" if url.endswith("/nba/") else url.rstrip("/").split("/")[-1]+".html"
            return (source_fixture/name).read_text()
        return http(url)
    try:
        html=web_fetch(MOON+"/nba/")
        links=sorted(set(re.findall(r'href="(/props/nba/[a-z0-9-]+/)"',html)))
        stamp_stats["discover"]=len(links)
        with ThreadPoolExecutor(max_workers=4) as p:
            pages={path:p.submit(web_fetch,urljoin(MOON,path)) for path in links}
            for path,f in pages.items():
                try:
                    page=f.result()
                    seen_at=now if source_fixture or fixture else datetime.now(timezone.utc)
                    key,s=parse_props(page,urljoin(MOON,path),seen_at)
                    if key not in props or stamp(s["quote"])>=stamp(props[key]["quote"]):
                        old=props.get(key,{})
                        if s["quote"]==old.get("quote") and [quote_identity(r) for r in s["rows"]]==[quote_identity(r) for r in old.get("rows",[])] and old.get("seen"):
                            s["seen"]=old["seen"]
                        else:s["seen"]=seen_at.isoformat()
                        props[key]=s
                        resight.add(key)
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
    if public and not fixture:
        try:stamp_stats["drop_coverage"]=capture_drop(schedule,now,state/"supplemental_props")
        except Exception as err:stamp_stats["drop_coverage"]={"status":"unavailable","reason":type(err).__name__}
    for k,r in schedule.items():
        games[k]=dict(home=r["home"],away=r["away"],start=r["start"],hp=r["hp"] if r["final"] else None,ap=r["ap"] if r["final"] else None,
                      state="cancelled" if r["cancelled"] else r["state"],espn_id=r.get("id"))
    histories=latest_history(db)
    totals_path=state/"dk_total_capture.json"
    totals_capture=read(totals_path,{})
    clock=lambda:datetime.now(timezone.utc)
    if public and not fixture:
        try:
            add_public_lines(state,schedule,now,totals_capture,clock)
        except Exception as err:stamp_stats["game_feed"]=str(err)
    public_history=read_history(state)
    if public and not fixture:
        extended=fetch_extended(schedule,now,props,public_history,totals_capture=totals_capture,clock=clock)
        stamp_stats["extended_draftkings"]=extended
        if extended.get("games") or not (state/"market_history_manifest.json").exists():write_history(state,public_history)
    if public:
        histories=public_history
        snapshots=finalized(totals_capture,schedule,clock() if not fixture else now)
        write(totals_path,snapshots)
        write(webout/"dk-total-capture.json",snapshots)
        stamp_stats["dk_total_capture"]={k:sum(k in x for x in snapshots.values())
                                        for k in ("first_morning","last_pregame","near_close")}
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
    injury_r=read(state/"injury_current.json",{}) if fixture else fetch_injury_report(now)
    injury_views=read(state/"injury_matchups.json",{})
    if injury_r.get("status")=="available":
        write(state/"injury_current.json",injury_r)
    elif not fixture:
        prior=read(state/"injury_current.json",{})
        published=prior.get("published_at")
        if published and stamp(published).astimezone(ET).date()==today and prior.get("status")=="available":
            injury_r={**prior,"freshness":"stale","unavailable_reason":"New report check failed; showing the last verified report."}
    # Public feed is also consumed by the private tracking workflow; not used as a private model feature.
    write(webout/"injuries"/"current.json",injury_r)
    player_hist={};history_health={}
    if not fixture:
        try:player_hist,history_health=collect_history(today)
        except Exception as err:history_health={"status":"unavailable","reason":type(err).__name__}
    stamp_stats["player_history"]=history_health
    stamp_stats["injuries"]={k:injury_r.get(k) for k in ("status","freshness","published_at")}
    published={e:f for e,r in read(ROOT/"site-model-data.json",{}).items()
               if (f:=challenger_report(r))}
    archive_file=state/"open_close_archive.json"
    independent=read(archive_file,{"games":{},"checked_at":None,"source":None})
    due=not independent.get("checked_at") or now-stamp(independent["checked_at"])>timedelta(hours=6)
    if due and not fixture:
        try:
            archived,meta=collect_archive(today)
            if archived:
                independent={**meta,"games":{**independent.get("games",{}),**archived},"checked_at":now.isoformat()}
                archive_file.parent.mkdir(parents=True,exist_ok=True)
                archive_file.write_text(json.dumps(independent,separators=(",",":"))+"\n")
        except Exception as e:stamp_stats["archived_draftkings"]=type(e).__name__
    recorded=independent.get("games",{})
    per_date=defaultdict(dict)
    for k,rows in recorded.items():per_date[k.split(":",1)[0]][k]=rows
    for d,rows in per_date.items():
        p=webout/"open-close"/(d+".json")
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps({"source":independent.get("source"),"games":rows},separators=(",",":"))+"\n")
    stamp_stats["draftkings_archive_games"]=len(recorded)
    prop_counts=archive_dk_props(state,webout,props,schedule,clock() if public and not fixture else now,resight)
    simdir=state/"simulations";simdir.mkdir(parents=True,exist_ok=True)
    daily={}
    for path in simdir.glob("????-??-??.json"):
        old=read(path,{})
        clean=slate(old)
        if clean!=old:
            write(path,clean)
        daily[path.stem]=clean
    for key,r in games.items():
        hs=histories.get(key,[])
        current={}
        for x in hs:current.setdefault((x["book"],x["market"]),x)
        extra=supplemental_for_game(key,state/"supplemental_props")
        dk,other_books=merge_props(props.get(key),extra)
        r.update(id=key,date=key.split(":")[0],week=week(key.split(":")[0]),lines=list(current.values()),history=hs,
                 props=dk,alternate_book_props=other_books,other_props=archive_ud.get(key,[]),prop_history_count=prop_counts.get(key,0))
        day=r["date"]
        if r["state"]=="pre":
            r["injuries"]=injuries_for_game(injury_r,key,r["away"],r["home"])
            if key in injury_r.get("games",{}) and injury_r.get("status")=="available":injury_views[key]=r["injuries"]
        else:
            r["injuries"]=injury_views.get(key)
        if r.get("start") and r["state"]=="pre" and now+timedelta(minutes=2)<stamp(r["start"])<=now+timedelta(hours=30) and (r["lines"] or r["props"] or r["other_props"]):
            try:
                target_day=date.fromisoformat(day)
                result=simulate_game(r,injuries=r.get("injuries"),player_history=player_game_history(player_hist,target_day,{r["away"],r["home"]}),
                                     draws=8000)
                result["calculated_at"]=now.isoformat()
                result["player_history"]=history_health
                if result.get("injuries"):result["injuries"]["freshness"]=(r.get("injuries") or {}).get("freshness")
                daily.setdefault(day,{})[key]=result
            except Exception as err:stamp_stats["sim:"+key]=type(err).__name__+": "+str(err)
        r["sim_ready"]=key in daily.get(day,{})
        r["has_open_close"]=key in recorded
        verified={x["market"]:x for x in r["lines"] if x["book"]=="draftkings" and x["market"] in ("h2h","spreads","totals") and len(x["sides"])>=2}
        r["coverage"]={"dk_core":sorted(verified),"dk_latest":max((x["quote"] for x in verified.values()),key=stamp,default=None),
                       "dk_prop_count":len(r["props"]["rows"]) if r["props"] else 0,"dk_props_at":r["props"]["quote"] if r["props"] else None,
                       "book_count":len({x["book"] for x in r["lines"]})}
        if key in published:r["model_report"]=paper_state(published[key],r)
    for key,value in daily.items():
        if value:
            write(simdir/(key+".json"),value)
            write(webout/"simulations"/(key+".json"),value)
    write(state/"injury_matchups.json",injury_views)
    refresh={}
    if public:
        run=os.environ.get("GITHUB_RUN_ID","")
        event=os.environ.get("GITHUB_EVENT_NAME","local")
        if event=="push" and os.environ.get("NBA_HEAD_MESSAGE","").startswith("Request automatic NBA"):
            event="fallback"
        freshest={"draftkings_game":None,"draftkings_props":None}
        for g in games.values():
            if g["date"]!=today.isoformat():continue
            for field,k in (("dk_latest","draftkings_game"),("dk_props_at","draftkings_props")):
                t=g["coverage"].get(field)
                if t and (not freshest[k] or stamp(t)>stamp(freshest[k])):freshest[k]=t
        refresh={"built_at":now.isoformat(),"trigger":event if event in {"schedule","fallback","workflow_dispatch","push","local"} else "unknown",
                 "run_id":run if run.isdigit() else None,"latest_source_times":freshest,
                 "feed_status":{"draftkings_game":"unavailable" if stamp_stats.get("game_feed") else "checked",
                                "draftkings_props":"unavailable" if stamp_stats.get("props_feed") else "checked",
                                "supplemental_props":stamp_stats.get("drop_coverage",{}).get("status")}}
        write(state/"refresh-health.json",refresh)
        write(webout/"refresh-health.json",refresh)
    data=dict(generated=now.isoformat(),refresh=refresh,default_week=week(now.astimezone(CT).date().isoformat()),today=today.isoformat(),coverage=stamp_stats,
              games=sorted((r for r in games.values() if r["week"]>0),key=lambda r:(r["date"],r["start"] or "",r["away"])))
    # Team records and ESPN portraits are display-only, after all model/simulator work.
    targets={k:{**v,**schedule.get(k,{})} for k,v in games.items()}
    team_records, team_data = collect_team_data(targets,state,now,fetch=None if fixture or source_fixture else http)
    for g in data["games"]:
        context=team_records.get(g["id"])
        if context:
            g["team_records"]=context
    write(state/"dk_props.json",props);write(state/"underdog.json",archive_ud)
    write(state/"schedule.json",schedule)
    if not public:write(state/"model.json",ft)
    if public:
        # A distinct paper-only lane. None of its results are model or AI inputs.
        stamp_stats["challenger_props"], challenger_prop_picks = publish_challenger_props(
            state, webout, games=games, official=schedule, offers=props,
            seen_this_run=resight if not (fixture or source_fixture) else set(), history=player_hist,
            through=history_health.get("through"), now=clock() if not (fixture or source_fixture) else now,
            fetch_box=None if (fixture or source_fixture) else lambda url:json.loads(http(url)),
            injury_reports=read(state/"paper_injury_context.json",{}))
        stamp_stats["paper_context"] = publish_paper_context(ROOT,state,webout,games=games,schedule=schedule,
              injuries=injury_views,player_history=player_hist,now=now,extra_picks=challenger_prop_picks)
    # Attach display metadata only after the simulator and all paper lanes have run.
    if public and not fixture and not source_fixture:
        try:
            context=collect_context(today,schedule,state/"dk_prop_history",read_player_table)
            count=0
            for g in data["games"]:
                if not g.get("props") or not g["props"].get("rows"):
                    continue
                target_day=date.fromisoformat(g["date"])
                g["props"]={**g["props"],"rows":[
                    {**row,"historical_display":context.annotate(row,target_day)}
                    for row in g["props"]["rows"]]}
                count+=len(g["props"]["rows"])
            stamp_stats["prop_display_history"]={"through":context.through.isoformat() if context.through else None,
                                                  "rows":count}
        except Exception as err:
            stamp_stats["prop_display_history"]={"status":"unavailable","reason":type(err).__name__}
    # The verified seed covers the first build even with a pre-upgrade stats cache.
    # Keep exact name + team only, and suppress ambiguous identities in the browser.
    media_seed=read(ROOT/"espn-headshots.json",{})
    media={code:[*media_seed.get(code,[])] for code in team_data["teams"]}
    for code, row in team_data["teams"].items():
        known={(name,ident) for name,ident in media[code]}
        for player in row["players"]:
            ident=player.get("espn_headshot_id")
            if ident and (player["name"],ident) not in known:
                media[code].append([player["name"],ident])
                known.add((player["name"],ident))
    data["player_portraits"]=media
    template=(ROOT/"index.template.html").read_text()
    datajs=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<","\\u003c")
    webout.mkdir(parents=True,exist_ok=True);(webout/"index.html").write_text(template.replace("/*__NBA_DATA__*/",datajs))
    (webout/"team.html").write_bytes((ROOT/"team.template.html").read_bytes())
    write(webout/"team-stats.json",team_data)
    for media_file in ("espn-media.js","espn-media.css","paper-explanation.js","paper-explanation.css"):
        (webout/media_file).write_bytes((ROOT/media_file).read_bytes())
    (webout/"espn-portraits.json").write_text(json.dumps(media,ensure_ascii=False,separators=(",",":"))+"\n")
    (webout/"nba-live.js").write_bytes((ROOT/"nba-live.js").read_bytes())
    ledger_template=(ROOT/"ai-paper.html").read_text()
    (webout/"ai-paper.html").write_text(ledger_template)
    (webout/"challenger-props.html").write_text(ledger_template.replace('data-paper-lane="ai"', 'data-paper-lane="challenger-props"')
        .replace("PULSE | AI Paper","PULSE | Challenger Props").replace("<h1>AI Paper</h1>","<h1>Challenger Props</h1>")
        .replace("DraftKings game markets and player props. Simulated picks only.",
                 "Experimental DraftKings player props. Simulated picks only. Separate from AI Paper and the original game Challenger.")
        .replace("Prices are locked at paper selection time. Missing information is reported; it doesn't stop a selection. No real wagers are placed.",
                 "One paper entry per player, market, and matchup. No minimum edge or pick cap. No actual wagers. This research lane does not use the frozen alternates or change the validation gate."))
    for paper in sorted((ROOT/"ai-paper").glob("????-??-??.json")):
        (webout/"ai-paper").mkdir(exist_ok=True)
        (webout/"ai-paper"/paper.name).write_bytes(paper.read_bytes())
    if public:
        for path in sorted((ROOT/"alternate-forecasts").glob("????-??-??.json")):
            try:
                packet=public_day(read(path,{}),path.stem,now)
                if packet:
                    q=webout/"alternate-forecasts"/path.name
                    q.parent.mkdir(exist_ok=True)
                    q.write_text(json.dumps(packet,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")
            except (ValueError,TypeError,AttributeError,KeyError):
                print("Skipped invalid alternate display file:",path.name)
    live_days={}
    for g in data["games"]:
        if abs((today-date.fromisoformat(g["date"])).days)>7:continue
        keys=("id","espn_id","home","away","start","state","hp","ap","date","lines","props","alternate_book_props","has_open_close")
        live={k:g[k] for k in keys if k in g}
        live["published_paper"]=(g.get("model_report") or {}).get("paper") or []
        live_days.setdefault(g["date"],{})[g["id"]]=live
    for day,m in live_days.items():
        q=webout/"live-lines"/(day+".json");q.parent.mkdir(parents=True,exist_ok=True)
        q.write_text(json.dumps(m,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")
    (webout/".nojekyll").touch()
    print(json.dumps(dict(games=len(data["games"]),weeks=len({r["week"] for r in data["games"]}),draftkings_props=sum(r["coverage"]["dk_prop_count"] for r in data["games"]),covered_dk_games=sum(bool(r["props"]) for r in data["games"]),sources=stamp_stats)))
    return data

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--out",type=Path,default=Path("out"));ap.add_argument("--db",type=Path,default=Path("tracking"))
    ap.add_argument("--site",type=Path,default=Path("site_build"));ap.add_argument("--state",type=Path,default=Path("tracking/web_state"))
    ap.add_argument("--fixtures",type=Path);ap.add_argument("--source-fixtures",type=Path);ap.add_argument("--at")
    ap.add_argument("--public",action="store_true",help="Use public feeds and previously approved model outputs. Does not publish or change visibility.")
    a=ap.parse_args()
    if a.at and not (a.fixtures and a.source_fixtures):ap.error("--at requires both fixture inputs")
    run(a.out,a.db,a.site,a.state,stamp(a.at) if a.at else datetime.now(timezone.utc),a.fixtures,a.public,a.source_fixtures)
