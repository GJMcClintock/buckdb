#!/usr/bin/env python3
"""Run DuckDB sqllogictest .test files through `bloodduck-bin --csv -c`.

Usage:
    python tests/sqllogictest.py [--list-shards] [-k SUBSTR] [--shard-dir DIR]
                                 [--json] [--self-test]
BLOODDUCK_BIN overrides the binary (default: <repo>/bloodduck-bin).
Exit codes: 0 ran (or listed), 2 harness/binary problem.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SHARD_DIR = os.path.join(ROOT, "tests", "slt")
SORT_MODES = ("nosort", "rowsort", "valuesort")
TAG_COL = "__slt_marker_col__"
TAG_VAL = "__slt_marker_val__"
BENIGN_REQUIRES = {"no_alternative_verify", "skip_reload"}
ENGINE = "bloodduck"
STATEMENT_TIMEOUT = 20  # seconds; the nested-BETWEEN shard is exponential in bloodduck
DIRECTIVES = {"skipif", "onlyif", "require", "foreach", "loop", "concurrentloop",
              "include", "load", "set", "halt", "mode", "hash-threshold", "subtest",
              "endloop"}


def is_block_start(s):
    if s.startswith(("statement ", "query ")):
        return True
    toks = s.split()
    return bool(toks) and toks[0] in DIRECTIVES


# --------------------------------------------------------------------- parser

def parse_file(path):
    """Parse a .test file into test dicts. Statements end at a blank line."""
    lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    tests = []
    file_skip = None
    pending_skip = None
    mode_skip = False
    i = 0
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        start = i + 1
        if not s or s.startswith("#"):
            i += 1
            continue
        first = s.split()[0]

        if first in ("skipif", "onlyif"):
            toks = s.split()
            eng = toks[1] if len(toks) > 1 else ""
            if "=" in eng or (first == "skipif" and eng == ENGINE) or (first == "onlyif" and eng != ENGINE):
                pending_skip = f"{first} {eng}"
            i += 1
            continue
        if first == "require":
            for a in s.split()[1:]:
                if a not in BENIGN_REQUIRES and file_skip is None:
                    file_skip = f"require {a}"
            i += 1
            continue
        if first in ("foreach", "loop", "concurrentloop"):
            depth = 1
            i += 1
            while i < len(lines) and depth > 0:
                f2 = lines[i].strip().split()
                if f2 and f2[0] in ("foreach", "loop", "concurrentloop"):
                    depth += 1
                elif f2 and f2[0] == "endloop":
                    depth -= 1
                i += 1
            tests.append({"kind": "skip", "line": start, "name": f"{first} block",
                          "skip_reason": f"unsupported directive {first}"})
            continue
        if first == "include":
            arg = s.split(maxsplit=1)[1] if " " in s else ""
            if file_skip is None:
                file_skip = f"include {arg}".strip()
            i += 1
            continue
        if first == "mode":
            mtoks = s.split()
            if len(mtoks) > 1 and mtoks[1] == "skip":
                mode_skip = True
            elif len(mtoks) > 1 and mtoks[1] == "unskip":
                mode_skip = False
            tests.append({"kind": "skip", "line": start, "name": s[:80],
                          "skip_reason": f"unsupported directive {first}"})
            i += 1
            continue
        if first in ("load", "set", "halt", "hash-threshold", "subtest", "endloop"):
            tests.append({"kind": "skip", "line": start, "name": s[:80],
                          "skip_reason": f"unsupported directive {first}"})
            i += 1
            continue
        if first not in ("statement", "query"):
            tests.append({"kind": "skip", "line": start, "name": s[:80],
                          "skip_reason": f"unsupported directive {first}"})
            i += 1
            continue

        toks = s.split()
        sql_lines = []
        i += 1
        while (i < len(lines) and lines[i].strip() and lines[i].strip() != "----"
               and not is_block_start(lines[i].strip())):
            sql_lines.append(lines[i])
            i += 1
        expected = []
        if i < len(lines) and lines[i].strip() == "----":
            i += 1
            while (i < len(lines) and lines[i].strip()
                   and not is_block_start(lines[i].strip())):
                expected.append(lines[i])
                i += 1
        sql = "\n".join(sql_lines).strip()
        t = {"kind": "statement" if first == "statement" else "query",
             "line": start, "sql": sql, "expected": expected,
             "skip_reason": file_skip or pending_skip}
        if mode_skip and t["kind"] == "query" and not t["skip_reason"]:
            t["skip_reason"] = "mode skip"
        pending_skip = None
        if t["kind"] == "statement":
            mode = toks[1] if len(toks) > 1 else ""
            t["expect_error"] = mode == "error"
            if mode not in ("ok", "error"):
                t["skip_reason"] = t["skip_reason"] or f"unsupported statement mode {mode}"
            t["error_regex"] = " ".join(toks[2:]) if mode == "error" and len(toks) > 2 else None
        else:
            t["types"] = toks[1] if len(toks) > 1 else ""
            rest = toks[2:]
            t["sort_mode"] = next((x for x in rest if x in SORT_MODES), "nosort")
            t["name"] = " ".join(x for x in rest if x != t["sort_mode"]) or sql[:60]
        if not sql and t["kind"]:
            t["skip_reason"] = t["skip_reason"] or "empty statement"
        tests.append(t)
    return tests


def discover(shard_dir):
    """[(shard, [abs .test paths])] sorted by shard then path."""
    shards = {}
    for root, dirs, files in os.walk(shard_dir):
        dirs.sort()
        for f in sorted(files):
            if not f.endswith(".test"):
                continue
            rel = os.path.relpath(os.path.join(root, f), shard_dir)
            shard = rel.split(os.sep)[0]
            shards.setdefault(shard, []).append(os.path.join(root, f))
    return sorted(shards.items())


# -------------------------------------------------------------------- runner

def strip_trailing_comment(s):
    """Drop a `-- ...` comment that runs to end of string, ignoring quotes."""
    quote = None
    i = 0
    while i < len(s):
        c = s[i]
        if quote:
            if c == quote:
                if i + 1 < len(s) and s[i + 1] == quote:
                    i += 1
                else:
                    quote = None
        elif c in ("'", '"'):
            quote = c
        elif c == "-" and i + 1 < len(s) and s[i + 1] == "-":
            j = s.find("\n", i)
            if j == -1:
                return s[:i].rstrip()
            i = j
            continue
        i += 1
    return s


def clean_sql(sql):
    """Trim trailing semicolons and trailing line comments (SQL may end '; -- note')."""
    s = sql.strip()
    while True:
        old = s
        s = strip_trailing_comment(s.rstrip()).rstrip()
        if s.endswith(";"):
            s = s[:-1].rstrip()
        if s == old:
            return s


def run_sql(bin_path, sql, timeout=STATEMENT_TIMEOUT):
    try:
        p = subprocess.run([bin_path, "--csv", "-c", sql],
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "", "timeout"
    except OSError as e:
        return None, "", f"oserror: {e}"
    return p.returncode, p.stdout, p.stderr


def error_class(err):
    """Bucket an engine error string: 'error:<Class>' or timeout/crash."""
    if err == "timeout":
        return "timeout"
    if err.startswith("oserror:"):
        return "crash"
    m = re.search(r"Error:\s*([^:\n]{1,48}):", err)
    if m:
        return "error:" + m.group(1).strip()
    return "error:crash"


def error_matches(expected_lines, text):
    pat = "\n".join(expected_lines).strip()
    if not pat:
        return True
    if pat.startswith("<REGEX>:"):
        try:
            return re.search(pat[len("<REGEX>:"):], text, re.S) is not None
        except re.error:
            return False
    return pat in text


def canon(rows):
    """CSV cells: '' is NULL-or-empty -> None, matching sqllogictest NULL/(empty)."""
    return [[None if c in ("", "NULL", "(empty)") else c for c in r] for r in rows]


def extract_query_rows(text):
    """Last tagged block emitted by our wrapped query, or None."""
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error:
        return None
    hidx = None
    for idx, r in enumerate(rows):
        if r and r[-1] == TAG_COL:
            hidx = idx
    if hidx is None:
        return None
    out = []
    for r in rows[hidx + 1:]:
        if not r or r[-1] != TAG_VAL:
            break
        out.append(r[:-1])
    return canon(out)


def render(row):
    return ["NULL" if c is None else str(c) for c in row]


def row_key(row):
    return "\t".join(render(row))


def cell_match(exp, act, typecode):
    if exp is None or act is None:
        return exp is None and act is None
    exp, act = str(exp), str(act)

    def boolish(v):
        lv = v.lower()
        if lv == "true":
            return True
        if lv == "false":
            return False
        if v == "1":
            return True
        if v == "0":
            return False
        return None

    # DuckDB renders BOOLEAN as 1/0; CSV gives true/false (declared letter unused).
    e_bool = exp.lower() in ("true", "false")
    a_bool = act.lower() in ("true", "false")
    if e_bool != a_bool:
        be, ba = boolish(exp), boolish(act)
        if be is not None and ba is not None:
            return be == ba
    if exp == act:
        return True
    # DuckDB's sqllogictest runner renders DOUBLE result values as C `%f` (six decimals).
    if typecode == "R":
        try:
            if f"{float(act):.6f}" == exp:
                return True
        except ValueError:
            pass
    # Without SQL column types from CSV, approximate DuckDB's numeric TryCast compare.
    try:
        if int(exp) == int(act):
            return True
    except ValueError:
        pass
    try:
        if float(exp) == float(act):
            return True
    except ValueError:
        pass
    return False


def compare_rows(types, sort_mode, expected, actual):
    """expected: raw expected-block lines (DuckDB allows tabs-per-row or one
    value per line); actual: canonical rows. Returns True on match."""
    ncols = len(types)
    if actual is None:
        return False
    vals = []
    for line in expected:
        vals.extend(line.split("\t"))
    if ncols and len(vals) % ncols:
        return False
    exp = [[None if c in ("NULL", "(empty)") else c for c in vals[i:i + ncols]]
           for i in range(0, len(vals), ncols)] if ncols else []
    if sort_mode == "valuesort":
        def flat_sorted(rows):
            cells = [c for r in rows for c in r]
            return sorted(cells, key=lambda c: render([c])[0])
        fe, fa = flat_sorted(exp), flat_sorted(actual)
        return len(fe) == len(fa) and all(cell_match(e, a, "T") for e, a in zip(fe, fa))
    if sort_mode == "rowsort":
        exp = sorted(exp, key=row_key)
        actual = sorted(actual, key=row_key)
    if len(exp) != len(actual):
        return False
    for er, ar in zip(exp, actual):
        if len(er) != len(ar):
            return False
        for j, (e, a) in enumerate(zip(er, ar)):
            tc = types[j] if j < len(types) else "T"
            if not cell_match(e, a, tc):
                return False
    return True


def hashed(rows, ncols):
    """Standard sqllogictest hashing: md5(value)[:3] per value, concatenated per row."""
    out = []
    for r in rows:
        cells = render(r) + [""] * max(0, ncols - len(r))
        out.append("".join(hashlib.md5(c.encode()).hexdigest()[:3] for c in cells[:ncols]))
    return out


def duckdb_hash(rows, sort_mode):
    """DuckDB's '<N> values hashing to <md5>' over value strings (newline-terminated)."""
    if sort_mode == "valuesort":
        vals = sorted(render([c])[0] for r in rows for c in r)
    elif sort_mode == "rowsort":
        vals = [render([c])[0] for r in sorted(rows, key=lambda r: [render([c])[0] for c in r])
                for c in r]
    else:
        vals = [render([c])[0] for r in rows for c in r]
    digest = hashlib.md5("".join(v + "\n" for v in vals).encode()).hexdigest()
    return f"{len(vals)} values hashing to {digest}"


