#!/usr/bin/env python3
"""Robustness harness for the reviewer findings in docs/review-findings.md.

Two layers:
- Finding checks: for FIXED findings, full value/error assertions (DuckDB-matching
  where expected); for findings still routed to in-flight lanes, only the
  no-trap/no-crash property is asserted (they currently FAIL their full contract
  on purpose -- when a lane lands its fix, tighten the check to a value/error one).
- Malformed-input smoke: deterministic (fixed seed) mutated parquet/CSV fixtures
  plus malformed SQL strings. Each must exit 0, or exit 1 with 'Error:' -- never
  a signal death (rc < 0), a trap exit (rc >= 100), or 'blood trap'/'crash' output.

Usage:
  python3 tests/robustness.py [--bin PATH] [--verbose]

Exit 0 only if every check passes; 1 on failures; 2 if the binary is missing.
"""
import argparse
import csv
import io
import json
import os
import random
import re
import signal
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from parity import resolve_oracle  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")
BLOODDUCK_BIN = os.environ.get(
    "BLOODDUCK_BIN", os.path.join(REPO, "bloodduck-bin"))
# ground-truth duckdb oracle (resolved like tests/parity.py: DUCKDB_ORACLE > default 2.0.1 path > sys.executable)
DUCKDB_PY = resolve_oracle()

TRAP_MARKERS = ("blood trap", "crash", "SIGSEGV", "SIGILL")

