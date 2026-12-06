"""Independent one-shot collector. Run hourly from the hosting cron service."""
import argparse
import json
import uuid
from datetime import timedelta
from pathlib import Path
from providers import ADAPTERS, SourceError, Transport
from records import insert_records, now_utc, stamp, utc, validate
from storage import Store, encoded

ROOT = Path(__file__).parent


def configure(store, path=ROOT / 'config/providers.json'):
    configurations = json.loads(path.read_text(encoding='utf-8'))
    with store.transaction():
        for config in configurations:
            if config['interval_seconds'] < 3600 or not 1 <= config['max_requests'] <= 100:
                raise ValueError('invalid_collection_limits')
            store.execute('INSERT INTO sources (id,config) VALUES (%s,%s) ON CONFLICT(id) DO UPDATE SET config=excluded.config',
                          (config['id'], encoded(config)))
    return configurations


def collect_one(store, config, now, transport=None):
    source = store.rows('SELECT * FROM sources WHERE id=%s', (config['id'],))[0]
    if not config['collection_enabled'] or not config['approval_ref']:
        store.execute("UPDATE sources SET status='permission_missing', error_code=NULL WHERE id=%s", (config['id'],))
        return 'disabled'
    if source['next_allowed_at'] and utc(source['next_allowed_at']) > now:
        return 'not_due'
    run_id = str(uuid.uuid4())
    transport = transport or Transport(config['max_requests'])
    with store.transaction():
        store.execute('INSERT INTO collection_runs(id,source_id,started_at,status) VALUES(%s,%s,%s,%s)',
                      (run_id, config['id'], stamp(now), 'running'))
        # Persist cooldown before networking, so a crash cannot cause an immediate retry storm.
        store.execute('UPDATE sources SET last_attempt=%s,next_allowed_at=%s,status=%s WHERE id=%s',
                      (stamp(now), stamp(now + timedelta(seconds=config['interval_seconds'])), 'running', config['id']))
    try:
        raw = ADAPTERS[config['adapter']](config, now, transport)
        rows = [validate(row, config, now) for row in raw]
        if not rows and config['kind'] != 'news':
            raise SourceError('empty_response')
        with store.transaction():
            count = insert_records(store, rows)
            latest = max((r['observed_at'] for r in rows), default=source['last_observation'])
            store.execute('UPDATE sources SET last_success=%s,last_observation=%s,status=%s,error_code=NULL WHERE id=%s',
                          (stamp(now), latest, 'ok', config['id']))
            store.execute('UPDATE collection_runs SET finished_at=%s,status=%s,requests=%s,inserted=%s WHERE id=%s',
                          (stamp(now_utc()), 'ok', transport.used, count, run_id))
        return 'ok'
    except (SourceError, ValueError, KeyError, TypeError):
        import sys
        error = sys.exc_info()[1]
        code = error.code if isinstance(error, SourceError) else 'validation_failed'
        cooldown = max(config['interval_seconds'], getattr(error, 'retry_after', 0))
        with store.transaction():
            store.execute('UPDATE sources SET status=%s,error_code=%s,next_allowed_at=%s WHERE id=%s',
                          ('failed', code, stamp(now + timedelta(seconds=cooldown)), config['id']))
            store.execute('UPDATE collection_runs SET finished_at=%s,status=%s,requests=%s,error_code=%s WHERE id=%s',
                          (stamp(now_utc()), 'failed', transport.used, code, run_id))
        return 'failed'


def purge(store, now):
    for row in store.rows('SELECT * FROM sources'):
        retention = row['config'].get('retention_days')
        if retention is not None:
            store.execute('DELETE FROM observations WHERE source_id=%s AND retrieved_at<%s',
                          (row['id'], stamp(now - timedelta(days=retention))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--init', action='store_true')
    parser.add_argument('--seed-demo', action='store_true')
    args = parser.parse_args()
    store = Store.connect()
    try:
        store.migrate()
        config = configure(store)
        with store.collector_lock() as locked:
            if not locked:
                print('collector_already_running')
                return
            if args.seed_demo:
                from seed import seed_demo
                seed_demo(store)
            if not args.init:
                now = now_utc()
                print({c['id']: collect_one(store, c, now) for c in config})
                purge(store, now)
                from forecasting import run_forecasts
                run_forecasts(store, now)
    finally:
        store.close()


if __name__ == '__main__':
    main()