def run_test(bin_path, t, history):
    """Returns (status, error_class_or_None). Mutates history on engine success."""
    sql = clean_sql(t["sql"])
    if t["kind"] == "statement":
        full = "; ".join(history + [sql])
        rc, out, err = run_sql(bin_path, full)
        if rc is None:
            return "fail", error_class(err)
        if t.get("expect_error"):
            if rc == 0:
                return "fail", "unexpected_success"
            text = (err + "\n" + out).strip()
            if t.get("error_regex"):
                pat = t["error_regex"].strip()
                try:
                    ok = re.search(pat, text) is not None
                except re.error:
                    ok = pat in text
                if not ok:
                    return "fail", "error_message_mismatch"
            if t.get("expected") and not error_matches(t["expected"], text):
                return "fail", "error_message_mismatch"
            return "pass", None
        if rc != 0:
            return "fail", error_class(err)
        history.append(sql)
        return "pass", None

    # query
    wrapped = f"SELECT _q.*, '{TAG_VAL}' AS {TAG_COL} FROM (\n{sql}\n) _q"
    full = "; ".join(history + [wrapped])
    rc, out, err = run_sql(bin_path, full)
    if rc is None:
        return "fail", error_class(err)
    if rc != 0:
        return "fail", error_class(err)
    actual = extract_query_rows(out)
    if actual is None:
        return "fail", "harness:no_result_block"
    ncols = len(t["types"])
    exp_lines = t["expected"]
    raw = "\n".join(exp_lines).strip()
    if re.fullmatch(r"\d+ values hashing to [0-9a-z]{32}", raw):
        ok = raw == duckdb_hash(actual, t["sort_mode"])
    else:
        hash_mode = bool(exp_lines) and all(
            len(line.split("\t")) == 1 and re.fullmatch(r"[0-9a-f]{%d}" % (3 * ncols), line.strip())
            for line in exp_lines)
        if hash_mode:
            act_hashes = hashed(actual, ncols)
            if t["sort_mode"] == "rowsort":
                act_hashes = sorted(act_hashes)
            ok = act_hashes == [line.strip() for line in exp_lines]
        else:
            ok = compare_rows(t["types"], t["sort_mode"], exp_lines, actual)
    if not ok:
        return "fail", "result_mismatch"
    history.append(sql)
    return "pass", None