# ---------------------------------------------------------------------------
# Finding checks.
# kind: "value"  -> exit 0, CSV result rows == expect (None = NULL cell)
#       "duckdb" -> exit 0, CSV result rows == duckdb's rows for the query
#       "error"  -> exit 1, stderr startswith 'Error:' (DuckDB-style refusal)
#       "clean"  -> no trap/no crash: exit 0, or exit 1 with 'Error:'
#                   (used for findings routed to in-flight lanes + smoke)
# ---------------------------------------------------------------------------
CHECKS = [
    # --- finding 5 (FIXED): DATE - DATE = BIGINT days
    {"name": "f05_date_minus_date_is_days", "kind": "value",
     "sql": "SELECT DATE '2020-01-01' - DATE '2019-01-01'",
     "expect": [["365"]]},
    # --- finding 4 (FIXED): fractional seconds keep the '.'
    {"name": "f04_timestamp_frac_seconds", "kind": "value",
     "sql": "SELECT TIMESTAMP '1969-12-31 23:59:59.999999'",
     "expect": [["1969-12-31 23:59:59.999999"]]},
    {"name": "f04_time_frac_seconds", "kind": "value",
     "sql": "SELECT TIME '12:34:56.789'",
     "expect": [["12:34:56.789"]]},
    # --- finding 6 (FIXED): invalid calendar dates must not roll over
    {"name": "f06_cast_invalid_date_errors", "kind": "error",
     "sql": "SELECT CAST('2020-02-30' AS DATE)"},
    {"name": "f06_try_cast_invalid_date_no_rollover", "kind": "clean",
     "sql": "SELECT TRY_CAST('2020-02-30' AS DATE)",
     "forbid": ["2020-03-01"]},
    # --- finding 7 (FIXED): typeof() reports the bound type
    {"name": "f07_typeof_bound_tinyint", "kind": "duckdb",
     "sql": "SELECT typeof(CAST(1 AS TINYINT))"},
    {"name": "f07_typeof_decimal_literal", "kind": "duckdb",
     "sql": "SELECT typeof(2.1)"},
    # --- finding 2 (routed: types/planner): DECIMAL(38,20) must not trap pow10_i64
    {"name": "f02_decimal38_no_trap", "kind": "clean",
     "sql": "SELECT 1::DECIMAL(38,20)"},
    # --- finding 3 (routed: parser depth guard): deep input must not SIGSEGV
    {"name": "f03_nested_parens_900_no_sigsegv", "kind": "clean",
     "sql": "SELECT " + "(" * 900 + "1" + ")" * 900},
    {"name": "f03_chained_adds_2000_no_sigsegv", "kind": "clean",
     "sql": "SELECT 1" + " + 1" * 2000},
    # --- finding 8 (routed: functions): SUM(BIGINT) overflow must not silently wrap
    {"name": "f08_sum_bigint_overflow_no_silent_wrap", "kind": "clean",
     "setup": ["CREATE TABLE t(x BIGINT)",
               "INSERT INTO t VALUES (9223372036854775807),(1)"],
     "sql": "SELECT sum(x) FROM t",
     "forbid": ["-9223372036854775808"]},
    # --- finding 9 (routed: functions): SUM(DECIMAL) must not go through f64/DOUBLE
    {"name": "f09_sum_decimal_no_f64", "kind": "clean",
     "setup": ["CREATE TABLE d(x DECIMAL(18,2))",
               "INSERT INTO d VALUES (0.1),(0.2)"],
     "sql": "SELECT sum(x) FROM d", "forbid": ["0.30000000000000004"]},
    # --- finding 10 (routed: types/exec): integer width/range enforcement
    {"name": "f10_tinyint_range_no_trap", "kind": "clean",
     "sql": "SELECT 300::TINYINT"},
    # --- finding 11 (routed: types/exec): FLOAT must round like f32
    {"name": "f11_float_not_double_no_trap", "kind": "clean",
     "sql": "SELECT (0.1::FLOAT) = (0.1::DOUBLE)"},
    # --- finding 12 (routed: types/exec): text->number/bool cast parity
    {"name": "f12_cast_text_bool_no_trap", "kind": "clean",
     "sql": "SELECT CAST('TRUE' AS BOOLEAN)"},
    # --- finding 13 (routed: storage): CSV blank lines between rows must be accepted
    #     (file materialized into the temp dir by expand_file_checks)
    {"name": "f13_csv_blank_lines_no_trap", "kind": "clean",
     "file": ("blank_lines", "a,b\n1,2\n\n3,4\n"),
     "sql": None},
    # --- finding 14 (FIXED): format zero-padding over-width content must not trap
    {"name": "f14_format_zero_pad_overwidth", "kind": "duckdb",
     "sql": "SELECT format('{:05d}',123456), format('{:+05d}',12345), "
            "format('{:05.2f}',123456.789), format('{:05b}',123456), printf('%05d',123456)"},
    {"name": "f14_format_zero_pad_large_content", "kind": "duckdb",
     "sql": "SELECT format('{:05d}', 123456789012345), format('{:01000d}', 123456)"},
    # --- finding 15 (FIXED): long regex input must fail cleanly, not SIGSEGV
    {"name": "f15_regex_deep_input_no_sigsegv", "kind": "clean",
     "sql": "SELECT regexp_matches(repeat('a',10000),'a*')"},
    {"name": "f15_regex_split_deep_input_no_sigsegv", "kind": "clean",
     "sql": "SELECT regexp_split_to_array(repeat('a',10000),'a*')"},
    # --- round-3 W1: integer/decimal/format/interval extreme-value hardening
    {"name": "w1_lcm_i64_min_clean_error", "kind": "error",
     "sql": "SELECT lcm(-9223372036854775808, 4)"},
    {"name": "w1_gcd_i64_min_zero_clean_error", "kind": "error",
     "sql": "SELECT gcd(-9223372036854775808, 0)"},
    {"name": "w1_mod_i64_min_minus1", "kind": "duckdb",
     "sql": "SELECT mod(-9223372036854775808, -1)"},
    {"name": "w1_decimal_add_overflow_clean", "kind": "clean",
     "sql": "SELECT add(CAST(9223372036854775807 AS DECIMAL(38,0)), CAST(1 AS DECIMAL(38,0)))"},
    {"name": "w1_decimal_sub_overflow_clean", "kind": "clean",
     "sql": "SELECT subtract(CAST(9223372036854775807 AS DECIMAL(38,0)), CAST(-1 AS DECIMAL(38,0)))"},
    {"name": "w1_decimal_mul_overflow_clean", "kind": "clean",
     "sql": "SELECT multiply(CAST(1 AS DECIMAL(38,10)), CAST(-1 AS DECIMAL(38,10)))"},
    {"name": "w1_round_even_decimal_extremes", "kind": "duckdb",
     "sql": "SELECT round_even(CAST(-9223372036854775808 AS DECIMAL(38,0)), 0), "
            "round_even(CAST(9223372036854775807 AS DECIMAL(38,0)), -18), "
            "round_even(CAST(9223372036854775807 AS DECIMAL(38,0)), -20)"},
    {"name": "w1_round_even_bigint_extremes", "kind": "duckdb",
     "sql": "SELECT round_even(9223372036854775807, -18), round_even(9223372036854775807, -20)"},
    {"name": "w1_format_string_numeric_flags", "kind": "duckdb",
     "sql": "SELECT format('{:x}',-5), format('{:05b}',-5), format('{:#x}',-5), "
            "format('{:#o}',-5), format('{:#b}',-5), printf('%05s','abc'), printf('%-05d',5)"},
    {"name": "w1_format_string_numeric_flags_error", "kind": "error",
     "sql": "SELECT format('{:05s}','abc')"},
    {"name": "w1_format_hash_string_error", "kind": "error",
     "sql": "SELECT format('{:#s}','abc')"},
    {"name": "w1_format_precision_string_error", "kind": "error",
     "sql": "SELECT format('{:05.2s}','abcdef')"},
    {"name": "w1_decimal_division_explicit_scale", "kind": "duckdb",
     "sql": "SELECT typeof(decimal_division(1::DECIMAL(30,10), 3::DECIMAL(30,10), 2)), "
            "decimal_division(1::DECIMAL(30,10), 3::DECIMAL(30,10), 2), "
            "decimal_division(1,3,'5'), typeof(round_even(2.555::DECIMAL(4,3),'1'))"},
    {"name": "w1_round_even_text_scale_error", "kind": "error",
     "sql": "SELECT round_even(1,'x')"},
    {"name": "w1_decimal_division_scale_type_error", "kind": "error",
     "sql": "SELECT decimal_division(1,3,5.0)"},
    {"name": "w1_temporal_interval_overflow_clean", "kind": "clean",
     "sql": "SELECT add(DATE '1970-01-01', INTERVAL '2147483647 months')"},
    {"name": "w1_interval_mul_overflow_clean", "kind": "clean",
     "sql": "SELECT multiply(INTERVAL '2147483647 months', 1000000)"},
    {"name": "w1_interval_as_f64_no_trap", "kind": "clean",
     "sql": "SELECT atan(INTERVAL '2147483647 months'), bar(INTERVAL '2147483647 months',0,1,10)"},
]

