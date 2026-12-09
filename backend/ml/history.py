"""Byte-exact fitted-history reads from the immutable MySQL release."""
from contextlib import contextmanager
from hashlib import sha256
import json
import struct

from pymysql.cursors import SSCursor

from backend.database.connection import read_snapshot, transaction
from backend.ml.release import LOOKUP_LEVELS, MANIFEST_SHA, MODEL_ID, VERSION

MYSQL_ROWS = """SELECT level,lookup_key,available,ordinal,observation_count,severity_total,high_count
                FROM ml_fitted_history WHERE model_version_id=%s
                ORDER BY level,lookup_key,available DESC,ordinal DESC"""

LOOKUP = """SELECT /*+ MAX_EXECUTION_TIME(4000) */ input.position, matched.observation_count,
                   matched.severity_total, matched.high_count
            FROM JSON_TABLE(%s, '$[*]' COLUMNS(position FOR ORDINALITY,
                hex_key VARCHAR(1024) PATH '$[0]' ERROR ON ERROR,
                tick BIGINT PATH '$[1]' ERROR ON ERROR)) AS input
            LEFT JOIN LATERAL (
                SELECT observation_count,severity_total,high_count FROM ml_fitted_history
                WHERE model_version_id=%s AND level=%s AND lookup_key=UNHEX(input.hex_key)
                    AND available < input.tick
                ORDER BY available DESC,ordinal DESC LIMIT 1
            ) AS matched ON TRUE"""


class Summary:
    """Unambiguous length-prefixed binary serialization in storage key order."""

    def __init__(self):
        self.counts = dict.fromkeys(LOOKUP_LEVELS, 0)
        self.stats = {level: [0, 0, 0] for level in LOOKUP_LEVELS}
        self.hashes = {level: sha256() for level in LOOKUP_LEVELS}
        self.full = sha256()
        self.previous = None

    def append(self, row):
        level, key, available, ordinal, count, total, high = row
        label = level.decode("utf-8")
        identity = level, key, -available, -ordinal
        if (label not in self.counts or len(key) > 512 or min(count, total, high, ordinal) < 0
                or (self.previous is not None and identity <= self.previous)):
            raise ValueError("Fitted lookup has an invalid or duplicate ordered row")
        self.previous = identity
        data = (struct.pack(">HH", len(level), len(key)) + level + key
                + struct.pack(">5q", available, ordinal, count, total, high))
        self.full.update(data)
        self.hashes[label].update(data)
        self.counts[label] += 1
        for index, value in enumerate((count, total, high)):
            self.stats[label][index] += value

    def result(self):
        return {"rows": sum(self.counts.values()), "sha256": self.full.hexdigest(),
                "levels": {level: {"rows": count, "sha256": self.hashes[level].hexdigest(),
                                   "sum_count_total_high": self.stats[level]}
                           for level, count in self.counts.items()}}


def model_version(db):
    db.execute("SELECT id,manifest_sha256 FROM ml_model_versions WHERE model_key=%s AND release_version=%s",
               (MODEL_ID, VERSION))
    row = db.fetchone()
    if row and row["manifest_sha256"] != MANIFEST_SHA:
        raise ValueError("MySQL model release digest differs from the pinned release")
    return row["id"] if row else None


def summarize_mysql(db, model_id):
    summary = Summary()
    with db.connection.cursor(SSCursor) as rows:
        rows.execute(MYSQL_ROWS, (model_id,))
        for row in rows:
            summary.append(row)
    return summary.result()


class MySQLHistory:
    def __init__(self, settings, model_id):
        self.settings = settings
        self.model_id = model_id

    @contextmanager
    def snapshot(self):
        with transaction(self.settings) as db:
            read_snapshot(db)
            yield Lookup(db, self.model_id)


class Lookup:
    def __init__(self, db, model_id):
        self.db = db
        self.model_id = model_id

    def lookup(self, level, keys, timestamps):
        import numpy as np

        output = np.zeros((len(keys), 3), dtype=np.float64)
        pending = []
        for position, (key, timestamp) in enumerate(zip(keys, timestamps, strict=True)):
            encoded = key.encode("utf-8")
            if len(encoded) <= 512:
                pending.append((position, encoded.hex(), int(timestamp)))
            if len(pending) == 512:
                self.batch(level, pending, output)
                pending.clear()
        if pending:
            self.batch(level, pending, output)
        return output.T

    def batch(self, level, entries, output):
        values = json.dumps([item[1:] for item in entries], separators=(",", ":"))
        self.db.execute(LOOKUP, (values, self.model_id, level.encode("utf-8")))
        for row in self.db.fetchall():
            if row["observation_count"] is not None:
                index = entries[row["position"] - 1][0]
                output[index] = row["observation_count"], row["severity_total"], row["high_count"]
