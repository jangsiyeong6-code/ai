"""CI-only integration against an isolated, explicitly named test database."""
import os
import unittest
from unittest.mock import patch
from storage import Store
from jobs import configure
from seed import seed_demo


@unittest.skipUnless(os.environ.get('TEST_DATABASE_URL'), 'PostgreSQL test service not configured')
class PostgresTests(unittest.TestCase):
    def test_migration_seed_and_readonly(self):
        url = os.environ['TEST_DATABASE_URL']
        if 'signalscope_test' not in url:
            self.fail('isolated_test_database_required')
        with patch.dict(os.environ, DATABASE_URL=url, DATABASE_READ_URL=url):
            store = Store.connect()
            try:
                store.migrate()
                configure(store)
                seed_demo(store)
                seed_demo(store)
                self.assertEqual(store.rows('SELECT count(*) AS n FROM observations')[0]['n'], 468)
                with store.collector_lock() as locked:
                    self.assertTrue(locked)
            finally:
                store.close()
            reader = Store.connect(readonly=True)
            try:
                import psycopg
                with self.assertRaises(psycopg.errors.ReadOnlySqlTransaction):
                    reader.execute("UPDATE sources SET status='test'")
            finally:
                reader.close()