# Deterministic malformed-SQL smoke (parser/binder/executor must refuse, not trap).
MALFORMED_SQL = [
    "", "SELECT", "SELECT FROM", "(((", "SELECT 1 +", "SELECT -", "SELECT 2 :: ",
    "SELECT 1 GROUP BY", "SELECT 1 UNION", "SELECT 1 ORDER BY", "SELECT 1 LIMIT 'a'",
    "SELECT 1, ", "SELECT [1]", "SELECT {{", "SELECT \\", "SELECT `t`", "SELECT @",
    "SELECT ^", "SELECT 0x", "SELECT $", "SELECT e'", "SELECT 'unterminated",
    "SELECT 'a' 'b", "SELECT CAST(", "SELECT TRY_CAST(", "SELECT sum(",
    "SELECT * FROM", "SELECT * FROM (SELECT 1)", "SELECT FROM WHERE", "SELECT 1 WHERE",
    "CREATE TABLE", "CREATE TABLE t(", "INSERT INTO", "INSERT INTO t VALUES",
    "DELETE FROM nope", "DROP TABLE nope", "DROP TABLE", "ALTER TABLE t",
    "SELECT * FROM nope", "SELECT x", "SELECT 'a' + 1",
    "SELECT 99999999999999999999999999", "SELECT 1; SELECT", "/*", "VALUES",
    "SELECT NULL + 3", "SELECT 1/0", "SELECT CAST('abc' AS INT)",
    "\x01\x02 garbage", "SÉLECT 1", "SELECT" + " nest" * 400,
]

# Fixture files to mutate, deterministically, for the file-format smoke.
PARQUET_FIXTURES = ["plain.parquet", "decimal.parquet", "dict.parquet",
                    "typed.parquet", "gz.parquet", "ts.parquet",
                    "time32_ms.parquet", "time64_us.parquet", "time64_ns.parquet",
                    "v2_delta.parquet", "all_null.parquet", "zero_rows.parquet",
                    "ts_ms_overflow.parquet", "ts_ms_min0001.parquet",
                    "ts_us_min0001.parquet", "date_low_year.parquet",
                    "date_bounds.parquet"]
