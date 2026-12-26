#!/usr/bin/env python3
"""Generate functions/w7_catalog_data.blood from the DuckDB 2.0.1 catalog.

Run with the DuckDB 2.0.1 oracle python:
  ~/.venvs/duckdb-2.0/bin/python tests/gen_w7_catalog_data.py

Sources (fresh in-memory connection, live queries):
  - duckdb_functions()  -> 3,327 rows / 1,166 distinct names
  - duckdb_types()      ->   317 rows /    85 type_names / 41 logical_type
  - duckdb_keywords()   ->   508 rows /   502 distinct names (6 dual-category)
  - duckdb_views() WHERE internal -> 47 system views (information_schema /
    main / pg_catalog), matching a freshly opened 2.0.1 database.

The registry coverage list (W7_REGISTRY_NAMES) is extracted from buckdb's own
scalar/aggregate/table/pragma registries and checked against the oracle
function-name set. Names that buckdb registers under an alias/parser form but
that duckdb_functions() does not advertise (shell_history, bit_not,
bitshiftleft, bitshiftright, coalesce, extract, ifnull, similar_to_escape) are
intentionally filtered; any other miss aborts generation. The unit tests assert
every listed name has a row.
"""
import glob
import json
import os
import re
import sys

import duckdb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "functions", "w7_catalog_data.blood")

FS = "\x1f"
LS = "\x1d"
NUL = "\x1e"
LIST_NULL = "\x1c"


def blit(s):
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "$":
            out.append("$$")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32:
            out.append("\\u{%x}" % ord(ch))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def opt(v):
    return NUL if v is None else str(v)


def lst(v):
    if v is None:
        return LIST_NULL
    return LS.join(NUL if x is None else str(x) for x in v)


def enc_func_row(r):
    # schema_name, name, alias, ftype, desc, ret, params, ptypes, varargs,
    # macrodef, side, ext, oid, examples, stability, categories
    f = [
        r[2], r[3], opt(r[4]), r[5], opt(r[6]), opt(r[9]), lst(r[10]), lst(r[11]),
        opt(r[12]), opt(r[13]),
        NUL if r[14] is None else ("t" if r[14] else "f"),
        opt(r[16]), str(r[17]), lst(r[18]), opt(r[19]), lst(r[20]),
    ]
    return FS.join(f)


def enc_type_row(r):
    # db, db_oid, schema_oid, type_oid, type_name, type_size, logical_type,
    # category, ext, parameters, parameter_types, varargs
    f = [
        r[0], str(r[1]), str(r[3]), opt(r[4]), r[5], opt(r[6]), r[7], opt(r[8]),
        opt(r[12]), lst(r[14]), lst(r[15]), opt(r[16]),
    ]
    return FS.join(f)


def enc_view_row(r):
    # schema_name, schema_oid, view_name, view_oid, sql
    return FS.join([r[2], str(r[3]), r[4], str(r[5]), r[11]])


def full(src, fnname):
    i = src.find("fn " + fnname)
    if i < 0:
        return ""
    j = src.find("{", i)
    depth = 0
    k = j
    while k < len(src):
        if src[k] == "{":
            depth += 1
        elif src[k] == "}":
            depth -= 1
            if depth == 0:
                break
        k += 1
    return src[j:k]


def getfn(files, fn):
    out = set()
    for p, s in files.items():
        if ("fn " + fn + "(") in s:
            out |= set(re.findall(r'"([A-Za-z_][A-Za-z0-9_]*)"', full(s, fn)))
    return out


