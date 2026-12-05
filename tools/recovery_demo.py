"""Run the Docker recovery experiment, or pause at checkpoints for browser evidence."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import hashlib
import json
import shlex
import subprocess
import time
import traceback


ROOT = Path(__file__).resolve().parents[1]
RTO_SECONDS = 300
RPO_SECONDS = 900
REQUESTS = '/v1/requests'
FIXTURES = [
    {'label': 'R01', 'equipment': 'Second monitor',
     'reason': 'R01 - I need a second screen to compare support tickets with system logs.'},
    {'label': 'R02', 'equipment': 'Keyboard',
     'reason': 'R02 - Some keys stick while I type updates into the support ticket system.'},
    {'label': 'R03', 'equipment': 'USB flash drive',
     'reason': 'R03 - I need removable storage for diagnostic exports during field support.'},
    {'label': 'R04', 'equipment': 'Mouse',
     'reason': 'R04 - My current mouse loses its connection during remote support sessions.'},
    {'label': 'R05', 'equipment': 'Second monitor',
     'reason': 'R05 - I need an additional screen at the shared workstation in the support room.'},
    {'label': 'R06', 'equipment': 'Keyboard',
     'reason': 'R06 - I need a compact keyboard for the temporary training workstation.'},
    {'label': 'R07', 'equipment': 'Mouse',
     'reason': 'R07 - I need a replacement mouse for the equipment testing desk.'},
    {'label': 'R08', 'equipment': 'Keyboard',
     'reason': 'R08 - I need a keyboard to finish setting up the new support workstation.'},
]
MANAGER_REASON = 'The current keyboard can be repaired by the service desk.'
IT_REASON = 'This office requires an encrypted USB drive from the approved catalogue.'


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


class Experiment:
    def __init__(self, output, port):
        self.output = output.resolve()
        self.output.mkdir(parents=True, exist_ok=False)
        self.backups = self.output/'backups'
        self.backups.mkdir()
        self.url = f'http://127.0.0.1:{port}'
        self.port = port
        self.name = 'itdesk78-'+datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')
        self.image = 'it-equipment-desk:pw78'
        self.state = {'phase': 'starting', 'started_utc': utc_now(), 'application': self.url,
                      'rto_objective_seconds': RTO_SECONDS, 'rpo_objective_seconds': RPO_SECONDS,
                      'containers': {}, 'volumes': {}, 'exchanges': []}
        self.lock = Lock()

    def save(self):
        path = self.output/'experiment.json'
        temporary = path.with_suffix('.pending')
        temporary.write_text(json.dumps(self.state, indent=2)+'\n', encoding='utf-8')
        temporary.replace(path)

    def command(self, *arguments):
        command = [str(arg) for arg in arguments]
        print('$ '+shlex.join(command), flush=True)
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=120)
        text = '$ '+shlex.join(command)+'\n'+result.stdout+result.stderr
        with (self.output/'commands.txt').open('a', encoding='utf-8') as output:
            output.write(text+'\n')
        print(result.stdout+result.stderr, end='', flush=True)
        result.check_returncode()
        return result.stdout.strip()

    def api(self, check, method, path, token='demo-maya', payload=None, expected=200):
        headers = {'Authorization': 'Bearer '+token}
        data = None
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(payload).encode()
        request = Request(self.url+path, method=method, headers=headers, data=data)
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            status, body = response.status, json.load(response)
        self.state['exchanges'].append({'check': check, 'utc': utc_now(), 'method': method,
            'path': path, 'account': token, 'request': payload, 'expected_http': expected,
            'http': status, 'response': body})
        assert status == expected, (check, expected, status, body)
        return body

    def launch(self, stage):
        container = self.name+'-'+stage
        volume = container+'-data'
        self.state['containers'][stage] = container
        self.state['volumes'][stage] = volume
        self.command('docker', 'run', '--detach', '--name', container,
                     '--publish', f'{self.port}:8080', '--mount', f'source={volume},target=/data', self.image)
        for _ in range(50):
            try:
                with urlopen(self.url+'/health', timeout=1) as response:
                    assert json.load(response) == {'status': 'ok'}
                return
            except (URLError, OSError):
                time.sleep(.1)
        raise RuntimeError('The application did not become ready.')

    def prepare(self):
        environment = {
            'recorded_utc': utc_now(),
            'docker': self.command('docker', 'version', '--format', '{{json .}}'),
            'os': self.command('uname', '-smr'),
            'alpine': self.command('cat', '/etc/alpine-release'),
            'memory': self.command('free', '-h'),
            'guest_python': self.command('python3', '--version'),
            'source_sha256': {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest()
                for p in ['service.py', 'accounts.json', 'Dockerfile', 'public/app.js',
                          'public/index.html', 'public/app.css', 'tools/snapshot.py', 'tools/recovery_demo.py']},
        }
        self.command('docker', 'build', '--pull=false', '--network=none', '-t', self.image, '.')
        environment['image'] = self.command('docker', 'image', 'inspect', self.image, '--format', '{{.Id}}')
        self.launch('live')
        environment['container_python'] = self.command('docker', 'exec', self.state['containers']['live'], 'python', '--version')
        environment['sqlite'] = self.command('docker', 'exec', self.state['containers']['live'], 'python', '-c',
                                            'import sqlite3; print(sqlite3.sqlite_version)')
        self.state['environment'] = environment
        assert self.api('initial.empty', 'GET', REQUESTS)['requests'] == []
        self.state['phase'] = 'prepared'
        self.save()

    def backup(self):
        assert self.state['phase'] == 'prepared'
        originals = self.api('backup.five', 'GET', REQUESTS)['requests']
        assert len(originals) == 5
        labelled = {row['reason'].split(' - ')[0]: row for row in originals}
        assert set(labelled) == {'R01', 'R02', 'R03', 'R04', 'R05'}
        expected = ['approved', 'rejected', 'rejected', 'pending_it', 'pending_manager']
        assert [labelled[f'R{i:02}']['status'] for i in range(1, 6)] == expected
        assert labelled['R02']['manager_note'] == MANAGER_REASON
        assert labelled['R03']['it_note'] == IT_REASON
        self.state['originals'] = labelled
        self.command('docker', 'run', '--rm', '--user', '0',
            '--mount', f'source={self.state["volumes"]["live"]},target=/source,readonly',
            '--mount', f'type=bind,src={self.backups},target=/backup',
            self.image, 'python', 'tools/snapshot.py', 'backup', '/source/requests.sqlite', '/backup/equipment.sql')
        self.state['backup'] = json.loads((self.backups/'equipment.json').read_text())
        assert self.state['backup']['record_count'] == 5
        assert set(self.state['backup']['request_ids']) == {row['id'] for row in originals}
        self.state['phase'] = 'backed_up'
        self.save()
        return self.state['backup']

    def seven(self):
        assert self.state['phase'] == 'backed_up'
        records = self.api('before_failure.seven', 'GET', REQUESTS)['requests']
        assert len(records) == 7
        labelled = {row['reason'].split(' - ')[0]: row for row in records}
        assert set(labelled) == {f'R{i:02}' for i in range(1, 8)}
        assert {k: labelled[k] for k in self.state['originals']} == self.state['originals']
        self.state['later'] = {k: labelled[k] for k in ['R06', 'R07']}
        for label, row in labelled.items():
            assert self.api('before_failure.'+label, 'GET', REQUESTS+'/'+row['id']) == row
        self.state['phase'] = 'seven'
        self.save()
        return {'records': 7, 'open_requests': sum(row['status'].startswith('pending') for row in records)}

    def failure(self):
        assert self.state['phase'] == 'seven'
        self.started_monotonic = time.monotonic()
        self.state['failure_started_utc'] = utc_now()
        self.save()
        self.command('docker', 'stop', self.state['containers']['live'])
        self.launch('empty')
        assert self.api('failure.empty_list', 'GET', REQUESTS)['requests'] == []
        for label, row in {**self.state['originals'], **self.state['later']}.items():
            assert self.api('failure.'+label, 'GET', REQUESTS+'/'+row['id'], expected=404) == {'error': 'request_not_found'}
        self.state['phase'] = 'empty'
        self.save()
        return {'records': 0, 'failure_started_utc': self.state['failure_started_utc']}

    def restore(self):
        assert self.state['phase'] == 'empty'
        self.command('docker', 'stop', self.state['containers']['empty'])
        restored_volume = self.name+'-restored-data'
        self.command('docker', 'run', '--rm', '--user', '0',
            '--mount', f'source={restored_volume},target=/data',
            '--mount', f'type=bind,src={self.backups},target=/backup,readonly',
            self.image, 'python', 'tools/snapshot.py', 'restore', '/backup/equipment.sql', '/data/requests.sqlite')
        self.launch('restored')
        restored = self.api('recovery.five', 'GET', REQUESTS)['requests']
        assert len(restored) == 5
        assert {row['id']: row for row in restored} == {row['id']: row for row in self.state['originals'].values()}
        for label, row in self.state['originals'].items():
            assert self.api('recovery.'+label, 'GET', REQUESTS+'/'+row['id']) == row
        for label, row in self.state['later'].items():
            assert self.api('recovery.'+label, 'GET', REQUESTS+'/'+row['id'], expected=404) == {'error': 'request_not_found'}
        first = self.state['originals']['R01']
        assert self.api('recovery.tenant_isolation', 'GET', REQUESTS+'/'+first['id'], token='demo-alex', expected=404) == {'error': 'request_not_found'}
        self.state['recovered_read_utc'] = utc_now()
        self.state['phase'] = 'restored'
        self.save()
        return {'records': 5, 'contents_match': True, 'later_records_absent': 2}

    def finish(self, item_id):
        assert self.state['phase'] == 'restored'
        assert isinstance(item_id, str) and len(item_id) == 32
        new = self.api('recovery.new_read', 'GET', REQUESTS+'/'+item_id)
        assert new['reason'] == FIXTURES[7]['reason'] and new['status'] == 'pending_manager'
        assert new['equipment'] == FIXTURES[7]['equipment']
        records = self.api('recovery.six', 'GET', REQUESTS)['requests']
        assert len(records) == 6
        assert {row['id']: row for row in records} == {
            **{row['id']: row for row in self.state['originals'].values()}, item_id: new}
        finished = utc_now()
        elapsed = time.monotonic()-self.started_monotonic
        snapshot = datetime.fromisoformat(self.state['backup']['snapshot_utc'])
        failed = datetime.fromisoformat(self.state['failure_started_utc'])
        window = (failed-snapshot).total_seconds()
        self.state['new_record'] = new
        self.state['verification_completed_utc'] = finished
        self.state['results'] = {'recovery_time_seconds': round(elapsed, 6),
            'potential_data_loss_window_seconds': round(window, 6),
            'records_before_failure': 7, 'originals_recovered': 5, 'lost_records': 2,
            'new_records_verified': 1, 'records_after_new_write': 6,
            'rto_objective_seconds': RTO_SECONDS, 'rpo_objective_seconds': RPO_SECONDS,
            'rto_met': elapsed <= RTO_SECONDS, 'rpo_met': window <= RPO_SECONDS}
        self.state['phase'] = 'complete'
        self.save()
        print(json.dumps(self.state['results'], indent=2), flush=True)
        return self.state['results']

    def submit(self, index):
        record = FIXTURES[index]
        return self.api('create.'+record['label'], 'POST', REQUESTS,
            payload={'employee_name': 'Maya Lim', 'employee_id': 'B201', 'office': 'Singapore',
                     'equipment': record['equipment'], 'reason': record['reason']}, expected=201)

    def decide(self, row, token, decision='approve', note=None):
        payload = {'decision': decision}
        if note:
            payload['note'] = note
        return self.api('seed.decision', 'POST', REQUESTS+'/'+row['id']+'/decision', token=token, payload=payload)

    def automatic(self):
        first = self.submit(0)
        self.decide(first, 'demo-riley')
        self.decide(first, 'demo-b-singapore-it')
        self.decide(self.submit(1), 'demo-riley', 'reject', MANAGER_REASON)
        third = self.submit(2)
        self.decide(third, 'demo-riley')
        self.decide(third, 'demo-b-singapore-it', 'reject', IT_REASON)
        self.decide(self.submit(3), 'demo-riley')
        self.submit(4)
        self.backup()
        self.submit(5)
        self.submit(6)
        self.seven()
        self.failure()
        self.restore()
        self.finish(self.submit(7)['id'])


class Checkpoints(BaseHTTPRequestHandler):
    def send(self, status, body):
        payload = json.dumps(body, indent=2).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        files = {'/artifact/commands.txt': self.server.experiment.output/'commands.txt',
                 '/artifact/equipment.sql': self.server.experiment.backups/'equipment.sql',
                 '/artifact/equipment.json': self.server.experiment.backups/'equipment.json'}
        if self.path in files:
            content = files[self.path].read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        if self.path == '/fixtures':
            self.send(200, {'records': FIXTURES, 'manager_reason': MANAGER_REASON, 'it_reason': IT_REASON})
        elif self.path == '/state':
            self.send(200, self.server.experiment.state)
        else:
            self.send(404, {'error': 'unknown_checkpoint'})

    def do_POST(self):
        lab = self.server.experiment
        with lab.lock:
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 <= length <= 1024:
                    raise ValueError('Invalid checkpoint payload')
                data = json.loads(self.rfile.read(length) or b'{}')
                operations = {'/backup': lab.backup, '/seven': lab.seven,
                              '/failure': lab.failure, '/restore': lab.restore}
                if self.path == '/finish':
                    result = lab.finish(data['id'])
                else:
                    result = operations[self.path]()
                self.send(200, result)
            except Exception:
                lab.state['last_error'] = traceback.format_exc()
                lab.save()
                self.send(500, {'error': lab.state['last_error']})


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--serve', action='store_true', help='Enable local checkpoint control on port 8764.')
    args = parser.parse_args()
    output = args.output or ROOT/'runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    experiment = Experiment(output, args.port)
    experiment.prepare()
    if args.serve:
        print('Ready for browser evidence. Local checkpoint API is on port 8764.', flush=True)
        with ThreadingHTTPServer(('0.0.0.0', 8764), Checkpoints) as server:
            server.experiment = experiment
            server.serve_forever()
    else:
        experiment.automatic()


if __name__ == '__main__':
    main()
