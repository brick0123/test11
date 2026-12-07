"""Download the newest completed run, including failed collection runs.
Requires gh authenticated with Actions read permission. Never silently uses an
older successful run when today's collection failed.
"""
import argparse
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

def gh(*args):
    return subprocess.check_output(['gh',*args],text=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    runs=json.loads(gh('run','list','-R','brick0123/test11','--workflow','reddit-collector.yml','--limit','1','--json','databaseId,status,conclusion,url'))
    if not runs or runs[0]['status']!='completed':
        raise SystemExit('Latest run is missing or still running; do not reuse old data')
    run=runs[0]
    output=Path(args.output)/str(run['databaseId'])
    output.mkdir(parents=True,exist_ok=False)
    gh('run','download',str(run['databaseId']),'-R','brick0123/test11','--dir',str(output))
    files=list(output.rglob('health.json'))
    if len(files)!=1:
        raise SystemExit('Missing or ambiguous health.json')
    health=json.loads(files[0].read_text())
    latest=json.loads(files[0].with_name('latest.json').read_text())
    now=datetime.now(timezone.utc)
    at=datetime.fromisoformat(health['run_at'])
    if not now-timedelta(hours=2)<=at<=now:
        raise SystemExit('Stale or future run timestamp; do not create a current briefing')
    if latest['collected_at']!=health['run_at']:
        raise SystemExit('Result timestamps do not match')
    print(json.dumps({'run':run,'health':health['status'],'post_count':len(latest['posts']),'path':str(files[0].parent)},ensure_ascii=False))
    if health['status']!='success':
        raise SystemExit('Collection incomplete: report missing coverage, do not fabricate a briefing')

if __name__=='__main__': main()
