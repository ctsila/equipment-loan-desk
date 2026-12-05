"""Save a consistent SQLite snapshot as SQL and restore it into a clean store."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import os
import sqlite3
import tempfile


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def backup(source, destination):
    source = source.resolve(strict=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = destination.with_suffix('.json')
    if destination.exists() or manifest_path.exists():
        raise FileExistsError('Choose a new snapshot filename.')
    with sqlite3.connect(source.as_uri()+'?mode=ro', uri=True) as live:
        with sqlite3.connect(':memory:') as snapshot:
            live.execute('BEGIN')
            live.execute('SELECT COUNT(*) FROM requests').fetchone()
            snapshot_utc = utc_now()
            live.backup(snapshot)
            assert snapshot.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            ids = [row[0] for row in snapshot.execute('SELECT id FROM requests ORDER BY id')]
            content = ('\n'.join(snapshot.iterdump())+'\n').encode('utf-8')
    with destination.open('xb') as output:
        output.write(content)
        output.flush()
        os.fsync(output.fileno())
    manifest = {'format': 'SQLite SQL dump', 'snapshot_utc': snapshot_utc,
                'backup_completed_utc': utc_now(), 'source': str(source),
                'bytes': len(content), 'sha256': sha256(content).hexdigest(),
                'record_count': len(ids), 'request_ids': ids}
    manifest_path.write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    return manifest


def restore(source, destination):
    manifest = json.loads(source.with_suffix('.json').read_text(encoding='utf-8'))
    content = source.read_bytes()
    if sha256(content).hexdigest() != manifest['sha256']:
        raise ValueError('The backup checksum does not match its manifest.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError('Restore into a fresh data store.')
    handle, filename = tempfile.mkstemp(prefix='.restore-', dir=destination.parent)
    os.close(handle)
    pending = Path(filename)
    try:
        with sqlite3.connect(pending) as recovered:
            recovered.executescript(content.decode('utf-8'))
            assert recovered.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            ids = [row[0] for row in recovered.execute('SELECT id FROM requests ORDER BY id')]
            assert ids == manifest['request_ids']
        # Helpers run as root so the service can keep its existing unprivileged user.
        os.chown(pending, 10001, 10001)
        os.chmod(pending, 0o600)
        pending.replace(destination)
    finally:
        pending.unlink(missing_ok=True)
    return {'restored_utc': utc_now(), 'record_count': len(ids),
            'sha256_verified': manifest['sha256'], 'integrity_check': 'ok',
            'destination': str(destination)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['backup', 'restore'])
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    operation = backup if args.operation == 'backup' else restore
    print(json.dumps(operation(args.source, args.destination), indent=2))


if __name__ == '__main__':
    main()
