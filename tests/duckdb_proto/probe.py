#!/usr/bin/env python3
"""Validate reader.py output against duckdb-python for every fixture.

Runs the prototype reader and, through the matching duckdb-python interpreter,
compares table list, column names/types, and every row (values cast to VARCHAR
in DuckDB).  stdlib only: duckdb lives in a subprocess.
"""
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import reader  # noqa: E402

PY140 = "/home/garrett/workspace/goose/.venv-gt/bin/python"
PY155 = "/home/garrett/workspace/cfbdlt/.venv/bin/python"

EXPECT_SCRIPT = r"""
import json, sys, duckdb
path = sys.argv[1]
con = duckdb.connect(path, read_only=True)
out = {}
tables = [r[0] for r in con.execute(
    "SELECT table_name FROM information_schema.tables "
    "WHERE table_schema='main' ORDER BY table_name").fetchall()]
for t in tables:
    cols = [(r[0], r[1]) for r in con.execute(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_schema='main' AND table_name=? ORDER BY ordinal_position",
        [t]).fetchall()]
    names = ", ".join('"' + c[0].replace('"', '""') + '"' for c in cols)
    rows = con.execute(f'SELECT {names} FROM "{t}"').fetchall()
    rows = [[None if v is None else ('true' if v is True else 'false' if v is False else str(v))
             for v in row] for row in rows]
    out[t] = {"columns": cols, "rows": rows}
print(json.dumps(out))
"""


def expected(fixture, py):
    res = subprocess.run([py, "-c", EXPECT_SCRIPT, fixture],
                         capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def canon(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        # DuckDB VARCHAR cast of a double matches Python repr for these values.
        return repr(v)
    return str(v)


def check(fixture, py):
    db = reader.DuckDBFile(fixture)
    entries = [e for e in db.parse_catalog() if e["kind"] == "table"]
    got = {}
    for e in entries:
        info = e["info"]
        cols = [(c["name"], c["type"]["name"]) for c in info["columns"]]
        rows = [[canon(v) for v in row] for row in reader.read_table_rows(db, e)]
        got[info["table"]] = {"columns": cols, "rows": rows}
    want = expected(fixture, py)
    # Normalize DECIMAL(10,2) vs "DECIMAL(10,2)" and spacing.
    def norm_cols(cols):
        return [(n, t.replace(" ", "").upper()) for n, t in cols]

    problems = []
    if sorted(got) != sorted(want):
        problems.append(f"tables got={sorted(got)} want={sorted(want)}")
    for t in sorted(set(got) & set(want)):
        gcols = norm_cols(got[t]["columns"])
        wcols = norm_cols(want[t]["columns"])
        if gcols != wcols:
            problems.append(f"{t} columns got={gcols} want={wcols}")
        if got[t]["rows"] != want[t]["rows"]:
            problems.append(f"{t} rows got={got[t]['rows']} want={want[t]['rows']}")
    return problems


def main():
    fixtures = sorted(glob.glob(os.path.join(HERE, "fixtures", "*.duckdb")))
    failures = 0
    for fx in fixtures:
        base = os.path.basename(fx)
        py = PY155 if "_155" in base else PY140
        try:
            problems = check(fx, py)
        except Exception as exc:
            problems = [f"exception: {exc}"]
        if problems:
            failures += 1
            print(f"FAIL {base}: " + "; ".join(problems))
        else:
            print(f"PASS {base} (duckdb-python {os.path.basename(os.path.dirname(os.path.dirname(py)))})")
    print(f"{len(fixtures) - failures}/{len(fixtures)} fixtures passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