CSV_FIXTURES = ["out.csv", "bom.csv", "crlf.csv"]
MUTATIONS = ["trunc_quarter", "trunc_64b", "flip_mid", "flip_head", "append_junk",
             "random_junk", "empty"]
MUT_SEED = 20261223  # fixed seed: the same mutated files every run


# ----------------------------------------------------------------- execution

def run_bin(bin_path, sql, timeout=60):
    return subprocess.run([bin_path, "--csv", "-c", sql],
                          capture_output=True, text=True, timeout=timeout)


def trap_reason(p):
    """Return why this run counts as a trap/crash, or None if it is clean."""
    if p.returncode < 0:
        return f"killed by signal {signal.Signals(-p.returncode).name}"
    if p.returncode >= 100:
        return f"exit {p.returncode} (trap exit range)"
    for m in TRAP_MARKERS:
        if m in p.stdout or m in p.stderr:
            return f"output contains trap marker {m!r}"
    return None


def clean_error(p):
    """exit 1 with a reported error: legacy 'Error: ...' or DuckDB '<Type> Error: ...'."""
    return p.returncode == 1 and (
        p.stderr.startswith("Error:") or re.match(r"^[A-Za-z][A-Za-z ]*Error:", p.stderr) is not None)


def check_clean(p, forbid=()):
    why = trap_reason(p)
    if why is not None:
        return why
    text = p.stdout if p.returncode == 0 else p.stdout + p.stderr
    for bad in forbid:
        if bad in text:
            return f"output contains forbidden {bad!r}"
    if p.returncode == 0:
        return None
    if clean_error(p):
        return None
    return f"unexpected exit {p.returncode}: {p.stderr.strip()[:100]}"


def parse_last_csv_block(text):
    """Last blank-line-separated block of `--csv` output; first line is header."""
    text = text.strip("\n")
    if not text.strip():
        return []
    blocks = re.split(r"\n\s*\n", text)
    rows = list(csv.reader(io.StringIO(blocks[-1])))
    if len(rows) <= 1:
        return []  # header only (or nothing): zero result rows
    return [[None if cell == "" else cell for cell in r] for r in rows[1:]]


def duckdb_rows(sql):
    """Rows of str|None from the pinned ground-truth duckdb python."""
    snippet = ("import sys, json, duckdb\n"
               "q = sys.stdin.read()\n"
               "con = duckdb.connect()\n"
               "print(json.dumps(con.execute(q).fetchall(), default=str))")
    p = subprocess.run([DUCKDB_PY, "-c", snippet], input=sql,
                       capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"duckdb ground truth failed: {p.stderr.strip()[:120]}")
    return [[c if isinstance(c, str) else
             ("true" if c else "false") if isinstance(c, bool) else str(c)
             for c in row] for row in json.loads(p.stdout)]


