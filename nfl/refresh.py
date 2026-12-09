"""Refresh NFL-only public snapshots. Nothing touches the NBA state directory."""
from pathlib import Path
import shutil
from datetime import datetime, timezone
import argparse, base64, gzip, json, os, subprocess, sys
from pack_snapshots import pack

ROOT = Path(__file__).resolve().parent
def run(path, *args):
    subprocess.run([sys.executable, str(ROOT/path), *map(str,args)], check=True, cwd=ROOT)

def merge_observations(old, new):
    # Preserve observed market movements (including settlement history), not duplicate polls.
    games={x['id']: x for x in new['game_history']}
    out={}
    for x in [*(old.get('market_quotes') or []),*new['market_quotes']]:
        g=games.get(x['event_id'])
        if not g:
            continue
        try:
            utc=lambda s:datetime.fromisoformat(s.replace('Z','+00:00'))
            if not utc(x['quote_at'])<=utc(x['observed_at'])<utc(g['kickoff']):
                continue
        except (TypeError,ValueError,KeyError,AttributeError):
            continue
        if x.get('phase')!='pregame':
            continue
        key=tuple(x.get(k) for k in ('event_id','book','market','side','line','price','quote_at'))
        out.setdefault(key,x)
    new['market_quotes']=sorted(out.values(),key=lambda x:(x['event_id'],x['quote_at'],x['book'],x['market'],x['side']))
    new['coverage']['archived_market_quote_rows']=len(new['market_quotes'])
    return new

def read_snapshot(k):
    return json.loads(gzip.decompress(base64.b64decode((ROOT/'snapshots'/f'{k}.json.gz.b64').read_bytes())))
def retain_pregame_history(old, new, now):
    """Keep the previously published estimate after kickoff; never backfill it."""
    as_map=lambda x: {g['id']:g for g in x['games']} if isinstance(x['games'],list) else x['games']
    fresh=as_map(new).copy()
    for key,g in as_map(old).items():
        try:
            dt=lambda s:datetime.fromisoformat(s.replace('Z','+00:00'))
            old_tip=dt(g['kickoff_utc'])
            new_tip=dt(fresh[key]['kickoff_utc']) if key in fresh else old_tip
            asof=g.get('snapshot_asof_utc') or old['asof_utc']
            if dt(asof)<min(old_tip,new_tip)<=now:
                fresh[key]={**g,'snapshot_asof_utc':asof}
        except (TypeError,KeyError,ValueError,AttributeError):
            continue
    new['games']=list(fresh.values()) if isinstance(new['games'],list) else fresh
    return new

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--cache',required=True,type=Path)
    a=p.parse_args()
    cache=a.cache.resolve();cache.mkdir(parents=True,exist_ok=True)
    outputs={k:cache/f'{k}.json' for k in ('history','model','props','sim')}
    injuries=ROOT/'injury_status.json'
    injury_args=('--injuries',injuries) if injuries.is_file() else ()
    run('model/nfl_epa.py','--fetch','--cache',cache/'model','--out',outputs['model'],'--replay',cache/'replay.json',*injury_args)
    m=json.loads(outputs['model'].read_text())
    run('history/build_history.py','--refresh','--cache',cache/'history','--season',m['season'],'--output',outputs['history'])
    raw=json.loads(outputs['history'].read_text())
    history=merge_observations(read_snapshot('history'),raw)
    outputs['history'].write_text(json.dumps(history))
    # Display-only: refresh venue and kickoff weather independently of forecasts.
    venue_snapshot=ROOT/'snapshots'/'venue-weather.json.gz.b64'
    venue=cache/'venue-weather.json'
    try:
        if venue_snapshot.is_file():
            venue.write_bytes(gzip.decompress(base64.b64decode(venue_snapshot.read_bytes())))
        venue_script=ROOT/'history'/'venue_weather.py'
        subprocess.run([sys.executable,str(venue_script),'--schedule',str(cache/'history'/'games.csv'),
                        '--out',str(venue),'--season',str(m['season'])],check=True,cwd=ROOT,timeout=85)
        parsed=json.loads(venue.read_text())
        if not isinstance(parsed.get('games'),dict) or not parsed['games']:
            raise ValueError('empty NFL venue feed')
        venue_snapshot.write_bytes(base64.b64encode(gzip.compress(venue.read_bytes(),mtime=0))+b'\n')
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        print(f'Venue/weather refresh unavailable; retaining published archive: {exc}',file=sys.stderr)

    # Preserve sharp quote validation as opt-in and do not substitute game prices for props.
    players=sorted((cache/'history').glob('players*.csv'))
    run('props/nfl_props.py','--games',cache/'history'/'games.csv','--players',*players,
        '--season',m['season'],'--week',m['week'],'--receiving-history','--output',outputs['props'])
    # Reuse one verified forecast; Snap sees baseline Ridge and exposes a separate total only.
    weather=ROOT/'model'/'weather_totals_live.py'
    model_wx=cache/'model-with-wind.json'
    wx_manifest=cache/'verified-kickoff-weather.json'
    weather_args=()
    if weather.is_file():
        try:
            subprocess.run([sys.executable,str(weather),'--model',str(outputs['model']),
                            '--schedule',str(cache/'model'/'games.csv'),'--fetch',
                            '--save-manifest',str(wx_manifest),'--out',str(model_wx)],
                           check=True,cwd=ROOT,timeout=90)
            if wx_manifest.is_file() and model_wx.is_file():
                weather_args=('--weather',wx_manifest,'--weather-venues',ROOT/'model'/'weather_venues.json')
        except (OSError,subprocess.SubprocessError) as exc:
            print(f'Kickoff weather unavailable; keeping baseline forecasts: {exc}',file=sys.stderr)
    run('sim/engine.py','--cache',cache/'model','--model',outputs['model'],'--replay',cache/'replay.json',
        '--history',outputs['history'],'--out',outputs['sim'],'--draws',10000,'--holdout-games',12,*injury_args,*weather_args)
    if weather_args:
        model_wx.replace(outputs['model'])
    for k in ('props','sim'):
        x=json.loads(outputs[k].read_text())
        if (x['season'],x['week'])!=(m['season'],m['week']):
            raise ValueError(f'{k} snapshot does not match team forecast slate')
    now=datetime.now(timezone.utc)
    for k in ('model','props','sim'):
        doc=json.loads(outputs[k].read_text())
        doc=retain_pregame_history(read_snapshot(k),doc,now)
        outputs[k].write_text(json.dumps(doc))
    pack(outputs,ROOT/'snapshots')

    # A display feed failure must not block the archive/forecast refresh.
    profiles=cache/'profile-output'
    try:
        subprocess.run([sys.executable,str(ROOT/'build_team_player_data.py'),
                        '--fetch-rosters',str(cache/'profile-rosters'),'--season',str(m['season']),
                        '--stats',*map(str,players),'--history',str(outputs['history']),
                        '--out',str(profiles)],check=True,cwd=ROOT,timeout=85)
        names=('nfl-rosters.json.gz.b64','nfl-profile-stats.json.gz.b64')
        for name in names:
            with (profiles/name).open('rb') as f:
                if not f.read(1):
                    raise ValueError(f'Empty profile archive: {name}')
        for name in names:
            shutil.copyfile(profiles/name,ROOT/'snapshots'/name)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        print(f'Profile archive refresh unavailable; retaining published profiles: {exc}',file=sys.stderr)

if __name__=='__main__':
    main()
