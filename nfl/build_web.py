"""Publish the isolated NFL static board into an existing PULSE Pages artifact."""
import argparse
import base64
import gzip
import json
from pathlib import Path
import re
import shutil

def build(site, root):
    source = root.parent / 'index.template.html'
    nba = source.read_text(encoding='utf-8')
    styles = re.search(r'<style>(.*?)</style>', nba, re.S)
    scene_start = nba.index(' <div class="sunset-scene"')
    scene_stop = nba.index(' <div class="frame">\n  <div class="mast">', scene_start)
    page = (root/'index.template.html').read_text(encoding='utf-8')
    page = page.replace('/*__PULSE_STYLES__*/', styles[1]).replace('<!--__PULSE_SCENE__-->', nba[scene_start:scene_stop])
    out = site/'nfl'
    (out/'data').mkdir(parents=True,exist_ok=True)
    (out/'index.html').write_text(page,encoding='utf-8')
    for name in ('nfl.css','board.js'):
        shutil.copyfile(root/name,out/name)
    for name in ('history','model','props','sim'):
        data = gzip.decompress(base64.b64decode((root/'snapshots'/f'{name}.json.gz.b64').read_bytes()))
        parsed = json.loads(data)
        if not isinstance(parsed,dict):
            raise ValueError(f"Malformed NFL snapshot: {name}")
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
