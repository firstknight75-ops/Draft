"""Build an isolated prior schema with recorded inventory fixtures, never downgrade a DB."""
import sqlite3
from contextlib import closing
from rc3.independent.store import SCHEMA


def inventory_database(directory, source, version):
    path = directory / 'brain.sqlite'
    path.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(path)) as target:
        target.executescript(SCHEMA.read_text())
        for number in range(2, version + 1):
            target.executescript(SCHEMA.with_name(f'schema_v{number}.sql').read_text())
        if target.execute('PRAGMA user_version').fetchone()[0] != version:
            raise AssertionError('unexpected fixture schema')
        with target:
            tables = ('evidence', 'decisions', 'journal')
            if version >= 9:
                tables += ('audit_identity', 'audit_links')
            for table in tables:
                for row in source.db.all(f'SELECT * FROM {table}'):
                    params = ','.join('?' for _ in row)
                    target.execute(f'INSERT INTO {table} VALUES ({params})', tuple(row))
