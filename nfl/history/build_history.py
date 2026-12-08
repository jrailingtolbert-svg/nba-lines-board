"""Build NFL-only display data. Run from this directory; no credentials required."""
import argparse,csv,json,re
from collections import defaultdict
from datetime import datetime,timezone,timedelta
from pathlib import Path
from urllib.request import urlopen, Request
from zoneinfo import ZoneInfo
TZ=ZoneInfo('America/New_York')
GAMES='https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv'
PLAYERS='https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{}.csv'
RELAY='https://raw.githubusercontent.com/kevbowl/odds-fetcher/main/odds/nfl.json'
CODES=dict(zip('ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LA LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS'.split(),'Cardinals Falcons Ravens Bills Panthers Bears Bengals Browns Cowboys Broncos Lions Packers Texans Colts Jaguars Chiefs Chargers Rams Raiders Dolphins Vikings Patriots Saints Giants Jets Eagles Steelers Seahawks 49ers Buccaneers Titans Commanders'.split()))
NAMES={v.casefold():k for k,v in CODES.items()}
def stamp(s):
 x=datetime.fromisoformat(s.replace('Z','+00:00'))
 if x.tzinfo is None:raise ValueError("missing timezone")
 return x.astimezone(timezone.utc)
def iso(t):return t.isoformat().replace('+00:00','Z')
def num(x):
 try:
  v=float(x)
  if not __import__('math').isfinite(v):return None
  return int(v) if v.is_integer() else v
 except (ValueError,TypeError):return None
def dl(path,url,refresh=False):
 if refresh or not path.exists():
  with urlopen(Request(url,headers={'User-Agent':'PULSE NFL public data'}),timeout=55) as x:
   v=x.read(45_000_001)
  if len(v)>45_000_000:raise ValueError('source too large')
  p=path.with_suffix('.tmp');p.write_bytes(v);p.replace(path)
 return path