def run_shards(bin_path, shards, verbose=False):
    summary = {"bin": bin_path, "shards": {}, "totals": {"files": 0, "tests": 0,
               "pass": 0, "fail": 0, "skip": 0, "error_classes": {}}}
    for shard, files in shards:
        s = {"files": len(files), "tests": 0, "pass": 0, "fail": 0, "skip": 0,
             "error_classes": {}}
        for path in files:
            history = []
            for t in parse_file(path):
                s["tests"] += 1
                if t.get("skip_reason"):
                    s["skip"] += 1
                    if verbose:
                        print(f"SKIP {os.path.relpath(path, ROOT)}:{t['line']}: {t['skip_reason']}")
                    continue
                status, cls = run_test(bin_path, t, history)
                s[status] += 1
                if cls:
                    s["error_classes"][cls] = s["error_classes"].get(cls, 0) + 1
                if verbose and status == "fail":
                    print(f"FAIL {os.path.relpath(path, ROOT)}:{t['line']}: {cls}")
        summary["shards"][shard] = s
        for k in ("files", "tests", "pass", "fail", "skip"):
            summary["totals"][k] += s[k]
        for k, v in s["error_classes"].items():
            ec = summary["totals"]["error_classes"]
            ec[k] = ec.get(k, 0) + v
    return summary