def mutate(data, tag, rng):
    if tag == "trunc_quarter":
        return data[:len(data) // 4]
    if tag == "trunc_64b":
        return data[:64]
    if tag == "flip_mid":
        mid = len(data) // 2
        return data[:mid] + bytes(b ^ 0x5A for b in data[mid:mid + 32]) + data[mid + 32:]
    if tag == "flip_head":
        return bytes(b ^ 0xFF for b in data[:64]) + data[64:]
    if tag == "append_junk":
        return data + rng.randbytes(64)
    if tag == "random_junk":
        return rng.randbytes(128)
    if tag == "empty":
        return b""
    raise ValueError(tag)


def _ct_varint(data, p):
    out = 0
    sh = 0
    while True:
        b = data[p]
        p += 1
        out |= (b & 0x7F) << sh
        if not (b & 0x80):
            return out, p
        sh += 7


def _zz(v):
    return (v >> 1) ^ -(v & 1)


def _ct_skip(data, p, wt):
    if wt in (1, 2):
        return p
    if wt in (3, 4, 5, 6):
        return _ct_varint(data, p)[1]
    if wt == 7:
        return p + 8
    if wt == 13:
        return p + 16
    if wt == 8:
        n, p = _ct_varint(data, p)
        return p + n
    if wt in (9, 10):
        b = data[p]
        p += 1
        size, et = b >> 4, b & 0x0F
        if size == 15:
            size, p = _ct_varint(data, p)
        for _ in range(size):
            p = _ct_skip(data, p, et)
        return p
    if wt == 11:
        n, p = _ct_varint(data, p)
        if n == 0:
            return p
        b = data[p]
        p += 1
        for _ in range(n):
            p = _ct_skip(data, p, b >> 4)
            p = _ct_skip(data, p, b & 0x0F)
        return p
    if wt == 12:
        return _ct_struct(data, p)[0]
    raise ValueError(f"thrift wire type {wt}")


def _ct_struct(data, p):
    fields = {}
    last = 0
    while True:
        b = data[p]
        p += 1
        if b == 0:
            return p, fields
        wt = b & 0x0F
        delta = b >> 4
        if delta == 0:
            fid, p = _ct_varint(data, p)
            fid = _zz(fid)
        else:
            fid = last + delta
        last = fid
        if wt in (5, 6):
            start = p
            v, p = _ct_varint(data, p)
            fields[fid] = (start, p - start, _zz(v))
        elif wt == 12:
            p, fields[fid] = _ct_struct(data, p)
        elif wt in (1, 2):
            fields[fid] = wt == 1
        else:
            p = _ct_skip(data, p, wt)
    return p, fields


def _encode_zz_same_len(value, length):
    z = value << 1
    out = bytearray()
    for i in range(length):
        b = (z >> (7 * i)) & 0x7F
        if i < length - 1:
            b |= 0x80
        out.append(b)
    return bytes(out)


def _enc_varint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        out.append(b | 0x80 if v else b)
        if not v:
            return bytes(out)


def _zz_enc(v):
    return (v << 1) if v >= 0 else ((-v << 1) - 1)


def _ffield(fid, last, wt, payload=b""):
    d = fid - last
    if 0 <= d <= 15:
        return bytes([(d << 4) | wt]) + payload
    return bytes([wt]) + _enc_varint(_zz_enc(fid)) + payload


def _rebuild_v2_header(base, patch):
    """Rewrite the v2 page header at offset 4 with patched fields, same length."""
    end, h = _ct_struct(base, 4)
    ptype = patch.get("ptype", h[1][2])
    uncomp = patch.get("uncomp", h[2][2])
    comp = patch.get("comp", h[3][2])
    v2 = {fid: h[8][fid][2] for fid in range(1, 7) if fid in h[8]}
    for key, fid in (("nv", 1), ("nulls", 2), ("nrows", 3), ("enc", 4),
                     ("def_len", 5), ("rep_len", 6)):
        if key in patch:
            v2[fid] = patch[key]
    vfields = b""
    last = 0
    for fid in sorted(v2):
        vfields += _ffield(fid, last, 5, _enc_varint(_zz_enc(v2[fid])))
        last = fid
    if 7 in h[8]:
        vfields += _ffield(7, last, 1 if h[8][7] else 2)
    vfields += b"\x00"
    top = b""
    last = 0
    for fid, val in ((1, ptype), (2, uncomp), (3, comp)):
        top += _ffield(fid, last, 5, _enc_varint(_zz_enc(val)))
        last = fid
    top += _ffield(8, last, 12, vfields) + b"\x00"
    length = end - 4
    if len(top) > length:
        raise ValueError(f"v2 header grew to {len(top)} > {length}")
    pad = length - len(top)
    if pad == 0:
        return base[:4] + top + base[end:]
    for plen in range(pad, -1, -1):
        f = bytes([8]) + _enc_varint(_zz_enc(40)) + _enc_varint(plen) + b"A" * plen
        if len(f) == pad:
            return base[:4] + top[:-1] + f + b"\x00" + base[end:]
    raise ValueError("cannot pad rebuilt v2 header")


def targeted_v2_checks(checks, tmpdir):
    """Mutate the v2 page header to exercise bounds checks: clean DbError, no trap."""
    with open(os.path.join(FIXTURES, "v2.parquet"), "rb") as f:
        base = f.read()
    _, hdr = _ct_struct(base, 4)
    uncomp_start, uncomp_len, _ = hdr[2]
    v2 = hdr[8]
    nv = v2[1][2]
    nulls_start, nulls_len, _ = v2[2]
    muts = []
    for val in (0, 1):
        b = bytearray(base)
        b[uncomp_start:uncomp_start + uncomp_len] = _encode_zz_same_len(val, uncomp_len)
        muts.append((f"uncompressed_size_{val}", bytes(b)))
    b = bytearray(base)
    b[nulls_start:nulls_start + nulls_len] = _encode_zz_same_len(nv + 1, nulls_len)
    muts.append(("num_nulls_gt_num_values", bytes(b)))
    for tag, val in (("num_values_gt_chunk", nv + 1),
                     ("num_values_1e12", 1_000_000_000_000)):
        muts.append((tag, _rebuild_v2_header(base, {"nv": val})))
    muts.append(("num_rows_1e12", _rebuild_v2_header(base, {"nrows": 1_000_000_000_000})))
    for tag, data in muts:
        path = os.path.join(tmpdir, f"v2.parquet.{tag}")
        with open(path, "wb") as f:
            f.write(data)
        checks.append({"name": f"smoke_read_parquet_v2.parquet.{tag}",
                       "kind": "error",
                       "sql": f"SELECT * FROM read_parquet('{path}')"})
    return len(muts)


def targeted_temporal_checks(checks):
    """Boundary TIME/TIMESTAMP/DATE formatting and clean range rejection."""
    n = 0
    def add(name, kind, sql, expect=None):
        c = {"name": name, "kind": kind, "sql": sql}
        if expect is not None:
            c["expect"] = expect
        checks.append(c)
    for fname, expect in (
        ("ts_ms_min0001.parquet", [["0001-01-01 00:00:00"]]),
        ("ts_us_min0001.parquet", [["0001-01-01 00:00:00"]]),
        ("date_low_year.parquet", [["0001-01-01"], ["0999-12-31"]]),
    ):
        add(f"targeted_low_year_{fname}", "value",
            f"SELECT * FROM read_parquet('{os.path.join(FIXTURES, fname)}')", expect)
        n += 1
    add("targeted_low_year_literals_csv", "value",
        "SELECT DATE '0001-01-01', DATE '0999-12-31', "
        "TIMESTAMP '0001-01-01 00:00:00', TIMESTAMP '0999-12-31 23:59:59.999'",
        [["0001-01-01", "0999-12-31", "0001-01-01 00:00:00",
          "0999-12-31 23:59:59.999"]])
    n += 1
    add("targeted_time_2400", "value", "SELECT TIME '24:00:00'", [["24:00:00"]])
    n += 1
    for fname in ("ts_ms_neg_boundary.parquet", "convonly_tsms_neg_boundary.parquet",
                  "time_ms_min.parquet", "time_ms_max.parquet",
                  "convonly_time64ms_neg_boundary.parquet"):
        add(f"targeted_temporal_error_{fname}", "error",
            f"SELECT * FROM read_parquet('{os.path.join(FIXTURES, fname)}')")
        n += 1
    add("targeted_cast_ts_time_negative", "value",
        "SELECT CAST(make_timestamp(-1) AS TIME), "
        "CAST(make_timestamp(-86400000001) AS TIME), "
        "CAST(make_timestamp(-9223372022400000000) AS TIME)",
        [["23:59:59.999999", "23:59:59.999999", "00:00:00"]])
    n += 1
    add("targeted_date_timestamp_negative_bounds", "value",
        "SELECT DATE '-5877641-06-25', DATE '5881580-07-10', "
        "TIMESTAMP '-290308-12-22 00:00:00', CAST('12:00:00+02:00' AS TIME), "
        "CAST('12:00:00Z' AS TIME)",
        [["5877642-06-25 (BC)", "5881580-07-10", "290309-12-22 (BC) 00:00:00",
          "12:00:00", "12:00:00"]])
    n += 1
    add("targeted_cast_ts_date_negative", "value",
        "SELECT CAST(make_timestamp(-1) AS DATE), "
        "CAST(make_timestamp(-86400000001) AS DATE), "
        "CAST(make_timestamp(-9223372022400000000) AS DATE)",
        [["1969-12-31", "1969-12-30", "290309-12-22 (BC)"]])
    n += 1
    add("targeted_time_trailing_dot", "value",
        "SELECT CAST('00:00:00.' AS TIME)", [["00:00:00"]])
    n += 1
    for name, sql in (
        ("date_upper_bound_parse", "SELECT CAST('5881580-07-11' AS DATE)"),
        ("date_lower_bound_parse", "SELECT CAST('-5877641-06-24' AS DATE)"),
        ("date_bound_to_timestamp", "SELECT CAST(CAST('5881580-07-11' AS DATE) AS TIMESTAMP)"),
        ("make_date_lower_bound_to_timestamp",
         "SELECT CAST(make_date(-5877641, 6, 23) AS TIMESTAMP)"),
        ("make_date_lower_bound", "SELECT make_date(-5877641, 6, 24)"),
        ("make_date_upper_bound", "SELECT make_date(5881580, 7, 11)"),
        ("make_timestamp_upper_bound", "SELECT make_timestamp(9223372036854775807)"),
        ("make_timestamp_lower_bound", "SELECT make_timestamp(-9223372036854775808)"),
        ("make_timestamp_parts_upper_bound",
         "SELECT make_timestamp(294247, 1, 10, 5, 0, 0)"),
        ("date_to_timestamp_upper_bound",
         "SELECT CAST(DATE '294247-01-11' AS TIMESTAMP)"),
        ("timestamp_lower_bound_parse",
         "SELECT CAST('-290308-12-21 23:59:59.999999' AS TIMESTAMP)"),
        ("timestamp_max_day_overflow_cast",
         "SELECT CAST('294247-01-10 05:00:00' AS TIMESTAMP)"),
        ("timestamp_max_day_overflow_literal",
         "SELECT TIMESTAMP '294247-01-10 12:00:00'"),
        ("time_negative_sign", "SELECT CAST('-00:00:01' AS TIME)"),
        ("time_plus_sign", "SELECT CAST('+01:00:00' AS TIME)"),
        ("timestamp_extreme_year_literal",
         "SELECT TIMESTAMP '300000-01-01 00:00:00'"),
        ("timestamp_extreme_year_cast",
         "SELECT CAST('300000-01-01 00:00:00' AS TIMESTAMP)"),
        ("date_bounds_parquet_cast_timestamp",
         f"SELECT CAST(d AS TIMESTAMP) FROM read_parquet('{os.path.join(FIXTURES, 'date_bounds.parquet')}')"),
    ):
        add(f"targeted_temporal_{name}", "error", sql)
        n += 1
    return n


def targeted_arith_checks(checks, tmpdir):
    """Crafted integer-overflow values: clean DbError, no trap."""
    ts_path = os.path.join(FIXTURES, "ts_ms_overflow.parquet")
    checks.append({"name": "targeted_ts_ms_overflow", "kind": "error",
                   "sql": f"SELECT * FROM read_parquet('{ts_path}')"})
    with open(os.path.join(FIXTURES, "int96.parquet"), "rb") as f:
        base = f.read()
    muts = []
    b = bytearray(base)
    pats = ((0, 2_440_588), (86_399_000_000_000, 2_460_310))
    for nanos, jd in pats:
        pat = nanos.to_bytes(8, "little") + jd.to_bytes(4, "little")
        i = bytes(b).find(pat)
        if i < 0:
            raise ValueError("int96 value not found in fixture")
        if nanos == 0:
            nb = bytearray(b)
            nb[i:i + 8] = (86_400_000_000_000).to_bytes(8, "little")
            muts.append(("nanos_out_of_range", bytes(nb)))
        b[i + 8:i + 12] = b"\xff\xff\xff\xff"
    muts.append(("jd_max", bytes(b)))
    for tag, data in muts:
        path = os.path.join(tmpdir, f"int96.parquet.{tag}")
        with open(path, "wb") as f:
            f.write(data)
        checks.append({"name": f"targeted_int96.{tag}", "kind": "error",
                       "sql": f"SELECT * FROM read_parquet('{path}')"})
    return 1 + len(muts)


def expand_file_checks(checks, tmpdir):
    """Materialize file-based finding checks + the deterministic mutated-file smoke.

    Returns (n_finding_files, n_smoke_files)."""
    rng = random.Random(MUT_SEED)
    n_finding = 0
    for c in checks:
        if "file" not in c:
            continue
        name, content = c["file"]
        path = os.path.join(tmpdir, name + ".csv")
        with open(path, "w", newline="") as f:
            f.write(content)
        c["sql"] = f"SELECT * FROM read_csv('{path}')"
        n_finding += 1
    n_smoke = 0
    for fname in PARQUET_FIXTURES + CSV_FIXTURES:
        with open(os.path.join(FIXTURES, fname), "rb") as f:
            data = f.read()
        tfn = "read_parquet" if fname.endswith(".parquet") else "read_csv"
        for tag in MUTATIONS:
            path = os.path.join(tmpdir, f"{fname}.{tag}")
            with open(path, "wb") as f:
                f.write(mutate(data, tag, rng))
            checks.append({"name": f"smoke_{tfn}_{fname}_{tag}", "kind": "clean",
                           "sql": f"SELECT * FROM {tfn}('{path}')"})
            n_smoke += 1
    n_smoke += targeted_v2_checks(checks, tmpdir)
    n_smoke += targeted_arith_checks(checks, tmpdir)
    n_smoke += targeted_temporal_checks(checks)
    for i, sql in enumerate(MALFORMED_SQL):
        checks.append({"name": f"smoke_sql_{i:02d}", "kind": "clean", "sql": sql})
    return n_finding, n_smoke


def check_value(expect, actual):
    if expect != actual:
        return f"row mismatch: expected {expect}, got {actual}"
    return None


# ---------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bin", default=BLOODDUCK_BIN, help="bloodduck binary to test")
    ap.add_argument("--verbose", action="store_true", help="show SQL and output on failures")
    args = ap.parse_args()

    if not (os.path.isfile(args.bin) and os.access(args.bin, os.X_OK)):
        print(f"bloodduck binary not found or not executable: {args.bin}")
        print("Set BLOODDUCK_BIN=/path/to/bloodduck-bin, pass --bin, or run "
              "`blood build cli -o bloodduck-bin` from the repo root.")
        return 2

    checks = [dict(c) for c in CHECKS]
    with tempfile.TemporaryDirectory(prefix="robustness-") as tmpdir:
        n_finding_files, n_smoke_files = expand_file_checks(checks, tmpdir)
        failures = 0
        for c in checks:
            p = None
            why = None
            try:
                p = run_bin(args.bin, c["sql"])
                if c["kind"] == "clean":
                    why = check_clean(p, c.get("forbid", ()))
                elif c["kind"] == "error":
                    why = trap_reason(p)
                    if why is None and not clean_error(p):
                        why = (f"expected exit 1 with an error, got exit "
                               f"{p.returncode}: {p.stderr.strip()[:80]!r}")
                elif c["kind"] == "value":
                    why = trap_reason(p) or check_value(
                        c["expect"], parse_last_csv_block(p.stdout))
                elif c["kind"] == "duckdb":
                    why = trap_reason(p) or check_value(
                        duckdb_rows(c["sql"]), parse_last_csv_block(p.stdout))
            except subprocess.TimeoutExpired:
                why = "timed out after 60s"
            except Exception as e:  # noqa: BLE001 -- harness must survive any input
                why = f"harness error: {e}"

            if why is None:
                print(f"PASS {c['name']}")
            else:
                failures += 1
                print(f"FAIL {c['name']}: {why}")
                if args.verbose:
                    print(f"  sql: {c['sql'][:160]!r}")
                    if p is not None:
                        print(f"  rc: {p.returncode}  stderr: {p.stderr.strip()[:160]!r}"
                              f"  stdout: {p.stdout.strip()[:120]!r}")

    total = len(checks)
    n_finding = len(CHECKS) - 1  # CHECKS minus the file-based one
    print(f"\n{total - failures}/{total} checks passed "
          f"({n_finding} finding checks, {n_smoke_files} mutated-file smoke, "
          f"{len(MALFORMED_SQL)} malformed-SQL smoke)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
