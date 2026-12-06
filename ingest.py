"""Operator-only import of an authorized feed. Never exposed in the public web UI."""
import argparse
import json
from pathlib import Path
from records import validate, insert_records, now_utc, stamp
from storage import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True)
    parser.add_argument('--file', type=Path, required=True)
    args = parser.parse_args()
    store = Store.connect()
    try:
        source = store.rows('SELECT * FROM sources WHERE id=%s', (args.source,))
        if not source or not source[0]['config']['approval_ref']:
            raise ValueError('source_approval_required')
        document = json.loads(args.file.read_text(encoding='utf-8'))
        if document.get('schema_version') != 1:
            raise ValueError('schema_version_required')
        now = now_utc()
        rows = [validate(row, source[0]['config'], now) for row in document['records']]
        if not rows:
            raise ValueError('empty_import')
        with store.collector_lock() as locked:
            if not locked:
                raise RuntimeError('collector_busy')
            with store.transaction():
                count = insert_records(store, rows)
                store.execute('UPDATE sources SET last_success=%s,last_observation=%s,status=%s,error_code=NULL WHERE id=%s',
                              (stamp(now), max(r['observed_at'] for r in rows), 'ok', args.source))
        print({'inserted': count, 'source': args.source})
    finally:
        store.close()


if __name__ == '__main__':
    main()
