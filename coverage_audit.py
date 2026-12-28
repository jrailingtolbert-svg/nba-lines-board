"""Read the free PULSE archive and audit eligibility; no writes to source or wagers."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.request import urlopen
from urllib.error import HTTPError
from zoneinfo import ZoneInfo
from collections import defaultdict,Counter
from math import isfinite
import argparse,json,re,unicodedata,hashlib
from pregame_guard import guarded,phase_ok,dt
from prop_quote import prop_quote
ROOT="https://raw.githubusercontent.com/jrailingtolbert-svg/nba-lines-board/main/state/"
MARKETS={"Points","Rebounds","Assists","Threes","3-Pointers Made","Steals","Blocks","Turnovers",
         "Pts + Reb","Pts + Ast","Reb + Ast","Pts + Reb + Ast","PRA",
         "Points + Rebounds","Points + Assists","Rebounds + Assists","Blocks + Steals"}
OK={x.casefold() for x in MARKETS}
def norm(x):return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',x).encode('ascii','ignore').decode().casefold())
def get_raw(p,limit=16*1024*1024):
 try:
  with urlopen(ROOT+p,timeout=40) as r:raw=r.read(limit+1)
  if len(raw)>limit:raise ValueError(f"Archive exceeds read limit: {p}")
  return raw
 except HTTPError as e:
  if e.code==404:return b"{}"
  raise
def get(p):return json.loads(get_raw(p))
def market_history(ds):
 manifest=get("market_history_manifest.json")
 if not manifest:return json.loads(get_raw("market_history.json",100*1024*1024))
 if manifest.get("format")!="pulse-market-history-v1":raise ValueError("Unknown market history format")
 out={}
 for day in ds:
  info=manifest["shards"].get(day)
  if info is None:continue
  raw=get_raw(f"market_history/{day}.json",90*1024*1024)
  if len(raw)!=info["bytes"] or hashlib.sha256(raw).hexdigest()!=info["sha256"]:
   raise ValueError(f"Market history shard integrity error: {day}")
  shard=json.loads(raw)
  if len(shard)!=info["events"] or sum(map(len,shard.values()))!=info["rows"] or any(not k.startswith(day+":") for k in shard):
   raise ValueError(f"Market history shard count/date error: {day}")
  out.update(shard)
 return out
def am(x):return type(x) in (int,float) and isfinite(x) and abs(x)>=100
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--first',default='2026-12-05');ap.add_argument('--last',default=datetime.now(ZoneInfo('America/New_York')).date().isoformat());a=ap.parse_args()
 first,last=map(date.fromisoformat,(a.first,a.last))
 if (last-first).days not in range(0,101):raise ValueError("Date range must be 1 to 101 days")
 ds=[str(first+timedelta(days=i)) for i in range((last-first).days+1)]
 with ThreadPoolExecutor(max_workers=5) as ex:
  s=ex.submit(get,"schedule.json"); m=ex.submit(market_history,ds); live=ex.submit(get,"dk_total_capture.json"); fs={d:ex.submit(get,f"dk_prop_history/{d}.json") for d in ds}
  schedule,markets=s.result(),m.result(); live_totals=live.result();snapshots={d:x.result() for d,x in fs.items()}
 diagnostics=Counter();total_events=set();timed_first=set();official_open=set()
 for e,rows in markets.items():
  g=schedule.get(e,{})
  if not ds[0]<=e[:10]<=ds[-1] or g.get('cancelled'):continue
  for r in rows:
   if r.get('book')!='draftkings' or r.get('market')!='totals' or len(r.get('sides',[]))!=2:continue
   sides={x['side']:x for x in r['sides']}
   if set(sides)!={'over','under'} or sides['over'].get('line')!=sides['under'].get('line') or not all(am(v.get('american')) for v in sides.values()):continue
   tip=g.get('start') or r.get('start')
   if not tip or not phase_ok(r):continue
   try:
    if dt(r['quote'])>=dt(tip):continue
   except (ValueError,TypeError,KeyError):continue
   total_events.add(e)
   if guarded(r.get('quote'),r.get('observed_at'),r.get('observed_at'),tip,trusted_pregame=r.get('phase')=='prematch'):
    timed_first.add(e)
    if r.get('book_open_verified') is True and r.get('published_open_at')==r.get('quote'):official_open.add(e)
 all_props={}; main_props={};new_mains={};new_all={};coverage_by_date={}
 for day,date_rows in snapshots.items():
  for e,snaps in date_rows.items():
   g=schedule.get(e,{})
   if g.get('cancelled'):continue
   for snap in snaps:
    if snap.get('book')!='draftkings' or snap.get('record_type')!='PREGAME_CAPTURE' or not phase_ok(snap):continue
    tip=g.get('start') or snap.get('start')
    for q in snap['rows']:
     if not phase_ok(q):continue
     k=q.get('market','').casefold();line=q.get('line');p=q.get('prices',{})
     if k not in OK or type(line) not in (int,float) or not isfinite(line):continue
     pair=prop_quote(p)
     if not pair["is_two_way"] or q.get("is_two_way") is False:
      diagnostics["excluded_one_way_prop_rows" if pair["prices"] else "excluded_unpriced_prop_rows"]+=1
      continue
     if not guarded(q.get('quote') or snap.get('quote'),snap.get('seen'),snap.get('seen'),tip,trusted_pregame=True):
      diagnostics["missing_or_late_evidence_rows"]+=1;continue
     id=(e,q['team'],norm(q['player']),k,float(line))
     all_props[id]=True
     if day>='2026-12-07':new_all[id]=True
     if q.get('is_main_line') is not True or q.get('line_type_source')!='provider_market_key':
      diagnostics["no_explicit_trusted_main_label_rows"]+=1;continue
     stamp=q.get('quote_time_utc'); observed=q.get('observed_at_utc')
     if (q.get('quote_time_kind')!='provider_market_last_update' or
         not guarded(stamp,observed,observed,tip,snap.get('start'),trusted_pregame=snap.get('phase')=='prematch')):
      diagnostics["missing_strict_main_timestamp_rows"]+=1;continue
     main_props[id]=True
     if day>='2026-12-07':new_mains[id]=True
  count=lambda dct:len([r for r in dct if r[0].startswith(day+':')])
  day_total=[v for e,v in live_totals.items() if e.startswith(day+':')]
  coverage_by_date[day]={'paired_thresholds':count(all_props),'verified_main_thresholds':count(main_props),
                         'first_morning_totals':sum('first_morning' in v for v in day_total),
                         'near_close_totals':sum(v.get('near_close',{}).get('is_closer') is True for v in day_total),
                         'missed_near_close_totals':sum(v.get('near_close_status')=='missed' for v in day_total)}
 summary=dict(first=str(first),last=str(last),valid_game_total_any_archive=len(total_events),timestamped_first_observed_totals=len(timed_first),verified_book_open_totals=len(official_open),
  paired_props=len(all_props),paired_prop_games=len({x[0] for x in all_props}),verified_main_props=len(main_props),post_freeze_paired_props=len(new_all),
  post_freeze_verified_main_props=len(new_mains),post_freeze_verified_main_games=len({x[0] for x in new_mains}),
  post_freeze_completed_main_thresholds_upper_bound=sum(schedule.get(x[0],{}).get('final') is True for x in new_mains),
  coverage_by_date=coverage_by_date,diag=dict(diagnostics))
 print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
