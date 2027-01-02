"""
The SQL for the timeseries database, as plain text, for SQLite and PostgreSQL.

Kept apart from the code that runs it so it can be tested against a real SQLite
database without SQLAlchemy. The PostgreSQL versions differ only where they must:
the table's column types, how a duplicate is ignored, and how a time is cut into buckets.

One table, trend_samples, narrow on purpose (it grows fastest of anything):

    point_id   points.id. No foreign key: this database is not the one holding `points`
    time       the time of the reading, in UTC
    value      a number. On/off is 0 and 1. Text is never trended
    PRIMARY KEY (point_id, time)     one sample per point per instant; a repeat is ignored

On PostgreSQL with TimescaleDB it is made a hypertable, partitioned by time. The
primary key includes `time`, as Timescale requires. Without the extension it is an
ordinary table and everything still works.

Statements use :name parameters, which SQLAlchemy's text() and sqlite3 both accept.
"""

from __future__ import annotations

from datetime import datetime, timezone

TABLE = "trend_samples"

# SQLite has no time type. Times are kept as text in a fixed-width UTC format, so that
# sorting the text sorts the times. It is also the format SQLAlchemy itself uses for DateTime.
SQLITE_TIME_FORMAT = "%Y-%m-%d %H:%M:%S.%f"


# ---- times ----------------------------------------------------------------------------


def to_db_time(dialect: str, when: datetime) -> str | datetime:
    """A time as the database wants it: text for SQLite, a timezone-aware datetime for PostgreSQL."""
    if when.tzinfo is None:
        raise ValueError("Naive datetime: use a timezone-aware datetime")
    when = when.astimezone(timezone.utc)
    return when.strftime(SQLITE_TIME_FORMAT) if dialect == "sqlite" else when


def from_db_time(value: str | datetime) -> datetime:
    """A time from the database, as a timezone-aware UTC datetime."""
    if isinstance(value, str):
        value = datetime.strptime(value, SQLITE_TIME_FORMAT)
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def from_db_bucket(value: int | float | datetime | str) -> datetime:
    """The start of a bucket: SQLite gives seconds since 1970, PostgreSQL a timestamp."""
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    if isinstance(value, str):  # SQLite can hand numbers back as text
        return datetime.fromtimestamp(float(value), timezone.utc)
    return from_db_time(value)


# ---- creating the table ---------------------------------------------------------------

_CREATE_SQLITE = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    point_id INTEGER NOT NULL,
    time TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (point_id, time)
) WITHOUT ROWID
"""

_CREATE_POSTGRESQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    point_id integer NOT NULL,
    time timestamptz NOT NULL,
    value double precision NOT NULL,
    PRIMARY KEY (point_id, time)
)
"""


def create_table(dialect: str) -> str:
    return _CREATE_SQLITE if dialect == "sqlite" else _CREATE_POSTGRESQL


# TimescaleDB, PostgreSQL only. Each is run on its own, so that a failure does not spoil the others.
TIMESCALE_INSTALLED = "SELECT 1 FROM pg_extension WHERE extname = 'timescaledb'"
TIMESCALE_INSTALL = "CREATE EXTENSION IF NOT EXISTS timescaledb"
MAKE_HYPERTABLE = (
    f"SELECT create_hypertable('{TABLE}', 'time', chunk_time_interval => INTERVAL '7 days', "
    "if_not_exists => TRUE, migrate_data => TRUE)"
)

# ---- writing ----------------------------------------------------------------------------

_INSERT_SQLITE = f"INSERT OR IGNORE INTO {TABLE} (point_id, time, value) VALUES (:point_id, :time, :value)"
_INSERT_POSTGRESQL = (
    f"INSERT INTO {TABLE} (point_id, time, value) VALUES (:point_id, :time, :value) "
    "ON CONFLICT (point_id, time) DO NOTHING"
)


def insert(dialect: str) -> str:
    return _INSERT_SQLITE if dialect == "sqlite" else _INSERT_POSTGRESQL


DELETE_POINT = f"DELETE FROM {TABLE} WHERE point_id = :point_id"

# ---- reading ------------------------------------------------------------------------------

# start is inclusive and end is exclusive, so ranges that meet do not share a sample
RANGE = (
    f"SELECT time, value FROM {TABLE} "
    "WHERE point_id = :point_id AND time >= :start AND time < :end "
    "ORDER BY time LIMIT :limit"
)

LATEST = f"SELECT time, value FROM {TABLE} WHERE point_id = :point_id ORDER BY time DESC LIMIT 1"

BOUNDS = f"SELECT MIN(time), MAX(time) FROM {TABLE} WHERE point_id = :point_id"

_BUCKETS_SQLITE = (
    "SELECT CAST(strftime('%s', time) AS INTEGER) / :bucket * :bucket AS bucket_start, "
    f"AVG(value), MIN(value), MAX(value), COUNT(*) FROM {TABLE} "
    "WHERE point_id = :point_id AND time >= :start AND time < :end "
    "GROUP BY bucket_start ORDER BY bucket_start LIMIT :limit"
)

# to_timestamp(floor(epoch / n) * n) cuts time into n-second buckets on plain PostgreSQL;
# the casts tell PostgreSQL what type the parameter is.
_BUCKETS_POSTGRESQL = (
    "SELECT to_timestamp(floor(extract(epoch FROM time) / CAST(:bucket AS double precision)) "
    "* CAST(:bucket AS double precision)) AS bucket_start, "
    f"avg(value), min(value), max(value), count(*) FROM {TABLE} "
    "WHERE point_id = :point_id AND time >= :start AND time < :end "
    "GROUP BY bucket_start ORDER BY bucket_start LIMIT :limit"
)


def buckets(dialect: str) -> str:
    """Samples summarised (average, lowest, highest, count) in :bucket-second stretches."""
    return _BUCKETS_SQLITE if dialect == "sqlite" else _BUCKETS_POSTGRESQL
