import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


MAX_INTEGER = 2**63 - 1


class BusinessError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def require_positive_integer(value, field):
    if type(value) is not int or not 1 <= value <= MAX_INTEGER:
        raise BusinessError(400, 'invalid_request', f'{field} must be a positive 64-bit integer')


class RehearsalStore:
    def __init__(self, path):
        self.path = Path(path)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        return db

    def initialize(self):
        schema = (Path(__file__).resolve().parent.parent / 'schema.sql').read_text(encoding='utf-8')
        with closing(self._connect()) as db:
            db.executescript('BEGIN IMMEDIATE;\n' + schema + '\nCOMMIT;')

    @contextmanager
    def transaction(self, *, write=True):
        with closing(self._connect()) as db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
