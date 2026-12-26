#!/usr/bin/env python3
"""File-persistence guard tests for the CLI backend (storage-persistence lane).

Covers:
- our write attempt on an oracle DB with a non-main schema must fail cleanly
  (qualified name resolves) and leave the file byte-identical, with no WAL
  written (oracle still replays);
- oracle table/column comments are refused before rewriting the file, leaving
  the file byte-identical and the comments intact;
- constraints / DEFAULT / GENERATED / enum / oversized-row-group statements
  fail cleanly on file DBs and leave no WAL or committed rows behind;
- a failed persist restores the in-memory session catalog (no ghost view,
  next persisted write succeeds);
- a reopened oracle DB view binds as a query body (SELECT works, metadata has
  one wrapper and the right column count) and VACUUM matches the oracle error.

Usage: python3 tests/persist_guards.py [--bin PATH] [--oracle-cli PATH]
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_BIN = os.environ.get("BLOODDUCK_BIN", os.path.join(REPO, "bloodduck-bin"))
DEFAULT_ORACLE = os.environ.get(
    "DUCKDB_ORACLE_CLI",
    os.path.expanduser("~/.hermes/cache/scratch/duckdb-cli/duckdb"),
)


def run(bin_path, args, stdin=None, timeout=120):
    return subprocess.run(
        [bin_path, "-no-agent", *args], input=stdin, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
    )


def oracle(args, timeout=60):
    return run(ORACLE, ["-no-agent", *args], timeout=timeout)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def wal_path(path):
    return path + ".wal"


def check_fail_clean(p, name, expect):
    assert p.returncode != 0, f"{name}: expected failure, got rc=0 stdout={p.stdout[:200]!r}"
    ok_prefix = p.stderr.startswith("Error:") or re.match(r"^[A-Za-z][A-Za-z ]*Error:", p.stderr) is not None
    assert ok_prefix, f"{name}: stderr lacks error prefix: {p.stderr[:200]!r}"
    assert "blood trap" not in p.stderr and "SIGSEGV" not in p.stderr, f"{name}: trapped"
    assert expect in p.stderr, f"{name}: missing {expect!r} in {p.stderr[:300]!r}"


def test_nonmain_schema_refused(td):
    if not ORACLE:
        print("SKIP nonmain_schema_refused (no oracle CLI)")
        return
    path = os.path.join(td, "nonmain.duckdb")
    p = oracle([path, "-c", "CREATE SCHEMA s; CREATE TABLE s.u(a INT); INSERT INTO s.u VALUES (1);"])
    assert p.returncode == 0, p.stderr
    q = run(BIN, [path, "-c", "SELECT a FROM s.u;"])
    assert q.returncode == 0 and "1" in q.stdout, f"qualified read failed: {q.stderr} {q.stdout}"
    before = sha(path)
    p = run(BIN, [path, "-c", "INSERT INTO s.u VALUES (2);"])
    check_fail_clean(p, "nonmain_schema_refused", "persistence of non-main schemas is not supported")
    assert not os.path.exists(wal_path(path)), "refused write must not leave a .wal"
    assert sha(path) == before, "refused write must not modify the database file"
    q = oracle([path, "-c", "SELECT a FROM s.u"])
    assert q.returncode == 0 and "1" in q.stdout, f"oracle replay failed: {q.stderr} {q.stdout}"
    assert not re.search(r"│\s+2\s+│", q.stdout), f"unexpected row after refused write: {q.stdout}"


def test_oracle_comments_refused(td):
    if not ORACLE:
        print("SKIP oracle_comments_refused (no oracle CLI)")
        return
    path = os.path.join(td, "comments.duckdb")
    p = oracle([path, "-c",
                "CREATE TABLE t(a INT); COMMENT ON COLUMN t.a IS 'hi'; "
                "COMMENT ON TABLE t IS 'tab'; INSERT INTO t VALUES (1);"])
    assert p.returncode == 0, p.stderr
    before = sha(path)
    p = run(BIN, [path, "-c", "INSERT INTO t VALUES (2);"])
    check_fail_clean(p, "oracle_comments_refused",
                     "persistence of table/column comments is not supported")
    assert not os.path.exists(wal_path(path)), "refused write must not leave a .wal"
    assert sha(path) == before, "refused write must not modify the database file"
    q = oracle([path, "-c",
                "SELECT comment FROM duckdb_columns() WHERE table_name='t' AND column_name='a';"])
    assert q.returncode == 0 and "hi" in q.stdout, f"column comment lost: {q.stderr} {q.stdout}"
    q = oracle([path, "-c", "SELECT comment FROM duckdb_tables() WHERE table_name='t';"])
    assert q.returncode == 0 and "tab" in q.stdout, f"table comment lost: {q.stderr} {q.stdout}"
    q = oracle([path, "-c", "SELECT * FROM t;"])
    assert q.returncode == 0 and "1" in q.stdout and not re.search(r"│\s+2\s+│", q.stdout), q.stdout


def test_constraint_refused(td):
    path = os.path.join(td, "constraints.duckdb")
    p = run(BIN, [path, "-c",
                  "CREATE TABLE t(a INTEGER PRIMARY KEY, b INTEGER UNIQUE, "
                  "c INTEGER NOT NULL, d INTEGER CHECK (d > 0));"])
    check_fail_clean(p, "constraints", "persistence of table constraints is not supported")
    assert not os.path.exists(wal_path(path)), "failed CREATE TABLE must not leave a .wal"
    if ORACLE:
        q = oracle([path, "-c", "SELECT count(*) FROM duckdb_tables() WHERE table_name='t'"])
        assert q.returncode == 0 and "0" in q.stdout, f"table leaked to disk: {q.stdout}"


def test_default_generated_refused(td):
    for tag, sql, expect in (
        ("default", "CREATE TABLE t(a INT DEFAULT 5);",
         "persistence of column DEFAULT values is not supported"),
        ("generated", "CREATE TABLE t(a INT GENERATED ALWAYS AS (1));",
         "persistence of GENERATED columns is not supported"),
    ):
        path = os.path.join(td, tag + ".duckdb")
        p = run(BIN, [path, "-c", sql])
        check_fail_clean(p, tag, expect)
        assert not os.path.exists(wal_path(path)), f"{tag}: failed CREATE must not leave a .wal"


def test_enum_refused(td):
    path = os.path.join(td, "enum.duckdb")
    p = run(BIN, [path, "-c", "CREATE TYPE mood AS ENUM ('a','b');"])
    check_fail_clean(p, "enum", "persistence of ENUM types is not supported")
    assert not os.path.exists(wal_path(path)), "failed CREATE TYPE must not leave a .wal"
    if ORACLE:
        q = oracle([path, "-c", "SELECT count(*) FROM duckdb_types() WHERE type_name='mood'"])
        assert q.returncode == 0, q.stderr
        assert "0" in q.stdout, f"enum leaked to disk: {q.stdout}"


def test_large_insert_refused(td):
    path = os.path.join(td, "large.duckdb")
    p = run(BIN, [path, "-c",
                  "CREATE TABLE t(x BIGINT); INSERT INTO t SELECT range FROM range(130000);"])
    check_fail_clean(p, "large_insert", "single row group limit")
    assert not os.path.exists(wal_path(path)), "failed INSERT must not leave a .wal"
    if ORACLE:
        q = oracle([path, "-c", "SELECT count(*) FROM t"])
        assert q.returncode == 0, q.stderr
        assert "0" in q.stdout, f"oversized insert leaked rows: {q.stdout}"


def test_view_base_insert_refused(td):
    if not ORACLE:
        print("SKIP view_base_insert_refused (no oracle CLI)")
        return
    path = os.path.join(td, "viewbase.duckdb")
    p = oracle([path, "-c",
                "CREATE TABLE t(a INT); INSERT INTO t VALUES (1); "
                "CREATE VIEW v AS SELECT * FROM t;"])
    assert p.returncode == 0, p.stderr
    before = sha(path)
    p = run(BIN, [path, "-c", "INSERT INTO t VALUES (2);"])
    check_fail_clean(p, "view_base_insert", "persistence of views is not supported")
    assert not os.path.exists(wal_path(path)), "refused insert must not leave a .wal"
    assert sha(path) == before, "refused insert must not modify the database file"


def test_session_consistency(td):
    path = os.path.join(td, "session.duckdb")
    script = (
        "CREATE TABLE t(a INT);\n"
        "CREATE VIEW v AS SELECT * FROM t;\n"
        "SELECT * FROM v;\n"
        "INSERT INTO t VALUES (1);\n"
        "SELECT count(*) FROM t;\n"
    )
    p = run(BIN, [path], stdin=script)
    assert p.returncode == 1, f"expected rc=1 from earlier errors, got {p.returncode}"
    assert "persistence of views is not supported" in p.stderr, p.stderr
    assert "Table with name v does not exist" in p.stderr, f"ghost view survived failed CREATE: {p.stderr}"
    assert re.search(r"│\s+1\s+│", p.stdout), f"later INSERT/SELECT did not work: {p.stdout}"
    if ORACLE:
        q = oracle([path, "-c", "SELECT count(*) FROM t"])
        assert q.returncode == 0 and "1" in q.stdout, f"session writes not persisted: {q.stderr} {q.stdout}"
        q = oracle([path, "-c", "SELECT count(*) FROM duckdb_views() WHERE view_name='v'"])
        assert q.returncode == 0 and "0" in q.stdout, f"view leaked to disk: {q.stdout}"


def test_large_insert_session_rollback(td):
    path = os.path.join(td, "large_session.duckdb")
    script = (
        "CREATE TABLE t(x BIGINT);\n"
        "INSERT INTO t SELECT range FROM range(130000);\n"
        "SELECT count(*) FROM t;\n"
    )
    p = run(BIN, [path], stdin=script)
    assert p.returncode == 1, p.returncode
    assert "single row group limit" in p.stderr, p.stderr
    assert re.search(r"│\s+0\s+│", p.stdout), f"failed oversized insert stayed visible in session: {p.stdout}"


def test_reopened_view_vacuum(td):
    if not ORACLE:
        print("SKIP reopened_view_vacuum (no oracle CLI)")
        return
    path = os.path.join(td, "vacview.duckdb")
    p = oracle([path, "-c",
                "CREATE TABLE t(a INT); INSERT INTO t VALUES (1); "
                "CREATE VIEW v AS SELECT * FROM t;"])
    assert p.returncode == 0, p.stderr
    p = run(BIN, [path, "-c", "VACUUM v;"])
    check_fail_clean(p, "reopened_view_vacuum", "Can only vacuum or analyze base tables")


def test_reopened_view_select(td):
    if not ORACLE:
        print("SKIP reopened_view_select (no oracle CLI)")
        return
    path = os.path.join(td, "selview.duckdb")
    p = oracle([path, "-c",
                "CREATE TABLE t(a INT, b INT); INSERT INTO t VALUES (1, 2); "
                "CREATE VIEW v AS SELECT * FROM t; "
                "CREATE OR REPLACE VIEW w(x) AS SELECT a FROM t; "
                "CREATE VIEW q AS SELECT 'AS k' AS s, a FROM t;"])
    assert p.returncode == 0, p.stderr
    p = run(BIN, [path, "-c", "SELECT * FROM v;"])
    assert p.returncode == 0, f"reopened view select failed: {p.stderr}"
    assert re.search(r"│\s+a\s+│\s+b\s+│", p.stdout) and re.search(r"│\s+1\s+│\s+2\s+│", p.stdout), p.stdout
    p = run(BIN, [path, "-c", "SELECT x FROM w;"])
    assert p.returncode == 0 and re.search(r"│\s+1\s+│", p.stdout), f"{p.stderr} {p.stdout}"
    p = run(BIN, [path, "-c", "SELECT * FROM q;"])
    assert p.returncode == 0 and "AS k" in p.stdout and re.search(r"│\s+1\s+│", p.stdout), f"{p.stderr} {p.stdout}"
    p = run(BIN, [path, "-c", "SELECT view_name, column_count FROM duckdb_views() "
                              "WHERE view_name IN ('v','w','q') ORDER BY view_name;"])
    assert p.returncode == 0, p.stderr
    for nm, cnt in (("q", 2), ("v", 2), ("w", 1)):
        assert re.search(rf"│\s+{nm}\s+│\s+{cnt}\s+│", p.stdout), f"{nm} column_count: {p.stdout}"
    p = run(BIN, [path, "-c", "SELECT sql FROM duckdb_views() WHERE view_name='v';"])
    assert p.returncode == 0, p.stderr
    assert "CREATE VIEW v AS SELECT * FROM t;" in p.stdout, p.stdout
    assert "CREATE VIEW v AS  CREATE VIEW" not in p.stdout, p.stdout
    p = run(BIN, [path, "-c", "SELECT sql FROM duckdb_views() WHERE view_name='w';"])
    assert p.returncode == 0 and "CREATE VIEW w AS  CREATE VIEW" not in p.stdout, p.stdout


TESTS = [
    ("nonmain_schema_refused", test_nonmain_schema_refused),
    ("oracle_comments_refused", test_oracle_comments_refused),
    ("constraint_refused", test_constraint_refused),
    ("default_generated_refused", test_default_generated_refused),
    ("enum_refused", test_enum_refused),
    ("large_insert_refused", test_large_insert_refused),
    ("view_base_insert_refused", test_view_base_insert_refused),
    ("session_consistency", test_session_consistency),
    ("large_insert_session_rollback", test_large_insert_session_rollback),
    ("reopened_view_vacuum", test_reopened_view_vacuum),
    ("reopened_view_select", test_reopened_view_select),
]


def main():
    global BIN, ORACLE
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bin", default=DEFAULT_BIN)
    ap.add_argument("--oracle-cli", default=DEFAULT_ORACLE)
    args = ap.parse_args()
    BIN = args.bin
    ORACLE = args.oracle_cli if os.path.isfile(args.oracle_cli) else shutil.which("duckdb")
    if not (os.path.isfile(BIN) and os.access(BIN, os.X_OK)):
        print(f"bloodduck binary not found or not executable: {BIN}", file=sys.stderr)
        return 2
    failures = 0
    with tempfile.TemporaryDirectory(prefix="persist-guards-") as td:
        for name, fn in TESTS:
            try:
                fn(td)
                print(f"PASS {name}")
            except AssertionError as e:
                failures += 1
                print(f"FAIL {name}: {e}")
            except Exception as e:  # noqa: BLE001
                failures += 1
                print(f"FAIL {name}: {type(e).__name__}: {e}")
    print(f"persist guards: {len(TESTS) - failures}/{len(TESTS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
