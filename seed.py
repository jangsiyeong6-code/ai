"""Import the verified official Trends export once, retaining its original dates."""
import csv
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from records import insert_records, stamp, validate


def seed_demo(store):
    folder = Path(__file__).parent / 'demo'
    meta = json.loads((folder / 'trends_source.json').read_text())
    path = folder / 'trends.csv'
    if hashlib.sha256(path.read_bytes()).hexdigest() not in (meta['normalized_sha256'], meta['repository_utf8_sha256']):
        raise ValueError('demo_hash_mismatch')
    config = store.rows("SELECT config FROM sources WHERE id='google_trends'")[0]['config']
    rows = []
    with path.open(encoding='utf-8-sig', newline='') as handle:
        for row in csv.DictReader(handle):
            completed = (datetime.fromisoformat(row['week']) + timedelta(days=7)).replace(tzinfo=ZoneInfo('America/New_York'))
            rows.append(validate(dict(kind='trends', symbol=row['symbol'], period=row['week'],
                observed_at=stamp(completed), available_at=meta['retrieved_at'], point_in_time=False,
                payload={'interest': float(row['interest']), 'scale_id': meta['raw_sha256'],
                         'scale_type': 'index_0_100'}), config, meta['retrieved_at']))
    with store.transaction():
        inserted = insert_records(store, rows)
        # Do not reset a newer live collection's timestamp when the app restarts.
        previous = store.rows("SELECT last_success FROM sources WHERE id='google_trends'")[0]['last_success']
        if previous is None:
            store.execute('UPDATE sources SET last_success=%s,last_observation=%s,status=%s WHERE id=%s',
                          (meta['retrieved_at'], max(r['observed_at'] for r in rows), 'archive', 'google_trends'))
    return inserted

