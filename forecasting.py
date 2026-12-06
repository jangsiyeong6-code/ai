"""Freeze features at issue time; mature outcomes later; train on completed history."""
import uuid
from datetime import timedelta
import numpy as np
import pandas as pd
import exchange_calendars as xcals
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import brier_score_loss
from policy import SIZES, size_of, validation_reasons
from records import utc, stamp
from storage import encoded

FEATURES = ['pre_return', 'pre_return_4w', 'volume_ratio', 'ratio']


def sessions(start, end):
    return xcals.get_calendar('XNYS').schedule.loc[str(start):str(end), 'close']


def model_rows(store, kind, now):
    sources = {s['id']: s['config'] for s in store.rows('SELECT * FROM sources')}
    rows = store.rows('SELECT * FROM observations WHERE kind=%s AND available_at<=%s', (kind, stamp(now)))
    return [r for r in rows if r['point_in_time'] and sources[r['source_id']]['model_allowed']]


def latest(rows):
    result = {}
    for row in sorted(rows, key=lambda r: utc(r['available_at'])):
        result[(row['symbol'], row['period'])] = row
    return result


def freeze_features(store, now):
    local = pd.Timestamp(now).tz_convert('America/New_York').tz_localize(None).normalize()
    week = local - pd.Timedelta(days=(local.day_of_week + 1) % 7 + 7)
    closes = sessions((week - pd.Timedelta(days=45)).date(), (week + pd.Timedelta(days=28)).date())
    # Match the training horizon: first session close after the completed week.
    completed = (week + pd.Timedelta(days=7)).tz_localize('America/New_York').tz_convert('UTC')
    future = closes[closes > completed]
    if len(future) < 6 or now >= future.iloc[0].to_pydatetime():
        return 0
    prices = latest(model_rows(store, 'prices', now))
    caps = latest(model_rows(store, 'market_caps', now))
    trends = model_rows(store, 'trends', now)
    # Nine weeks must use a shared scale and publication vintage.
    groups = {}
    for row in trends:
        key = row['symbol'], row['payload']['scale_id'], stamp(row['available_at'])
        groups.setdefault(key, {})[row['period']] = row
    candidates = sorted(groups.items(), key=lambda item: item[0][2], reverse=True)
    handled, inserted = set(), 0
    for (symbol, scale, _), by_week in candidates:
        if symbol in handled:
            continue
        required_weeks = pd.date_range(week - pd.Timedelta(weeks=8), week, freq='W-SUN')
        window = [by_week.get(w.date().isoformat()) for w in required_weeks]
        if any(r is None for r in window):
            continue
        values = [r['payload']['interest'] for r in window]
        baseline = np.mean(values[:-1])
        if baseline < 5:
            continue
        prior_days = closes.index[closes.index < week][-21:]
        stock = [prices.get((symbol, d.date().isoformat())) for d in prior_days]
        spy = [prices.get(('SPY', d.date().isoformat())) for d in prior_days]
        if len(stock) < 21 or any(r is None for r in stock + spy):
            continue
        cap_records = [r for (s, _), r in caps.items() if s == symbol and utc(r['observed_at']) >= now - timedelta(days=7)]
        if not cap_records:
            continue
        cap = max(cap_records, key=lambda r: utc(r['observed_at']))
        group = size_of(cap['payload']['market_cap_usd'])
        if group not in SIZES:
            continue
        close = np.array([r['payload']['adj_close'] for r in stock])
        volume = np.array([r['payload']['volume'] for r in stock])
        if volume[-10:-5].mean() <= 0:
            continue
        payload = dict(pre_return=close[-1] / close[-6] - 1,
                       pre_return_4w=close[-1] / close[-21] - 1,
                       volume_ratio=volume[-5:].mean() / volume[-10:-5].mean(),
                       ratio=values[-1] / baseline, scale_id=scale)
        ids = [r['id'] for r in window + stock + spy + [cap]]
        with store.transaction():
            cursor = store.execute('INSERT INTO feature_snapshots(id,symbol,week,issued_at,entry_date,exit_date,payload,evidence_ids,cap_group) '
                'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(symbol,week) DO NOTHING',
                (str(uuid.uuid4()), symbol, week.date().isoformat(), stamp(now), future.index[0].date().isoformat(),
                 future.index[5].date().isoformat(), encoded(payload), encoded(ids), group))
            inserted += cursor.rowcount
        handled.add(symbol)
    return inserted


