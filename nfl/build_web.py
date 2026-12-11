"""Publish the isolated NFL static board into an existing PULSE Pages artifact."""
import argparse
import base64
import gzip
import json
from pathlib import Path
import re
import shutil

from collect_quotes import exact_pairs, stamp

def build(site, root):
    source = root.parent / 'index.template.html'
    nba = source.read_text(encoding='utf-8')
    styles = re.findall(r'<style[^>]*>(.*?)</style>', nba, re.S)
    shared = next((css for css in styles if '--sunset:' in css and '.mobile-nav-action' in css and '.slate-team' in css), None)
    if shared is None:
        raise ValueError('PULSE shared NBA stylesheet not found')
    scene_start = nba.index(' <div class="sunset-scene"')
    scene_stop = nba.index(' <div class="frame">\n  <div class="mast">', scene_start)
    page = (root/'index.template.html').read_text(encoding='utf-8')
    page = page.replace('/*__PULSE_STYLES__*/', shared).replace('<!--__PULSE_SCENE__-->', nba[scene_start:scene_stop])
    out = site/'nfl'
    (out/'data').mkdir(parents=True,exist_ok=True)
    (out/'index.html').write_text(page,encoding='utf-8')
    for name in ('nfl.css','board.js','live-tracker.js','live-tracker.css','team-player.js','team-player.css','prop-history.js','prop-history.css','prop-view.js','prop-view.css'):
        shutil.copyfile(root/name,out/name)
    context = root/'snapshots'/'venue-weather.json.gz.b64'
    if context.is_file():
        (out/'data'/'venue-weather.json').write_bytes(gzip.decompress(base64.b64decode(context.read_bytes())))
    paper_ledger = root/'snapshots'/'paper-props.json'
    if paper_ledger.is_file():
        (out/'data'/'paper-props.json').write_bytes(paper_ledger.read_bytes())
    prop_archive = root/'snapshots'/'prop-archive.json.gz.b64'
    if prop_archive.is_file():
        (out/'data'/'prop-archive.json').write_bytes(gzip.decompress(base64.b64decode(prop_archive.read_bytes())))
    for name in ('nfl-rosters','nfl-profile-stats','prop-history'):
        source_file = root/'snapshots'/f'{name}.json.gz.b64'
        data = gzip.decompress(base64.b64decode(source_file.read_bytes().strip(), validate=True))
        if not isinstance(json.loads(data), dict):
            raise ValueError(f'Malformed NFL directory: {name}')
        (out/'data'/f'{name}.json').write_bytes(data)
    for name in ('history','model','props','sim'):
        data = gzip.decompress(base64.b64decode((root/'snapshots'/f'{name}.json.gz.b64').read_bytes()))
        parsed = json.loads(data)
        if not isinstance(parsed,dict):
            raise ValueError(f"Malformed NFL snapshot: {name}")
        if name=='history':
            observations=parsed.get('market_quotes',[])
            keys=('event_id','book','market','side','line','price','quote_at')
            identity=lambda r:tuple(r.get(k) for k in keys)
            by_key={identity(r):i for i,r in enumerate(observations)}
            for f in sorted((root/'quote-history').glob('*.json')):
                raw=json.loads(f.read_text(encoding='utf-8'))
                for pair in exact_pairs(raw.get('quotes',[])):
                    for r in pair:
                        k=identity(r)
                        # Preserve the earliest authenticated observation, including SHA, on a duplicate price.
                        match=by_key.get(k)
                        if match is None:
                            by_key[k]=len(observations);observations.append(r)
                        elif stamp(r['observed_at'])<=stamp(observations[match]['observed_at']):
                            observations[match]=r
            parsed['market_quotes']=observations
            parsed['coverage']['archived_market_quote_rows']=len(observations)
            data=json.dumps(parsed,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
        if name=='sim':
            full=root/'sim'/'holdout_2024_2025.json'
            if full.is_file():
                report=json.loads(full.read_text(encoding='utf-8'))
                (out/'data'/'snap-holdout-2024-2025.json').write_text(json.dumps(report,separators=(',',':')),encoding='utf-8')
                # This report is tied to the launch engine; never imply it is a new validation run.
                parsed['full_holdout_2024_2025']=report
                data=json.dumps(parsed,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
        (out/'data'/f'{name}.json').write_bytes(data)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--site',type=Path,required=True)
    p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent)
    args=p.parse_args()
    build(args.site,args.root)

if __name__=='__main__':
    main()