def registry_names():
    files = {}
    for pat in ("functions/*.blood", "planner/*.blood"):
        for p in glob.glob(os.path.join(ROOT, pat)):
            files[p] = open(p).read()
    our = set()
    for f in [
        "scalar_exists", "w3_scalar_exists", "w4_scalar_exists", "w5_scalar_exists",
        "w6_scalar_exists", "w7_scalar_exists", "w8_scalar_exists", "w9_scalar_exists",
        "w9a_scalar_exists", "agg_kind_for", "w6a_kind_for", "w6b_kind_for",
        "w6c_kind_for", "w6d_kind_for", "w6j_kind_for", "w6e_window_known",
        "w7_table_exists", "w7_files_exists", "w7_is_pg_get_def",
    ]:
        our |= getfn(files, f)
    our |= set(["row_number", "rank", "dense_rank", "ntile", "lag", "lead", "first_value", "last_value"])
    for p, s in files.items():
        if p.endswith("w9c_ext.blood"):
            our |= set(re.findall(r'"((?:icu_)?collate_[a-z0-9_]+)"', s))
    our |= set([
        "collations", "database_size", "database_list", "metadata_info", "platform",
        "show", "show_tables", "show_tables_expanded", "storage_info", "table_info",
        "user_agent", "version", "functions", "pragma_collations", "pragma_database_size",
        "pragma_platform", "pragma_show", "pragma_table_info", "pragma_user_agent",
        "pragma_version",
    ])
    return {x for x in our if x and not x.startswith("__")}


def emit_array(name, rows):
    lines = [f"pub const {name}: [str; {len(rows)}] = ["]
    for r in rows:
        lines.append("    " + blit(r) + ",")
    lines.append("]")
    return "\n".join(lines)


def main():
    con = duckdb.connect()
    ver = con.sql("SELECT version()").fetchall()[0][0]
    if not ver.startswith("v2.0"):
        sys.exit(f"oracle must be DuckDB 2.0.x, got {ver}")
    fn_rows = con.sql("SELECT * FROM duckdb_functions()").fetchall()
    ty_rows = con.sql("SELECT * FROM duckdb_types()").fetchall()
    kw_rows = con.sql("SELECT * FROM duckdb_keywords()").fetchall()
    vw_rows = con.sql("SELECT * FROM duckdb_views() WHERE internal").fetchall()
    con.close()

    fn_names = {r[3].lower(): r[3] for r in fn_rows}
    requested = registry_names()
    missing = sorted(n for n in requested if n not in fn_names)
    allowed_missing = {
        "shell_history", "bit_not", "bitshiftleft", "bitshiftright",
        "coalesce", "extract", "ifnull", "similar_to_escape",
    }
    unexpected = [n for n in missing if n not in allowed_missing]
    if unexpected:
        sys.exit(f"registry names missing from oracle duckdb_functions(): {unexpected}")
    reg = sorted((fn_names[n] for n in requested if n in fn_names), key=lambda s: s.lower())
    fn_enc = [enc_func_row(r) for r in fn_rows]
    ty_enc = [enc_type_row(r) for r in ty_rows]
    kw_enc = [FS.join([r[0], r[1]]) for r in kw_rows]
    vw_enc = [enc_view_row(r) for r in vw_rows]

    out = [
        "/// Generated DuckDB 2.0.1 catalog snapshot tables for W7 introspection.",
        "/// Do not edit by hand: regenerate with tests/gen_w7_catalog_data.py.",
        f"/// Oracle: DuckDB {ver} (fresh in-memory connection).",
        "/// Sources: duckdb_functions() 3327 rows/1166 names, duckdb_types() 317",
        "/// rows/85 type_names/41 logical_type, duckdb_keywords() 508 rows/502",
        "/// distinct names, duckdb_views() WHERE internal 47 system views.",
        "/// Encoding: fields joined by U+001F, list items by U+001D, NULL = U+001E, whole-list NULL = U+001C.",
        "/// W7_REGISTRY_NAMES is the subset of oracle function names that buckdb's own",
        "/// scalar/aggregate/table/pragma registries claim (registry-coverage test).",
        "namespace bd.functions",
        "",
        emit_array("W7_FN_ROWS", fn_enc),
        "",
        emit_array("W7_TYPE_ROWS", ty_enc),
        "",
        emit_array("W7_KEYWORD_ROWS", kw_enc),
        "",
        emit_array("W7_SYS_VIEW_ROWS", vw_enc),
        "",
        emit_array("W7_REGISTRY_NAMES", reg),
        "",
    ]
    text = "\n".join(out)
    open(OUT, "w").write(text)
    print(f"wrote {OUT}: {len(text)} bytes")
    print(f"functions {len(fn_enc)} rows / {len(fn_names)} names; types {len(ty_enc)} rows; "
          f"keywords {len(kw_enc)} rows / {len(set(r[0] for r in kw_rows))} names; "
          f"views {len(vw_enc)} rows; registry names {len(reg)}")


if __name__ == "__main__":
    main()
