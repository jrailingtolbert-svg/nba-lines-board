"""Display-only NFL venue, roof, and kickoff conditions. Stdlib only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import argparse,csv,json,math,re,time
from pathlib import Path
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo
ET=ZoneInfo('America/New_York')
NFLVERSE='https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv'
ESPN='https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event='
DIRECTORY='https://media.nfl.com/news-and-releases/international/nfl-unveils-2026-international-games-schedule'
CATALOG={
'ATL97':('Atlanta','GA'),'BAL00':('Baltimore','MD'),'BOS00':('Foxborough','MA'),'BUF00':('Orchard Park','NY'),'CAR00':('Charlotte','NC'),'CHI98':('Chicago','IL'),'CIN00':('Cincinnati','OH'),'CLE00':('Cleveland','OH'),'DAL00':('Arlington','TX'),'DEN00':('Denver','CO'),'DET00':('Detroit','MI'),'GNB00':('Green Bay','WI'),'HOU00':('Houston','TX'),'IND00':('Indianapolis','IN'),'JAX00':('Jacksonville','FL'),'KAN00':('Kansas City','MO'),'LAX01':('Inglewood','CA'),'MIA00':('Miami Gardens','FL'),'MIN01':('Minneapolis','MN'),'NAS00':('Nashville','TN'),'NOR00':('New Orleans','LA'),'NYC01':('East Rutherford','NJ'),'PHI00':('Philadelphia','PA'),'PHO00':('Glendale','AZ'),'PIT00':('Pittsburgh','PA'),'SEA00':('Seattle','WA'),'SFO01':('Santa Clara','CA'),'TAM00':('Tampa','FL'),'VEG00':('Paradise','NV'),'WAS00':('Landover','MD')}
INTL={'Tottenham Hotspur Stadium':('London',None,'United Kingdom'),'Wembley Stadium':('London',None,'United Kingdom'),'Bernabeu':('Madrid',None,'Spain'),'Melbourne Cricket Ground':('Melbourne','VIC','Australia'),'Estadio Banorte':('Mexico City',None,'Mexico'),'FC Bayern Munich Stadium':('Munich','Bavaria','Germany'),'Stade de France':('Saint-Denis','Île-de-France','France'),'Maracana Stadium':('Rio de Janeiro','RJ','Brazil')}
ROOF={'dome':('fixed_indoor','closed'),'outdoors':('open_air','outdoors'),'open':('retractable','open'),'closed':('retractable','closed'),'retractable':('retractable','unknown')}
# Future schedule may list a nominal open/closed for retractable venues. Do not present it as confirmed.
RETRACTABLE={'ATL97','DAL00','HOU00','IND00','PHO00','MAD01'}
FIXED={'DET00','LAX01','MIN01','NOR00','VEG00'}
ARCHIVED_PBP='https://github.com/nflverse/nflverse-data/releases/tag/pbp'
VENUE_ROOF={
    'Melbourne Cricket Ground':'https://media.49ers.1rmg.com/wp-content/uploads/2026/04/15131623/San-Francisco-49ers-vs.-Miami-Dolphins-Week-2-Release.pdf#page=172',
    'Stade de France':'https://www.stadefrance.com/en/stadium/our-history',
    'FC Bayern Munich Stadium':'https://allianz-arena.com/binaries/content/assets/downloads/allianz-arena/events/logenkunden-portal/allgemeine-informationen/deutsch/logen-saisoninformation?v=1639392338596#page=50',
}
ALIASES={'WSH':'WAS','JAC':'JAX','LAR':'LA','LV':'LV'}
def iso(x):return x.astimezone(UTC).isoformat().replace('+00:00','Z') if x else None
def ts(x):
    try:
        v=datetime.fromisoformat(x.replace('Z','+00:00'))
        return v if v.tzinfo is not None else None
    except (ValueError,AttributeError):return None
def tip(r):
    try:return datetime.fromisoformat(r['gameday']+'T'+r['gametime']).replace(tzinfo=ET).astimezone(UTC)
    except (ValueError,KeyError):return None
def num(v):
    try:
        v=float(v)
        return v if math.isfinite(v) else None
    except (TypeError,ValueError):return None
def canonical(x):return ALIASES.get(x,x)
def match_event(r,ev):
    h=ev.get('header') or {}
    k=tip(r)
    for c in h.get('competitions',[]):
        teams={v.get('homeAway'):canonical(v.get('team',{}).get('abbreviation')) for v in c.get('competitors',[])}
        if (str(c.get('id'))==r['espn'] and ts(c.get('date'))==k and k and teams=={'home':canonical(r['home_team']),'away':canonical(r['away_team'])}):
            return ev.get('gameInfo') or {}
    return {}
def request(r):
    if not re.fullmatch(r'\d+',r.get('espn','')):return {}
    for delay in (0,1):
        if delay:time.sleep(delay)
        try:
            with urlopen(Request(ESPN+r['espn'],headers={'User-Agent':'PULSE venue-metadata/1.0 (public NFL schedule display)','Accept':'application/json'}),timeout=8) as h:
                return match_event(r,json.load(h))
        except (OSError,ValueError):pass
    return {}
def parse_report(s):
    if not s or not isinstance(s,str):return {}
    t=re.search(r'Temp:\s*(-?\d+(?:\.\d+)?)\s*°?\s*F\b',s,re.I)
    w=re.search(r'Wind:\s+[^,]*?(\d+(?:\.\d+)?)\s*mph\b',s,re.I)
    c=s.split('Temp:',1)[0].strip(' ,:-') if 'Temp:' in s else None
    a,b=(num(g.group(1)) if g else None for g in (t,w))
    if a is None and b is None:return {}
    return dict(temperature_f=a,wind_speed_mph=b,condition=c or None)
def record(r,asof,event=None,prior=None,archive=None):
    k=tip(r)
    completed=bool(r.get('home_score') and r.get('away_score'))
    upcoming=k is not None and k>asof and not completed
    stad=r.get('stadium') or None
    sid=r.get('stadium_id')
    report=r.get('roof','').lower()
    rt,rs=ROOF.get(report,('unknown','unknown'))
    if sid in RETRACTABLE:
        rt='retractable';rs=(rs if completed and rs in ('open','closed') else 'unknown')
    elif sid in FIXED:
        rt,rs='fixed_indoor','closed'
    elif upcoming and rt=='retractable':rs='unknown'
    roof_source=VENUE_ROOF.get(stad,NFLVERSE)
    if stad in VENUE_ROOF:rt,rs='open_air','outdoors'
    loc=INTL.get(stad)
    place_source=DIRECTORY if loc else None
    if not loc and sid in CATALOG and r.get('location','').lower()!='neutral':
        loc=(*CATALOG[sid],'USA')
        place_source='2026 stadium-locality registry'
    event=event or {}
    venue=event.get('venue') or {}
    address=venue.get('address') or {}
    espnurl=ESPN+r.get('espn','') if event else None
    if address.get('city'):
        loc=(address['city'],address.get('state') or None,address.get('country') or None);place_source=espnurl
    weather={'kind':'unavailable','temperature_f':None,'wind_speed_mph':None,'wind_gust_mph':None,'condition':None,'precipitation_probability':None,'valid_at_utc':None,'issued_at_utc':None,'observed_at_utc':None,'source':None}
    if rt=='fixed_indoor' or rs=='closed':weather['kind']='indoors'
    elif completed:
        game_weather=parse_report(archive)
        a,b=num(r.get('temp')),num(r.get('wind'))
        if (a is not None or b is not None) and report in ('outdoors','open'):
            weather.update(kind='reported_game_conditions',temperature_f=a,wind_speed_mph=b,source=NFLVERSE)
        if game_weather and rs in ('outdoors','open'):
            weather.update(kind='reported_game_conditions',temperature_f=a if a is not None else game_weather['temperature_f'],wind_speed_mph=b if b is not None else game_weather['wind_speed_mph'],condition=game_weather['condition'],source=ARCHIVED_PBP)
        elif prior and prior.get('kickoff_utc')==iso(k) and (prior.get('weather') or {}).get('kind')=='reported_game_conditions':
            pw=prior['weather']
            weather={key:(value if value is not None else pw.get(key)) for key,value in weather.items()}
            weather.update(kind='reported_game_conditions',source=pw.get('source') or weather.get('source'))
    elif upcoming:
        w=event.get('weather') or {}
        tf,gust,precip=(num(w.get(n)) for n in ('temperature','gust','precipitation'))
        if tf is not None and -80<=tf<=150 and (k-asof)<=timedelta(days=7):
            weather.update(kind='kickoff_forecast',temperature_f=tf,wind_gust_mph=gust if gust is not None and 0<=gust<=175 else None,precipitation_probability=precip if precip is not None and 0<=precip<=100 else None,valid_at_utc=iso(k),observed_at_utc=iso(asof),source=espnurl)
        elif prior:
            pw=prior.get('weather') or {}
            fetched=ts(pw.get('observed_at_utc'))
            if pw.get('kind')=='kickoff_forecast' and ts(pw.get('valid_at_utc'))==k and fetched is not None and timedelta(0)<=asof-fetched<=timedelta(hours=6):
                weather=pw.copy()
    return dict(kickoff_utc=iso(k),stadium=stad or venue.get('fullName'),city=(loc or [None]*3)[0],region=(loc or [None]*3)[1],country=(loc or [None]*3)[2],venue_source=place_source,roof_type=rt,roof_status=rs,roof_source=roof_source,roof_schedule_raw=report or None,neutral_site=r.get('location','').lower()=='neutral',weather=weather)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--schedule',type=Path,required=True);ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--historical-pbp',type=Path);ap.add_argument('--season',type=int,default=2026);ap.add_argument('--asof',type=ts);ap.add_argument('--offline',action='store_true')
    args=ap.parse_args(); asof=args.asof or datetime.now(UTC)
    with args.schedule.open() as f: rows=[r for r in csv.DictReader(f) if int(r['season'])==args.season]
    prior={}
    if args.out.exists():
        try:prior=json.loads(args.out.read_text()).get('games',{})
        except ValueError:pass
    current=[r for r in rows if tip(r) is not None and asof<tip(r)<=asof+timedelta(days=7) and not(r.get('home_score') and r.get('away_score'))]
    ev={}
    if not args.offline:
        with ThreadPoolExecutor(max_workers=8) as ex:
            ev={r['game_id']:z for r,z in zip(current,ex.map(request,current))}
    archive={}
    if args.historical_pbp:
        import pyarrow.parquet as pq
        for b in pq.ParquetFile(args.historical_pbp).iter_batches(columns=['game_id','weather']):
            for x in b.to_pylist():
                if x['weather'] and x['game_id'] not in archive:archive[x['game_id']]=x['weather']
    data={r['game_id']:record(r,asof,ev.get(r['game_id']),prior.get(r['game_id']),archive.get(r['game_id'])) for r in rows}
    tmp=args.out.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(version='nfl-venue-display-1',asof_utc=iso(asof),season=args.season,games=data),ensure_ascii=False,indent=1)+'\n')
    tmp.replace(args.out)
    from collections import Counter
    print(len(data),'games,',sum(bool(x['city']) for x in data.values()),'localities,',dict(Counter(x['weather']['kind'] for x in data.values())))
if __name__=='__main__':main()