def csvrows(p):
 with p.open(newline='',encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def load_games(p):
 out=[]
 for r in csvrows(p):
  kickoff=None
  if r['gametime']:
   kickoff=iso(datetime.fromisoformat(r['gameday']+'T'+r['gametime']).replace(tzinfo=TZ).astimezone(timezone.utc))
  a,h=num(r['away_score']),num(r['home_score'])
  out.append(dict(id=r['game_id'],season=int(r['season']),week=int(r['week']),type=r['game_type'],date=r['gameday'],kickoff=kickoff,home=r['home_team'],away=r['away_team'],home_score=h,away_score=a,
    status='final' if a is not None and h is not None else 'scheduled',neutral=r['location']=='Neutral',roof=r['roof'] or None, stadium=r['stadium'] or None,home_rest=num(r['home_rest']),away_rest=num(r['away_rest'])))
 return out
def wl(games,team):
 result=[('T' if r['home_score']==r['away_score'] else 'W' if (r['home_score']>r['away_score'])==(r['home']==team) else 'L') for r in games]
 return dict(wins=result.count('W'),losses=result.count('L'),ties=result.count('T'))
def team_data(games,season):
 out={}
 for ab,name in CODES.items():
  g=[r for r in games if r['season']==season and r['type']=='REG' and r['status']=='final' and ab in (r['home'],r['away'])]
  g.sort(key=lambda r:r['kickoff'] or r['date'],reverse=True)
  out[ab]=dict(team=ab,name=name,**wl(g,ab),last5=wl(g[:5],ab),home=wl([r for r in g if r['home']==ab and not r['neutral']],ab),away=wl([r for r in g if r['away']==ab and not r['neutral']],ab), recent=g[:5])
 return out
FIELDS='passing_yards passing_tds attempts completions passing_interceptions rushing_yards rushing_tds receiving_yards receiving_tds receptions targets carries'.split()
def load_players(p):
 for r in csvrows(p):
  if r['position'] not in {'QB','RB','FB','WR','TE'} or not r['player_id']:continue
  yield dict(id=r['player_id'],name=r['player_display_name'] or r['player_name'],team=r['team'],week=int(r['week']),season=int(r['season']),position=r['position'],event_id=r['game_id'],**{k:num(r.get(k)) for k in FIELDS})
def relay_quotes(data,games,observed):
 gm=defaultdict(list)
 for g in games:
  if g['kickoff'] and g['status']=='scheduled':gm[(g['home'],g['away'])].append(g)
 out=[]
 for q in data:
  try:
   tip=stamp(q['commence_time'])
   h=NAMES[q['home_team'].split()[-1].casefold()];a=NAMES[q['away_team'].split()[-1].casefold()]
  except (ValueError,KeyError,TypeError):continue
  valid=[g for g in gm[(h,a)] if abs(stamp(g['kickoff'])-tip)<=timedelta(minutes=20)]
  if len(valid)!=1:continue
  g=valid[0];cutoff=min(tip,stamp(g['kickoff']))
  if observed>=cutoff:continue
  for b in q['bookmakers']:
   book=b['key']
   if book not in {'draftkings','circasports','pinnacle'}:continue
   for m in b['markets']:
    if m['key'] not in {'h2h','spreads','totals'}:continue
    try:t=stamp(m.get('last_update') or b['last_update'])
    except (ValueError,KeyError,TypeError):continue
    if not t<=observed<cutoff or observed-t>timedelta(hours=12):continue
    sides=[]
    for o in m['outcomes']:
     name=o['name']
     side=name.lower() if m['key']=='totals' else NAMES.get(name.split()[-1].casefold())
     price=num(o.get('price'));line=num(o.get('point'))
     if side is not None and price is not None and abs(price)>=100 and (m['key']=='h2h' or line is not None):
      sides.append(dict(side=side,price=price,line=line))
    expected={'over','under'} if m['key']=='totals' else {h,a}
    if len(sides)!=2 or {s['side'] for s in sides}!=expected:continue
    l,r=[x['line'] for x in sides]
    if m['key']=='totals' and l!=r or m['key']=='spreads' and l!=-r:continue
    for s in sides:
     out.append(dict(event_id=g['id'],book=book,market=m['key'],**s,quote_at=iso(t),observed_at=iso(observed),phase='pregame',source=RELAY))
 return out

PROP_FIELDS={'player_pass_yds':'passing_yards','player_pass_tds':'passing_tds','player_pass_attempts':'attempts',
 'player_pass_completions':'completions','player_pass_interceptions':'passing_interceptions','player_rush_yds':'rushing_yards',
 'player_rush_attempts':'carries','player_rush_tds':'rushing_tds','player_reception_yds':'receiving_yards',
 'player_receptions':'receptions','player_reception_tds':'receiving_tds'}
def verified_props(rows,games,players,asof):
 """Accept independently sourced exact two-way pregame props; do not infer book/phase/line."""
 gs={g['id']:g for g in games}
 ps={(r['event_id'],r['id']):r for r in players}
 valid={}
 for row in rows:
  try:
   event,book,market,pid=[row[k] for k in ('event_id','book','market','player_id')]
   if book not in {'draftkings','pinnacle','circa','circasports','bookmaker'} or market not in PROP_FIELDS or row['phase']!='pregame':continue
   g=gs[event];tip=stamp(g['kickoff']);q=stamp(row['quote_at']);seen=stamp(row['observed_at'])
   if not q<=seen<=asof or not seen<tip:continue
   line,o,u=[num(row[k]) for k in ('line','over','under')]
   if None in (line,o,u) or line<0 or min(abs(o),abs(u))<100:continue
   src=row['source']
   if not isinstance(src,str) or not src.startswith('https://'):continue
   p=ps.get((event,pid))
   if p is not None and p['team'] not in (g['home'],g['away']):continue
   player=(p or {}).get('name') or row['player']
   if not isinstance(player,str) or not player.strip():continue
   actual=(p or {}).get(PROP_FIELDS[market]) if g['status']=='final' else None
   key=(event,book,market,pid,line,q,seen)
   result=None if actual is None else 'push' if actual==line else 'over' if actual>line else 'under'
   valid[key]=dict(event_id=event, player=player, player_id=pid, market=market, line=line, over=o, under=u,
     book=book, quote_at=iso(q), observed_at=iso(seen), phase='pregame',source=src,actual=actual,result=result)
  except (TypeError,KeyError,ValueError,AttributeError):continue
 return list(valid.values())

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--refresh',action='store_true');ap.add_argument('--cache',default='.cache');ap.add_argument('--output',default='data.json');ap.add_argument('--season',type=int,default=2026);ap.add_argument('--prop-archive',type=Path);args=ap.parse_args()
 cache=Path(args.cache);cache.mkdir(parents=True,exist_ok=True)
 start=datetime.now(timezone.utc)
 gs=load_games(dl(cache/'games.csv',GAMES,args.refresh))
 pl=[]
 for y in [args.season-1,args.season]:pl.extend(load_players(dl(cache/f'players{y}.csv',PLAYERS.format(y),args.refresh)))
 # A cached download retains the observation time it was originally saved, never the current build time.
 rq=dl(cache/'nfl.json',RELAY,args.refresh);seen=datetime.fromtimestamp(rq.stat().st_mtime,timezone.utc)
 quotes=relay_quotes(json.loads(rq.read_text()),gs,seen)
 props=verified_props(json.loads(args.prop_archive.read_text()),gs,pl,datetime.now(timezone.utc)) if args.prop_archive else []
 data=dict(game_history=gs,teams=team_data(gs,args.season),players=pl,props=props,market_quotes=quotes,
   coverage=dict(updated_at=iso(start),game_archive_from=min(r['season'] for r in gs),game_archive_rows=len(gs),game_display_rows=len(gs),
   player_rows=len(pl),player_stats_from=args.season-1,player_stats_to=args.season,player_last_week=max((r['week'] for r in pl if r['season']==args.season),default=None),
   market_quote_rows=len(quotes),market_quote_games=len({r['event_id'] for r in quotes}),market_books=sorted({r['book'] for r in quotes}),
   props_rows=len(props),props_status='Verified exact pregame quotes' if props else 'No verified prop odds archive ingested',sharp_close_status='Live Circa snapshots are reference only, not closing quotes.',
   sources={'schedule':GAMES,'player_stats':[PLAYERS.format(y) for y in [args.season-1,args.season]],'market_relay':RELAY}))
 Path(args.output).write_text(json.dumps(data,separators=(',',':'),allow_nan=False)+'\n')
 print(json.dumps(data['coverage'],indent=2))
if __name__=='__main__':main()
