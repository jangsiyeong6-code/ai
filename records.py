"""Validate source records before any database mutation."""
import hashlib
import math
import re
from datetime import datetime, timezone
from urllib.parse import urlparse
from storage import encoded


def utc(value):
    if isinstance(value, datetime):
        stamp = value
    else:
        stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('timezone_required')
    return stamp.astimezone(timezone.utc)


def stamp(value):
    return utc(value).isoformat()


def now_utc():
    return datetime.now(timezone.utc)


def number(value, low=None, high=None):
    value = float(value)
    if not math.isfinite(value) or (low is not None and value < low) or (high is not None and value > high):
        raise ValueError('invalid_numeric_value')
    return value


def validate(record, source, retrieved_at):
    row = dict(record)
    row['source_id'] = source['id']
    row['symbol'] = str(row['symbol']).strip().upper()
    if not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,14}', row['symbol']):
        raise ValueError('invalid_symbol')
    if row['kind'] != source['kind'] or row['symbol'] not in source['symbols']:
        raise ValueError('record_outside_source_scope')
    observed, available, retrieved = map(utc, [row['observed_at'], row['available_at'], retrieved_at])
    if observed > available or available > retrieved:
        raise ValueError('invalid_time_order')
    payload = dict(row['payload'])
    kind = row['kind']
    if kind == 'trends':
        number(payload['interest'], 0, 100)
        if not payload.get('scale_id') or payload.get('scale_type') != 'index_0_100':
            raise ValueError('trends_scale_required')
        if datetime.fromisoformat(row['period']).weekday() != 6:
            raise ValueError('week_must_start_sunday')
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        complete = (datetime.fromisoformat(row['period']) + timedelta(days=7)).replace(tzinfo=ZoneInfo('America/New_York'))
        if observed < complete:
            raise ValueError('incomplete_trends_week')
    elif kind == 'prices':
        from zoneinfo import ZoneInfo
        if observed.astimezone(ZoneInfo('America/New_York')).date().isoformat() != row['period']:
            raise ValueError('price_date_mismatch')
        if number(payload['adj_close'], 0) == 0:
            raise ValueError('nonpositive_price')
        number(payload['volume'], 0)
        if payload.get('price_type') != 'adjusted_close':
            raise ValueError('adjusted_price_required')
    elif kind == 'market_caps':
        if number(payload['market_cap_usd'], 0) == 0:
            raise ValueError('nonpositive_cap')
    elif kind == 'reddit':
        count = number(payload['mentions'], 0)
        if count != int(count) or payload.get('coverage_complete') is not True:
            raise ValueError('reddit_coverage_required')
        if count:
            number(payload['sentiment'], -1, 1)
        elif payload.get('sentiment') is not None:
            raise ValueError('zero_mentions_has_no_sentiment')
        # Never retain handles, post text, or identifiers in this public service.
        payload = {key: payload[key] for key in ('mentions', 'sentiment', 'coverage_complete')}
    elif kind == 'news':
        url = urlparse(payload['url'])
        if url.scheme != 'https' or not url.hostname:
            raise ValueError('invalid_article_url')
        # The collector stores discovery metadata only, not copyrighted article bodies.
        payload = {key: payload.get(key) for key in ('url', 'publisher', 'category')}
    else:
        raise ValueError('unsupported_kind')
    row.update(observed_at=stamp(observed), available_at=stamp(available),
               retrieved_at=stamp(retrieved), payload=payload)
    if row.get('point_in_time') not in (True, False):
        raise ValueError('provenance_required')
    canonical = {key: row[key] for key in ('source_id', 'kind', 'symbol', 'period',
                                          'observed_at', 'available_at', 'payload', 'point_in_time')}
    row['content_hash'] = hashlib.sha256(encoded(canonical).encode()).hexdigest()
    row['id'] = row['content_hash']
    return row


def insert_records(store, rows):
    inserted = 0
    keys = ['id', 'source_id', 'kind', 'symbol', 'period', 'observed_at', 'available_at',
            'retrieved_at', 'payload', 'point_in_time', 'content_hash']
    for row in rows:
        values = [encoded(row[key]) if key == 'payload' else row[key] for key in keys]
        cursor = store.execute('INSERT INTO observations (' + ','.join(keys) + ') VALUES ('
                               + ','.join(['%s'] * len(keys)) + ') ON CONFLICT DO NOTHING', values)
        inserted += cursor.rowcount
    return inserted
