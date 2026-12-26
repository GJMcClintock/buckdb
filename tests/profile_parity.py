#!/usr/bin/env python3
"""P3-H profile emission harness (DuckDB 2.0.1 JSON shape + CLI destinations).

Runs the bloodduck CLI with profiling settings and checks:
- JSON output file has the profile document schema (no EXPLAIN_ANALYZE wrapper,
  parser block, profile-shaped operator tree, no total_bytes_scanned on scans);
- query_tree output file is the Summary + operator box text;
- empty profiling_output stages output on the terminal (DuckDB CLI writes it to stderr,
  so stderr is checked alongside the query result on stdout);
- disabled profiling emits no profile text;
- profiling_coverage='ALL' emits real statement operators for DDL/DML/SET;
- html/yaml/compact/graphviz/mermaid renderers and their extension maps match the oracle;
- profiling_renderer_settings accepts MAP/{k=v} and rejects colon/quoted forms;
- bare PRAGMA enable_profiling only fills an unset format.

Usage: python3 tests/profile_parity.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = (
    os.environ.get("BLOODDUCK_BIN")
    or os.path.join(os.path.dirname(HERE), "bloodduck-bin")
)
if not os.path.exists(BIN):
    alt = os.path.join(os.path.dirname(HERE), "bloodduck-fix")
    if os.path.exists(alt):
        BIN = alt

JSON_TOP_KEYS = {
    "io", "operator", "optimizer", "parser", "physical_planner", "planner", "query", "system",
}
QUERY_KEYS = {
    "cpu_time", "sql", "total_intermediate_rows",
    "total_intermediate_size_bytes", "total_row_groups_scanned",
    "total_row_groups_to_scan", "total_rows_scanned", "total_time",
}
IO_KEYS = {
    "total_bytes_read", "total_bytes_written", "total_read_operations",
    "total_read_time", "total_write_operations", "total_write_time",
}
SYSTEM_KEYS = {
    "blocked_thread_time", "peak_buffer_memory", "peak_streaming_buffer_size",
    "peak_temp_dir_size", "total_bytes_spilled", "total_memory_allocated",
}


def run(sql):
    p = subprocess.run([BIN, "--csv", "-c", sql], capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"exit {p.returncode}: {p.stderr.strip()}")
    return p.stdout, p.stderr


def run_raw(sql):
    return subprocess.run([BIN, "--csv", "-c", sql], capture_output=True, text=True, timeout=60)


def walk_ops(nodes):
    for node in nodes:
        yield node
        yield from walk_ops(node.get("children", []))


def check_json_doc(doc):
    assert set(doc.keys()) == JSON_TOP_KEYS, sorted(doc.keys())
    assert set(doc["io"].keys()) == IO_KEYS, sorted(doc["io"].keys())
    assert set(doc["system"].keys()) == SYSTEM_KEYS, sorted(doc["system"].keys())
    assert "total_time" in doc["parser"]
    assert "total_time" in doc["optimizer"]
    assert "binding_time" in doc["planner"]
    ops = doc["operator"]
    assert isinstance(ops, list) and len(ops) == 1
    root = ops[0]
    assert root["name"] == "RESULT_COLLECTOR" and root["type"] == "RESULT_COLLECTOR"
    kids = root["children"]
    assert isinstance(kids, list) and len(kids) >= 1
    # Oracle 2.0.1 omits total_bytes_scanned when the plan has scan stats.
    has_scan_stats = any("row_groups_scanned" in n for n in walk_ops(ops))
    qkeys = set(doc["query"].keys())
    if has_scan_stats:
        assert qkeys == QUERY_KEYS, sorted(qkeys)
    else:
        assert qkeys == QUERY_KEYS | {"total_bytes_scanned"}, sorted(qkeys)
    for node in walk_ops(ops):
        assert node["name"] != "EXPLAIN_ANALYZE" and node["type"] != "EXPLAIN_ANALYZE"
        for k in ("name", "type", "timing", "intermediate_rows", "extra_info", "children"):
            assert k in node, (node.get("name"), k)


def main():
    if not (os.path.isfile(BIN) and os.access(BIN, os.X_OK)):
        print(f"bloodduck binary not found: {BIN}")
        return 2
    tmp = tempfile.mkdtemp(prefix="p3h-profile-")
    failures = []

    def case(name, fn):
        try:
            fn()
            print(f"ok    {name}")
        except Exception as e:
            failures.append((name, str(e)))
            print(f"FAIL  {name}: {e}")

    def json_file():
        path = os.path.join(tmp, "profile.json")
        out, _ = run(
            f"SET enable_profiling='json'; SET profiling_output='{path}'; "
            "SELECT i FROM range(5) t(i) WHERE i < 3;")
        assert "1" in out and "Total Time" not in out
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        check_json_doc(doc)
        assert "total_bytes_scanned" not in doc["query"]
        root = doc["operator"][0]
        assert len(root["children"]) == 1
        filt = root["children"][0]
        assert filt["name"] == "FILTER" and filt["type"] == "FILTER", filt.get("name")
        assert len(filt["children"]) == 1
        scan = filt["children"][0]
        assert scan["name"] == "RANGE" and scan["type"] == "TABLE_SCAN", scan.get("name")
        assert doc["query"]["total_intermediate_rows"] >= 1

    def pragma_forms():
        path = os.path.join(tmp, "profile_pragma.json")
        out, _ = run(
            f"PRAGMA profiling_output='{tmp}/unused.txt'; "
            "SET enable_profiling='json'; "
            f"PRAGMA profiling_output='{path}'; SELECT 1;")
        assert "Total Time" not in out
        with open(path, "r", encoding="utf-8") as f:
            check_json_doc(json.load(f))

    def text_file():
        path = os.path.join(tmp, "profile.txt")
        out, _ = run(
            f"SET enable_profiling='query_tree'; SET profiling_output='{path}'; "
            "SELECT 42 AS x;")
        assert "Total Time" not in out
        with open(path, "r", encoding="utf-8") as f:
            txt = f.read()
        assert "Summary" in txt and "Total Time" in txt
        assert "Projection" in txt and "Dummy Scan" in txt

    def stdout_emission():
        out, err = run("PRAGMA enable_profiling; SELECT 1 AS one;")
        merged = out + err
        assert "Total Time" in merged, merged
        assert "1" in out and "one" in out

    def bare_pragma_keeps_explicit():
        path = os.path.join(tmp, "profile_bare_keep.json")
        out, err = run(
            "SET enable_profiling='json'; PRAGMA enable_profiling; "
            f"SET profiling_output='{path}'; SELECT 1;")
        assert os.path.exists(path)
        with open(path, "r", encoding="utf-8") as f:
            check_json_doc(json.load(f))

    def disabled_silent():
        out, err = run("SELECT 1 AS one;")
        assert "Total Time" not in (out + err) and "operator" not in (out + err)

    def coverage_all_dml():
        path = os.path.join(tmp, "dml.json")
        run(
            f"SET enable_profiling='json'; SET profiling_output='{path}'; "
            "SET profiling_coverage='ALL'; CREATE TABLE t(a INT); "
            "INSERT INTO t VALUES (1);")
        assert os.path.exists(path)
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        check_json_doc(doc)
        ops = [n["name"] for n in walk_ops(doc["operator"])]
        assert "BATCH_INSERT" in ops and "COLUMN_DATA_SCAN" in ops, ops

    def coverage_all_statements():
        cases = [
            ("CREATE TABLE t(a INT);", ["CREATE_TABLE"]),
            ("CREATE TABLE t(a INT); INSERT INTO t VALUES (1),(2);",
             ["BATCH_INSERT", "COLUMN_DATA_SCAN"]),
            ("CREATE TABLE t(a INT); INSERT INTO t VALUES (1),(2); DELETE FROM t WHERE a=1;",
             ["DELETE", "SEQ_SCAN"]),
            ("CREATE TABLE t(a INT); INSERT INTO t VALUES (1),(2); UPDATE t SET a=a+1;",
             ["UPDATE", "PROJECTION", "SEQ_SCAN"]),
            ("CREATE TABLE t(a INT); CREATE VIEW v AS SELECT * FROM t;", ["CREATE_VIEW"]),
            ("DROP TABLE IF EXISTS nope;", ["DROP"]),
            ("SET profiling_renderer_settings='{}';", ["SET"]),
        ]
        for i, (sql, expected) in enumerate(cases):
            path = os.path.join(tmp, f"cov_{i}.json")
            if os.path.exists(path):
                os.remove(path)
            run(
                f"SET enable_profiling='json'; SET profiling_output='{path}'; "
                f"SET profiling_coverage='ALL'; {sql}")
            assert os.path.exists(path), f"missing profile for {sql}"
            with open(path, "r", encoding="utf-8") as f:
                doc = json.load(f)
            check_json_doc(doc)
            ops = [n["name"] for n in walk_ops(doc["operator"])]
            for name in expected:
                assert name in ops, (sql, name, ops)
            assert "DUMMY_SCAN" not in ops[1:], (sql, ops)

    def coverage_select_skips_dml():
        path = os.path.join(tmp, "select_only.json")
        run(
            f"SET enable_profiling='json'; SET profiling_output='{path}'; "
            "CREATE TABLE t(a INT); INSERT INTO t VALUES (1);")
        assert not os.path.exists(path)

    def no_output_format():
        path = os.path.join(tmp, "no_output.json")
        out, _ = run(
            f"SET enable_profiling='json'; SET profiling_output='{path}'; "
            "SET enable_profiling='no_output'; SELECT 1;")
        assert "Total Time" not in out
        assert not os.path.exists(path)

    def renderer_formats():
        checks = {
            "html": ["<!DOCTYPE html>", "<title>DuckDB Query Plan</title>"],
            "yaml": ["- name: \"RESULT_COLLECTOR\"", "\"Cardinality\": \"0\""],
            "compact": ["QUERY (time=", "RESULT_COLLECTOR (rows=0"],
            "graphviz": ["digraph G {", "node_0_0", "node_0_0 -> node_0_1;"],
            "mermaid": ["flowchart TD", "node_0_0", "node_0_0 --> node_0_1"],
        }
        for fmt, needles in checks.items():
            path = os.path.join(tmp, f"fmt_{fmt}.{fmt}")
            if os.path.exists(path):
                os.remove(path)
            run(
                f"SET enable_profiling='{fmt}'; SET profiling_output='{path}'; "
                "SELECT i FROM range(5) t(i) WHERE i < 3;")
            with open(path, "r", encoding="utf-8") as f:
                txt = f.read()
            for needle in needles:
                assert needle in txt, (fmt, needle, txt[:200])

    def extension_map():
        accepted = [("graphviz", "graphviz"), ("mermaid", "mermaid"),
                    ("yaml", "yaml"), ("compact", "compact"), ("html", "html")]
        for fmt, ext in accepted:
            path = os.path.join(tmp, f"ext_{fmt}.{ext}")
            run(f"SET enable_profiling='{fmt}'; SET profiling_output='{path}'; SELECT 1;")
        rejected = [("graphviz", "dot"), ("graphviz", "gv"), ("graphviz", "mmd"),
                    ("mermaid", "mmd"), ("mermaid", "dot"), ("yaml", "yml")]
        for fmt, ext in rejected:
            path = os.path.join(tmp, f"bad_{fmt}.{ext}")
            p = run_raw(f"SET enable_profiling='{fmt}'; SET profiling_output='{path}'; SELECT 1;")
            assert p.returncode != 0, (fmt, ext)
            assert f"Invalid output file type: {ext}" in (p.stdout + p.stderr), (fmt, ext, p.stderr)

    def renderer_settings():
        run("SET profiling_renderer_settings={'max_extra_lines':'0'}; SELECT 1;")
        run("SET profiling_renderer_settings='{max_extra_lines=0}'; SELECT 1;")
        run("SET profiling_renderer_settings='{}'; SELECT 1;")
        bad = "SET profiling_renderer_settings='{''max_extra_lines'': ''0''}'; SELECT 1;"
        p = run_raw(bad)
        assert p.returncode != 0
        assert "MAP(VARCHAR, VARCHAR)" in p.stderr and "can't be cast" in p.stderr, p.stderr
        p2 = run_raw("SET profiling_renderer_settings='{\"max_extra_lines\":\"0\"}'; SELECT 1;")
        assert p2.returncode != 0 and "can't be cast" in p2.stderr, p2.stderr

    case("profile json file schema", json_file)
    case("pragma output/enable_profiling forms", pragma_forms)
    case("profile query_tree text file", text_file)
    case("profile stdout emission", stdout_emission)
    case("bare pragma keeps explicit format", bare_pragma_keeps_explicit)
    case("profile disabled emits nothing", disabled_silent)
    case("profiling_coverage=ALL covers DML", coverage_all_dml)
    case("profiling_coverage=ALL statement operators", coverage_all_statements)
    case("profiling_coverage=SELECT skips DML", coverage_select_skips_dml)
    case("no_output emits nothing", no_output_format)
    case("profile html/yaml/compact/graphviz/mermaid", renderer_formats)
    case("profile extension map", extension_map)
    case("profiling_renderer_settings map forms", renderer_settings)

    shutil.rmtree(tmp, ignore_errors=True)
    total = 13
    print(f"\n{total - len(failures)}/{total} profile emission checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
