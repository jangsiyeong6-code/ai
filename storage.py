"""PostgreSQL persistence. SQLite exists only in explicit isolated tests."""
import json
import os
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, connection, testing=False):
        self.connection = connection
        self.testing = testing

    @classmethod
    def connect(cls, readonly=False):
        import psycopg
        from psycopg.rows import dict_row
        key = 'DATABASE_READ_URL' if readonly else 'DATABASE_URL'
        url = os.environ.get(key)
        if not url or not url.startswith(('postgres://', 'postgresql://')):
            raise RuntimeError(f'{key} PostgreSQL connection is required')
        connection = psycopg.connect(url, row_factory=dict_row, connect_timeout=10,
                                    autocommit=True)
        if readonly:
            connection.execute('SET default_transaction_read_only = on')
        return cls(connection)

    @classmethod
    def for_tests(cls):
        import sqlite3
        connection = sqlite3.connect(':memory:', check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        return cls(connection, testing=True)

    def execute(self, sql, parameters=()):
        if self.testing:
            sql = sql.replace('%s', '?').replace('::jsonb', '')
        return self.connection.execute(sql, parameters)

    def rows(self, sql, parameters=()):
        result = [dict(row) for row in self.execute(sql, parameters).fetchall()]
        for row in result:
            for name in ('config', 'payload', 'evidence_ids', 'reasons', 'validation'):
                if isinstance(row.get(name), str):
                    row[name] = json.loads(row[name])
        return result

    def migrate(self):
        for statement in Path(__file__).with_name('schema.sql').read_text().split(';'):
            if statement.strip():
                self.execute(statement)
        if self.testing:
            self.connection.commit()

    @contextmanager
    def transaction(self):
        if self.testing:
            with self.connection:
                yield
        else:
            with self.connection.transaction():
                yield

    @contextmanager
    def collector_lock(self):
        if self.testing:
            yield True
            return
        locked = self.rows('SELECT pg_try_advisory_lock(72461006) AS locked')[0]['locked']
        try:
            yield locked
        finally:
            if locked:
                self.execute('SELECT pg_advisory_unlock(72461006)')

    def close(self):
        self.connection.close()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
