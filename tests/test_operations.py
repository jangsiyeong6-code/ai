import copy
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from jobs import configure, collect_one
from policy import public_probability, size_of, source_status
from providers import SourceError
from records import insert_records, validate
from seed import seed_demo
from storage import Store

NOW = datetime(2026, 12, 6, 13, tzinfo=timezone.utc)


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.store = Store.for_tests()
        self.store.migrate()
        self.config = configure(self.store)

    def tearDown(self):
        self.store.close()

    def source(self):
        return self.store.rows("SELECT * FROM sources WHERE id='google_trends'")[0]

    def test_real_demo_and_idempotence(self):
        self.assertEqual(seed_demo(self.store), 468)
        self.assertEqual(seed_demo(self.store), 0)
        self.assertEqual(self.store.rows('SELECT count(*) AS n FROM observations')[0]['n'], 468)
        self.assertEqual(source_status(self.source(), NOW), '오래된 자료')

    def test_disabled_source_makes_no_request(self):
        with patch('jobs.ADAPTERS', {'approved_feed': unittest.mock.Mock()}) as adapters:
            self.assertEqual(collect_one(self.store, self.config[0], NOW), 'disabled')
            adapters['approved_feed'].assert_not_called()

    def test_failure_preserves_last_success_and_cooldown(self):
        seed_demo(self.store)
        previous = self.source()['last_success']
        config = {**self.config[0], 'collection_enabled': True, 'approval_ref': 'test-only'}
        with patch.dict('jobs.ADAPTERS', {'approved_feed': unittest.mock.Mock(side_effect=SourceError('rate_limited', 864000))}):
            self.assertEqual(collect_one(self.store, config, NOW), 'failed')
            self.assertEqual(collect_one(self.store, config, NOW + timedelta(hours=1)), 'not_due')
        self.assertEqual(self.source()['last_success'], previous)
        self.assertEqual(self.source()['error_code'], 'rate_limited')

    def test_batch_rejects_before_any_partial_write(self):
        seed_demo(self.store)
        row = self.store.rows('SELECT * FROM observations LIMIT 1')[0]
        config = {**self.config[0], 'collection_enabled': True, 'approval_ref': 'test-only'}
        broken = {**row, 'payload': {**row['payload'], 'interest': 101}}
        with patch.dict('jobs.ADAPTERS', {'approved_feed': lambda *args: [row, broken]}):
            self.assertEqual(collect_one(self.store, config, NOW), 'failed')
        self.assertEqual(self.store.rows('SELECT count(*) AS n FROM observations')[0]['n'], 468)

    def test_future_timestamp_rejected(self):
        seed_demo(self.store)
        row = self.store.rows('SELECT * FROM observations LIMIT 1')[0]
        row['available_at'] = (NOW + timedelta(days=1)).isoformat()
        with self.assertRaises(ValueError):
            validate(row, self.config[0], NOW)

    def test_revised_vintage_preserves_old_row(self):
        seed_demo(self.store)
        row = self.store.rows('SELECT * FROM observations LIMIT 1')[0]
        row['payload']['interest'] += 1
        row['available_at'] = NOW.isoformat()
        new = validate(row, self.config[0], NOW)
        with self.store.transaction():
            self.assertEqual(insert_records(self.store, [new]), 1)
        self.assertEqual(self.store.rows('SELECT count(*) AS n FROM observations')[0]['n'], 469)

    def test_probability_hidden_with_missing_inputs(self):
        forecast = dict(probability=.75, expires_at=(NOW + timedelta(days=1)).isoformat(), reasons=[], validation={})
        value, reasons = public_probability(forecast, self.store.rows('SELECT * FROM sources'), NOW)
        self.assertIsNone(value)
        self.assertTrue(reasons)

    def test_probability_rechecked_after_permission_revocation(self):
        validation = dict(train_rows=300, train_weeks=100, train_symbols=5, classes=2,
                          test_rows=120, test_weeks=20, point_in_time=True, brier=.20, baseline_brier=.25)
        forecast = dict(probability=.61, expires_at=(NOW + timedelta(hours=4)).isoformat(), reasons=[], validation=validation)
        sources = self.store.rows('SELECT * FROM sources')
        for source in sources:
            source.update(last_success=NOW.isoformat(), last_observation=NOW.isoformat(), status='ok')
            source['config'].update(display_allowed=True, model_allowed=True)
        self.assertEqual(public_probability(forecast, sources, NOW)[0], .61)
        sources[0]['config']['model_allowed'] = False
        self.assertIsNone(public_probability(forecast, sources, NOW)[0])
        sources[0]['config']['model_allowed'] = True
        forecast['validation']['brier'] = .26
        self.assertIsNone(public_probability(forecast, sources, NOW)[0])

    def test_size_boundaries(self):
        self.assertEqual(size_of(250_000_000), '소형주')
        self.assertEqual(size_of(2_000_000_000), '중형주')
        self.assertEqual(size_of(10_000_000_000), '대형주')


if __name__ == '__main__':
    unittest.main()
