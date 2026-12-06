import unittest
from datetime import datetime, timezone
import pandas as pd
from jobs import configure
from forecasting import freeze_features, model_rows, run_forecasts, sessions
from records import insert_records, validate, stamp
from storage import Store, encoded

NOW = datetime(2026, 12, 6, 13, tzinfo=timezone.utc)


class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.store = Store.for_tests()
        self.store.migrate()
        self.configs = {c['id']: c for c in configure(self.store)}
        for config in self.configs.values():
            config['model_allowed'] = True
            self.store.execute('UPDATE sources SET config=%s WHERE id=%s', (encoded(config), config['id']))
        self.store.connection.commit()

    def tearDown(self):
        self.store.close()

    def populate(self, split_scale=False):
        records = []
        for i, day in enumerate(pd.date_range('2026-10-04', periods=9, freq='W-SUN')):
            row = dict(kind='trends', symbol='AMD', period=day.date().isoformat(),
                       observed_at=(day + pd.Timedelta(days=7)).tz_localize('America/New_York').isoformat(),
                       available_at=stamp(NOW), point_in_time=True,
                       payload=dict(interest=20, scale_id='different' if split_scale and i == 0 else 'common', scale_type='index_0_100'))
            records.append(validate(row, self.configs['google_trends'], NOW))
        for symbol in ('AMD', 'SPY'):
            for i, (day, close) in enumerate(sessions('2026-10-10', '2026-11-27').items()):
                row = dict(kind='prices', symbol=symbol, period=day.date().isoformat(),
                           observed_at=close.isoformat(), available_at=stamp(NOW), point_in_time=True,
                           payload=dict(adj_close=100+i, volume=1000+i, price_type='adjusted_close'))
                records.append(validate(row, self.configs['prices'], NOW))
        row = dict(kind='market_caps', symbol='AMD', period='2026-12-04',
                   observed_at='2026-12-04T21:00:00Z', available_at=stamp(NOW), point_in_time=True,
                   payload={'market_cap_usd': 50_000_000_000})
        records.append(validate(row, self.configs['market_caps'], NOW))
        with self.store.transaction():
            insert_records(self.store, records)

    def test_freeze_features_once_and_hide_untrained_probability(self):
        self.populate()
        self.assertEqual(freeze_features(self.store, NOW), 1)
        self.assertEqual(freeze_features(self.store, NOW), 0)
        row = self.store.rows('SELECT * FROM feature_snapshots')[0]
        self.assertEqual(row['entry_date'], '2026-12-07')
        self.assertEqual(row['exit_date'], '2026-12-14')
        self.assertEqual(row['cap_group'], '대형주')
        run_forecasts(self.store, NOW)
        forecast = self.store.rows('SELECT * FROM forecasts')[0]
        self.assertIsNone(forecast['probability'])
        self.assertTrue(forecast['reasons'])

    def test_different_trends_scales_cannot_mix(self):
        self.populate(split_scale=True)
        self.assertEqual(freeze_features(self.store, NOW), 0)

    def test_archive_excluded_from_operational_training(self):
        from seed import seed_demo
        seed_demo(self.store)
        self.assertEqual(model_rows(self.store, 'trends', NOW), [])

    def test_late_issue_cannot_change_entry_horizon(self):
        self.populate()
        late = datetime(2026, 12, 8, 13, tzinfo=timezone.utc)
        self.assertEqual(freeze_features(self.store, late), 0)