def mature_outcomes(store, now):
    prices = latest(model_rows(store, 'prices', now))
    pending = store.rows('SELECT f.* FROM feature_snapshots f LEFT JOIN outcomes o ON f.id=o.snapshot_id WHERE o.snapshot_id IS NULL')
    for row in pending:
        points = [prices.get((s, d)) for s in (row['symbol'], 'SPY') for d in (row['entry_date'], row['exit_date'])]
        if any(r is None for r in points):
            continue
        values = [r['payload']['adj_close'] for r in points]
        excess = values[1] / values[0] - values[3] / values[2]
        with store.transaction():
            store.execute('INSERT INTO outcomes(snapshot_id,available_at,excess,evidence_ids) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                          (row['id'], stamp(now), excess, encoded([r['id'] for r in points])))


def fit(train):
    pipeline = make_pipeline(StandardScaler(), LogisticRegression(C=1, max_iter=1000, random_state=42))
    return pipeline.fit(train[FEATURES], train.excess.gt(0).astype(int))


def train_and_validate(frame, group):
    selected = frame[frame.cap_group.eq(group)] if not frame.empty else frame
    specialized = (len(selected) >= 100 and selected.week.nunique() >= 52
                   and selected.symbol.nunique() >= 5 and selected.excess.gt(0).nunique() == 2)
    train = selected if specialized else frame
    scope = '규모별 모형' if specialized else '공통 모형'
    metadata = dict(train_rows=len(train), train_weeks=train.week.nunique() if len(train) else 0,
                    train_symbols=train.symbol.nunique() if len(train) else 0,
                    classes=train.excess.gt(0).nunique() if len(train) else 0,
                    point_in_time=True, test_rows=0, test_weeks=0, brier=None, baseline_brier=None)
    if metadata['train_weeks'] < 52 or metadata['train_rows'] < 100 or metadata['classes'] < 2:
        return None, metadata, scope
    evaluated = []
    for week, test in train.groupby('week', sort=True):
        before = train[(train.week < week) & (train.outcome_at < test.issued_at.min())]
        if before.week.nunique() < 52 or len(before) < 100 or before.excess.gt(0).nunique() < 2:
            continue
        if specialized and before.symbol.nunique() < 5:
            continue
        p = fit(before).predict_proba(test[FEATURES])[:, 1]
        evaluated.extend((week, int(actual > 0), float(prob), float(before.excess.gt(0).mean()))
                         for actual, prob in zip(test.excess, p))
    if evaluated:
        metadata.update(test_rows=len(evaluated), test_weeks=len({r[0] for r in evaluated}),
            brier=float(brier_score_loss([r[1] for r in evaluated], [r[2] for r in evaluated])),
            baseline_brier=float(brier_score_loss([r[1] for r in evaluated], [r[3] for r in evaluated])))
    return (fit(train) if not validation_reasons(metadata) else None), metadata, scope


def run_forecasts(store, now):
    mature_outcomes(store, now)
    freeze_features(store, now)
    rows = store.rows('SELECT f.*,o.excess,o.available_at AS outcome_at FROM feature_snapshots f JOIN outcomes o ON f.id=o.snapshot_id WHERE o.available_at<%s', (stamp(now),))
    frame = pd.DataFrame([{**row, **row['payload'], 'issued_at': utc(row['issued_at']), 'outcome_at': utc(row['outcome_at'])} for row in rows],
                         columns=['symbol', 'week', 'issued_at', 'outcome_at', 'cap_group', 'excess', *FEATURES])
    pending = store.rows('SELECT f.* FROM feature_snapshots f LEFT JOIN forecasts p ON f.id=p.snapshot_id WHERE p.snapshot_id IS NULL')
    for snapshot in pending:
        entry_close = sessions(snapshot['entry_date'], snapshot['entry_date']).iloc[0]
        if now >= entry_close.to_pydatetime():
            continue
        history = frame[frame.week < snapshot['week']] if len(frame) else frame
        model, validation, scope = train_and_validate(history, snapshot['cap_group'])
        probability = None
        if model is not None:
            probability = float(model.predict_proba(pd.DataFrame([snapshot['payload']])[FEATURES])[0, 1])
        with store.transaction():
            store.execute('INSERT INTO forecasts(id,snapshot_id,issued_at,expires_at,probability,model_scope,reasons,validation) VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                          (str(uuid.uuid4()), snapshot['id'], stamp(now), entry_close.isoformat(), probability,
                           scope, encoded(validation_reasons(validation)), encoded(validation)))