# ------------------------------------------------------------------- output

def print_table(summary):
    rows = [("shard", "files", "pass", "fail", "skip", "top error classes")]
    for shard, s in summary["shards"].items():
        top = ", ".join(f"{k}={v}" for k, v in
                        sorted(s["error_classes"].items(), key=lambda kv: -kv[1])[:3])
        rows.append((shard, str(s["files"]), str(s["pass"]), str(s["fail"]),
                     str(s["skip"]), top))
    tot = summary["totals"]
    top = ", ".join(f"{k}={v}" for k, v in
                    sorted(tot["error_classes"].items(), key=lambda kv: -kv[1])[:5])
    rows.append(("TOTAL", str(tot["files"]), str(tot["pass"]), str(tot["fail"]),
                 str(tot["skip"]), top))
    widths = [max(len(r[i]) for r in rows) for i in range(5)]
    for r in rows:
        print("  ".join(r[i].ljust(widths[i]) for i in range(5)) + "  " + r[5])


# ----------------------------------------------------------------- self-test

def self_test():
    import tempfile
    src = """# comment
require no_alternative_verify
skipif mysql
statement ok
CREATE TABLE t(i INTEGER)
query I rowsort
SELECT i FROM t
----
2
1
statement error
SELECT * FROM nope
----
<REGEX>:.*Catalog Error.*
query I valuesort
SELECT x FROM (VALUES (2),(1)) v(x)
----
1
2
foreach x A B
query I
SELECT 1
----
1
endloop
"""
    with tempfile.NamedTemporaryFile("w", suffix=".test", delete=False) as f:
        f.write(src)
        path = f.name
    try:
        ts = parse_file(path)
        assert len(ts) == 5, ts
        assert ts[0]["kind"] == "statement" and ts[0]["expect_error"] is False
        assert ts[1]["kind"] == "query" and ts[1]["sort_mode"] == "rowsort"
        assert ts[2]["expect_error"] and ts[2]["expected"] == ["<REGEX>:.*Catalog Error.*"]
        assert ts[3]["sort_mode"] == "valuesort"
        assert ts[4]["skip_reason"] == "unsupported directive foreach"
        assert compare_rows("I", "rowsort", ["2", "1"], [[1], [2]])
        assert not compare_rows("I", "nosort", ["2", "1"], [[1], [2]])
        assert compare_rows("II", "nosort", ["4", "3"], [["4", "3"]])
        assert compare_rows("II", "nosort", ["4\t3"], [["4", "3"]])
        assert compare_rows("R", "nosort", ["1.000000"], [["1.0"]])
        assert compare_rows("R", "nosort", ["4633.333333"], [["4633.333333333333"]])
        assert compare_rows("I", "nosort", ["0"], [["false"]])
        assert compare_rows("TT", "nosort", ["4\t3"], [["4", "true"]]) is False
        assert duckdb_hash([["1", "a"]], "nosort") == (
            "2 values hashing to " + hashlib.md5(b"1\na\n").hexdigest())
        assert compare_rows("TT", "nosort", ["a\tNULL"], [["a", None]])
        assert hashed([[1, "a"]], 2) == ["".join(
            hashlib.md5(v.encode()).hexdigest()[:3] for v in ("1", "a"))]
        assert clean_sql("SELECT 1; -- note") == "SELECT 1"
        assert clean_sql("SELECT 1 -- note\n") == "SELECT 1"
        assert clean_sql("SELECT '--x';") == "SELECT '--x'"
        assert error_class("Error: Catalog Error: Table x does not exist") == "error:Catalog Error"
        assert error_class("timeout") == "timeout"
    finally:
        os.unlink(path)
    print("self-test ok")


