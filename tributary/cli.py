import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data' / 'synthea_sample_data_fhir_latest.zip'
FEED, OUT = ROOT / 'build' / 'feed', ROOT / 'build' / 'out'


def main() -> None:
    ap = argparse.ArgumentParser(prog='tributary')
    ap.add_argument('step', choices=['simulate', 'run', 'score', 'site', 'all'])
    a = ap.parse_args()
    if a.step in ('simulate', 'all'):
        from . import truth, simulate
        from . import lookalikes
        t = truth.load(DATA)
        print('look-alikes:', [x['kind'] for x in lookalikes.add(t)])
        (ROOT / 'build').mkdir(exist_ok=True)
        (ROOT / 'build' / 'truth.json').write_text(json.dumps(t.to_json()))
        print('simulate:', json.dumps(simulate.write(t, FEED)))
    if a.step in ('run', 'all'):
        from .engine import pipeline
        print('run:', json.dumps(pipeline.run(FEED / 'feed.ndjson', OUT)))
    if a.step in ('score', 'all'):
        from . import score
        print('score:', json.dumps(score.run(ROOT / 'build')))
    if a.step in ('site', 'all'):
        from . import site_data
        print('site:', json.dumps(site_data.build(ROOT, ROOT / 'site')))
