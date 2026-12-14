"""Import an offline SQLite snapshot into an empty, app-created Postgres schema."""
import collections
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path


def quote(name):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", name):
        raise ValueError("Unexpected SQL identifier")
    return f'"{name}"'


def pg(sql):
    result = subprocess.run(
        ["docker", "exec", "-i", "newapi-si-postgres", "psql", "-XqAt",
         "-v", "ON_ERROR_STOP=1", "-U", "newapi", "-d", database],
        input=sql.encode(), capture_output=True,
    )
    if result.returncode:
        # COPY errors can contain cell values. Never print raw database errors.
        context = re.search(rb"COPY (\w+), line (\d+)", result.stderr)
        raise RuntimeError("Postgres import failed" + (": " + context[0].decode() if context else ""))
    return result.stdout.decode().split("\n")[:-1]


def copy_cell(value):
    if value is None:
        return r"\N"
    if isinstance(value, bytes):
        value = r"\x" + value.hex()
    return (str(value).replace("\\", "\\\\").replace("\t", "\\t")
            .replace("\r", "\\r").replace("\n", "\\n"))


def normalized(value, kind):
    if value is None:
        return None
    if kind == "boolean":
        if str(value) not in ("true", "false", "1", "0"):
            raise ValueError("Invalid boolean")
        return str(value) in ("true", "1")
    if kind in ("real", "double precision", "numeric"):
        return Decimal(str(value))
    if kind == "timestamp with time zone":
        # SQLite stores Go's sub-microsecond digits. PostgreSQL rounds to
        # microseconds and renders the same instant in the session time zone.
        instant = datetime.fromisoformat(value)
        fraction = re.search(r"\.(\d+)", value)
        if fraction:
            micros = round(Decimal("0." + fraction[1]) * 1_000_000)
            instant = instant.replace(microsecond=0) + timedelta(microseconds=micros)
        return instant
    if kind == "bytea" and isinstance(value, bytes):
        return r"\x" + value.hex()
    if kind in ("json", "jsonb"):
        return json.dumps(json.loads(value), sort_keys=True)
    return str(value)


if len(sys.argv) != 3 or sys.argv[2] not in ("newapi", "rehearsal"):
    sys.exit("Usage: python3 import-sqlite.py SNAPSHOT {newapi|rehearsal}")
database = sys.argv[2]
source = sqlite3.connect(Path(sys.argv[1]).resolve().as_uri() + "?mode=ro", uri=True)
source.execute("BEGIN")
if source.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
    sys.exit("SQLite integrity check failed")
tables = {row[0] for row in source.execute(
    "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
sequences = dict(source.execute("SELECT name,seq FROM sqlite_sequence"))
columns = collections.defaultdict(dict)
for line in pg("""
    SELECT json_build_array(table_name, column_name, data_type,
        pg_get_serial_sequence(format('public.%I', table_name), column_name))
    FROM information_schema.columns WHERE table_schema='public' ORDER BY ordinal_position;
"""):
    table, column, kind, sequence = json.loads(line)
    columns[table][column] = (kind, sequence)
if tables != columns.keys():
    sys.exit(f"Table mismatch: {sorted(tables ^ columns.keys())}")

sql = ["BEGIN;", "SET LOCAL search_path = public;"]
checks = []
expected = {}
for table in sorted(tables):
    name = quote(table)
    fields = columns[table]
    keys = {row[1] for row in source.execute(f"PRAGMA table_info({name})")}
    if keys != fields.keys():
        sys.exit(f"Column mismatch: {table} {sorted(keys ^ fields.keys())}")
    names = ", ".join(map(quote, fields))
    rows = source.execute(f"SELECT {names} FROM {name}").fetchall()
    expected[table] = rows
    sql.extend([
        f"LOCK TABLE {name} IN ACCESS EXCLUSIVE MODE;",
        f"DO $$ BEGIN IF EXISTS (SELECT FROM {name}) THEN RAISE EXCEPTION 'nonempty'; END IF; END $$;",
        f"COPY {name} ({names}) FROM STDIN;",
    ])
    sql.extend("\t".join(map(copy_cell, row)) for row in rows)
    sql.append(r"\.")
    for col, (_, seq) in fields.items():
        if seq:
            high = max([int(sequences.get(table, 0))] + [int(row[list(fields).index(col)]) for row in rows])
            if high > 0:
                sql.append(f"SELECT setval(pg_get_serial_sequence('{name}', '{col}'), {high}, true);")
    text_fields = ", ".join(quote(col) + "::text" for col in fields)
    checks.append(f"SELECT json_build_array('{table}', {text_fields}) FROM {name};")
sql.append("COMMIT;")
pg("\n".join(sql) + "\n")
actual = collections.defaultdict(list)
for line in pg("\n".join(checks)):
    table, *row = json.loads(line)
    actual[table].append(row)
for table, rows in expected.items():
    kinds = [kind for kind, _ in columns[table].values()]

    def values(data):
        return collections.Counter(tuple(normalized(v, k) for v, k in zip(row, kinds, strict=True))
                                   for row in data)

    if values(rows) != values(actual[table]):
        sys.exit(f"Readback mismatch: {table}")
    if rows:
        print(table, len(rows))
print(f"Verified {len(tables)} tables, {sum(map(len, expected.values()))} rows, SQLite {sqlite3.sqlite_version}")