# --------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list-shards", action="store_true")
    ap.add_argument("-k", dest="filter", default=None, help="substring filter on shard/file path")
    ap.add_argument("--shard-dir", default=DEFAULT_SHARD_DIR)
    ap.add_argument("--json", action="store_true", help="print JSON summary only")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        self_test()
        return 0
    if not os.path.isdir(args.shard_dir):
        print(f"sqllogictest: shard dir not found: {args.shard_dir}", file=sys.stderr)
        return 2
    shards = discover(args.shard_dir)
    if not shards:
        print(f"sqllogictest: no .test files under {args.shard_dir}", file=sys.stderr)
        return 2
    if args.filter:
        k = args.filter.lower()
        shards = [(s, [p for p in fs if k in os.path.relpath(p, args.shard_dir).lower()]
                   or []) for s, fs in shards if k in s.lower() or any(
                       k in os.path.relpath(p, args.shard_dir).lower() for p in fs)]
        shards = [(s, fs) for s, fs in shards if fs]
        if not shards:
            print(f"sqllogictest: no shards match -k {args.filter!r}", file=sys.stderr)
            return 2
    if args.list_shards:
        for shard, files in shards:
            print(f"{shard}\t{len(files)} files")
        return 0
    bin_path = os.environ.get("BLOODDUCK_BIN") or os.path.join(ROOT, "bloodduck-bin")
    if not (os.path.isfile(bin_path) and os.access(bin_path, os.X_OK)):
        print(f"sqllogictest: bloodduck binary not found or not executable: {bin_path} "
              f"(set BLOODDUCK_BIN)", file=sys.stderr)
        return 2
    summary = run_shards(bin_path, shards, verbose=args.verbose)
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print_table(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
