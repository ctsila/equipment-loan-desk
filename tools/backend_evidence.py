"""Show backup, empty storage and restoration commands for the recorded five requests."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json
import shlex
import subprocess
import time


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT/'local-evidence'/'backend'
IMAGE = 'it-equipment-desk:pw78'


def command(*args):
    args = [str(arg) for arg in args]
    print('$ '+shlex.join(args), flush=True)
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=90)
    print(result.stdout+result.stderr, end='', flush=True)
    with (OUTPUT/'commands.txt').open('a') as file:
        file.write('$ '+shlex.join(args)+'\n'+result.stdout+result.stderr+'\n')
    result.check_returncode()
    return result.stdout


def helper(volume, *args, backup=None):
    mounts = ['--mount', f'source={volume},target=/data']
    if backup:
        mounts += ['--mount', f'type=bind,src={backup},target=/backup']
    return command('docker', 'run', '--rm', '--user', '0', *mounts, IMAGE, 'python', *args)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['prepare', 'backup', 'empty', 'restore', 'verify'])
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    original = json.loads((ROOT/'runs/browser-01/experiment.json').read_text())
    path = OUTPUT/'review.json'
    state = json.loads(path.read_text()) if path.exists() else {}

    if args.phase == 'prepare':
        assert not state, 'This verification directory already has a run.'
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')
        state = {'started_utc': datetime.now(timezone.utc).isoformat(),
                 'source_volume': 'itdesk78-review-'+stamp+'-source',
                 'empty_volume': 'itdesk78-review-'+stamp+'-empty',
                 'restored_volume': 'itdesk78-review-'+stamp+'-restored',
                 'original_snapshot_utc': original['backup']['snapshot_utc']}
        helper(state['source_volume'], 'tools/snapshot.py', 'restore',
               '/backup/equipment.sql', '/data/requests.sqlite',
               backup=ROOT/'runs/browser-01/backups')
        state['phase'] = 'prepared'

    elif args.phase == 'backup':
        assert state['phase'] == 'prepared'
        directory = OUTPUT/'backup'
        directory.mkdir()
        print('Creating a backup of the five original requests', flush=True)
        helper(state['source_volume'], 'tools/snapshot.py', 'backup',
               '/data/requests.sqlite', '/backup/equipment.sql', backup=directory)
        manifest = json.loads((directory/'equipment.json').read_text())
        assert manifest['record_count'] == 5
        assert set(manifest['request_ids']) == {row['id'] for row in original['originals'].values()}
        assert manifest['sha256'] == original['backup']['sha256']
        state['backup'] = manifest
        print('Backup SHA-256 matches the original five-record snapshot.', flush=True)
        state['phase'] = 'backed_up'

    elif args.phase == 'empty':
        assert state['phase'] == 'backed_up'
        output = helper(state['empty_volume'], '-c',
            'from service import Store; s=Store("/data/requests.sqlite"); '
            'import sqlite3; db=sqlite3.connect(s.path); '
            'print("Requests in the new empty store:",db.execute("SELECT COUNT(*) FROM requests").fetchone()[0])')
        assert 'Requests in the new empty store: 0' in output
        state['empty_store_count'] = 0
        state['phase'] = 'empty'

    elif args.phase == 'restore':
        assert state['phase'] == 'empty'
        print('Restoring the saved SQL backup into a fresh volume', flush=True)
        output = helper(state['restored_volume'], 'tools/snapshot.py', 'restore',
               '/backup/equipment.sql', '/data/requests.sqlite', backup=OUTPUT/'backup')
        state['restore'] = json.loads(output)
        assert state['restore']['record_count'] == 5
        state['phase'] = 'restored'

    else:
        assert state['phase'] == 'restored'
        output = helper(state['restored_volume'], '-c',
            'import sqlite3; db=sqlite3.connect("/data/requests.sqlite"); '
            'print("SQLite integrity:",db.execute("PRAGMA integrity_check").fetchone()[0]); '
            'print("Restored requests:",db.execute("SELECT COUNT(*) FROM requests").fetchone()[0])')
        assert 'SQLite integrity: ok' in output and 'Restored requests: 5' in output
        container = state['restored_volume']+'-app'
        command('docker', 'run', '--detach', '--name', container, '--publish', '8080:8080',
                '--mount', f'source={state["restored_volume"]},target=/data', IMAGE)
        state['container'] = container
        url = 'http://127.0.0.1:8080'
        for _ in range(50):
            try:
                with urlopen(url+'/health', timeout=1):
                    break
            except OSError:
                time.sleep(.1)

        def get(suffix, expected=200):
            request = Request(url+suffix, headers={'Authorization': 'Bearer demo-maya'})
            try:
                response = urlopen(request, timeout=5)
            except HTTPError as error:
                response = error
            with response:
                body = json.load(response)
                state.setdefault('api_exchanges', []).append({'path': suffix, 'http': response.status, 'response': body})
                assert response.status == expected
                return body

        records = get('/v1/requests')['requests']
        assert len(records) == 5
        print('API list: 200 OK, five requests', flush=True)
        for label, expected in sorted(original['originals'].items()):
            found = get('/v1/requests/'+expected['id'])
            assert found == expected
            print(label+' '+found['id']+' '+found['status']+' MATCH', flush=True)
        for label, expected in sorted(original['later'].items()):
            assert get('/v1/requests/'+expected['id'], 404) == {'error': 'request_not_found'}
            print(label+' absent: 404 request_not_found', flush=True)
        print('Manager decline: '+original['originals']['R02']['manager_note'], flush=True)
        print('IT decline: '+original['originals']['R03']['it_note'], flush=True)
        print('All five complete API objects match the original snapshot.', flush=True)
        state['phase'] = 'complete'

    path.write_text(json.dumps(state, indent=2)+'\n')


if __name__ == '__main__':
    main()
