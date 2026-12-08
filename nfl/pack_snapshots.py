"""Pack validated NFL JSON datasets as small text blobs for Pages."""
import argparse
import base64
import gzip
import json
from pathlib import Path

def pack(paths, out):
    out.mkdir(parents=True,exist_ok=True)
    for key,path in paths.items():
        doc=json.loads(path.read_text(encoding='utf-8'))
        if key=='history' and not doc.get('game_history'):
            raise ValueError('No NFL games in history')
        if key!='history' and not doc.get('games'):
            raise ValueError(f'No NFL forecasts: {key}')
        target=out/f'{key}.json.gz.b64'
        payload=json.dumps(doc,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
        target.write_bytes(base64.b64encode(gzip.compress(payload,compresslevel=9,mtime=0))+b'\n')

def main():
    p=argparse.ArgumentParser()
    for k in ('history','model','props','sim'):
        p.add_argument('--'+k, type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a=p.parse_args()
    pack({k:getattr(a,k) for k in ('history','model','props','sim')},a.out)

if __name__=='__main__':
    main()
