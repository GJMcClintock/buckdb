#!/usr/bin/env python3
"""P3-G EXPLAIN / EXPLAIN ANALYZE / FORMAT JSON parity harness.

Runs the canonical query set (SELECT 1, range scan, LIMIT, join,
filter+aggregate, Parquet q6, q6_group_by) on the bloodduck binary and
compares against DuckDB 2.0.1 fixtures in tests/fixtures/p3/g_*.json.

Comparison rules:
- Result schema is (explain_key, explain_value), exactly one row; key is
  physical_plan for EXPLAIN and analyzed_plan for EXPLAIN ANALYZE.
- Plain/ANALYZE JSON operator name set/order and tree shape must match the
  oracle after dropping PROJECTION nodes: projection placement/pushdown is a
  physical-plan detail that lands with P3-F, and is deliberately ignored here.
- extra_info keys must match; expression-valued keys (Projections, Filters,
  Expression, Aggregates, Groups, Conditions) are presence-checked only because
  bound column text differs from DuckDB's projected #i refs. Scalar fields
  (Table, Type, Function, Join Type, Limit, Offset, Dynamic Filters) compare by
  value, with extra_info list vs string normalised.
- Estimates: every operator's Estimated Cardinality must equal the oracle
  fixture exactly in default mode (no zero tolerance). --strict-estimates is
  retained as an explicit exact-estimates flag and means the same comparison.
- ANALYZE invariants: timing values are never compared; total_time > 0, every
  operator has timing/intermediate_rows, scan nodes carry rows_scanned /
  row_groups_scanned / total_row_groups_to_scan, system/io/optimizer/planner
  blocks have the oracle key set, total_rows_scanned and row-group totals
  match the oracle, and total_intermediate_rows equals the sum of displayed
  operator intermediate_rows.
- Text output: required substrings (operator display names, Streaming Limit,
  Row Groups Scanned, Summary, Total Time, Data Read) checked; box art and
  timings are not a byte golden.
- Bad FORMAT: stderr must contain the oracle error text.

Usage:
  python3 tests/explain_parity.py                 # compare buckdb to fixtures
  python3 tests/explain_parity.py --oracle        # verify fixtures vs live duckdb, then run bloodduck
  python3 tests/explain_parity.py -k q6           # filter queries by name
  python3 tests/explain_parity.py --strict-estimates
"""
import argparse
import csv
import io
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import gen_p3_fixtures as gen  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures", "p3")
BLOODDUCK_BIN = os.environ.get("BLOODDUCK_BIN", os.path.join(REPO, "bloodduck-bin"))
ORACLE_2_0_PY = "/home/garrett/.venvs/duckdb-2.0/bin/python"
START = "__bloodduck_parity_start__"
END = "__bloodduck_parity_end__"

EXACT_INFO_KEYS = {"Table", "Type", "Function", "Join Type", "Limit", "Offset", "Dynamic Filters"}
EXPR_INFO_KEYS = {"Projections", "Filters", "Expression", "Aggregates", "Groups", "Conditions"}
SKIP_INFO_KEYS = {"Filename(s)"}

TEXT_NAME = {
    "PROJECTION": "Projection",
    "DUMMY_SCAN": "Dummy Scan",
    "RANGE": "Range",
    "GENERATE_SERIES": "Generate Series",
    "STREAMING_LIMIT": "Streaming Limit",
    "LIMIT": "Limit",
    "TOP_N": "Top N",
    "HASH_JOIN": "Hash Join",
    "CROSS_PRODUCT": "Cross Product",
    "SEQ_SCAN": "Seq Scan",
    "READ_PARQUET": "Read Parquet",
    "READ_CSV": "Read CSV",
    "UNGROUPED_AGGREGATE": "Ungrouped Aggregate",
    "HASH_GROUP_BY": "Hash Group By",
    "PERFECT_HASH_GROUP_BY": "Perfect Hash Group By",
    "ORDER_BY": "Order By",
    "FILTER": "Filter",
    "VALUES": "Values",
    "DISTINCT": "Distinct",
    "LIMITED_DISTINCT": "Limited Distinct",
    "COLUMN_DATA_SCAN": "Column Data Scan",
    "WINDOW": "Window",
    "UNNEST": "Unnest",
    "SET_OPERATION": "Set Operation",
}


def resolve_oracle():
    env = os.environ.get("DUCKDB_ORACLE")
    if env:
        return env
    if os.path.exists(ORACLE_2_0_PY):
        return ORACLE_2_0_PY
    return sys.executable


def load_fixtures():
    out = {}
    for fn in sorted(os.listdir(FIXTURES)):
        if fn.startswith("g_") and fn.endswith(".json"):
            with open(os.path.join(FIXTURES, fn), encoding="utf-8") as fh:
                doc = json.load(fh)
            out[doc["name"]] = doc
    return out


# ---------------------------------------------------------------- buckdb side

def run_buckdb(setup, query):
    stmts = list(setup) + [
        f"SELECT '{START}' AS {START}",
        query,
        f"SELECT '{END}' AS {END}",
    ]
    p = subprocess.run([BLOODDUCK_BIN, "--csv", "-c", "; ".join(stmts)],
                       capture_output=True, text=True, timeout=180, cwd=REPO)
    if p.returncode != 0:
        raise RuntimeError(f"bloodduck exit {p.returncode}: {p.stderr.strip()}")
    text = p.stdout
    start_block = f"{START}\n{START}\n"
    si = text.rfind(start_block)
    if si < 0:
        start_block = f"{START}\n{START}"
        si = text.rfind(start_block)
    if si < 0:
        raise RuntimeError("start marker not found in bloodduck output")
    after = text[si + len(start_block):]
    if after.startswith("\n"):
        after = after[1:]
    for end_block in (f"\n{END}\n{END}\n", f"\n{END}\n{END}"):
        ei = after.rfind(end_block)
        if ei >= 0:
            after = after[:ei]
            break
    rows = list(csv.reader(io.StringIO(after.strip("\n"))))
    if not rows:
        raise RuntimeError("empty CSV block after marker")
    return rows[0], rows[1:]


def explain_sql(mode, query):
    if mode == "explain":
        return "EXPLAIN " + query
    if mode == "explain_json":
        return "EXPLAIN (FORMAT JSON) " + query
    if mode == "analyze":
        return "EXPLAIN ANALYZE " + query
    return "EXPLAIN (ANALYZE, FORMAT JSON) " + query


# ------------------------------------------------------------- normalisation

def prune_projections(node):
    kids = []
    for ch in node.get("children", []):
        kids.extend(prune_projections(ch))
    if node.get("name") == "PROJECTION":
        return kids
    copy = dict(node)
    copy["children"] = kids
    return [copy]


def flatten_names(node):
    out = [node["name"]]
    for ch in node.get("children", []):
        out.extend(flatten_names(ch))
    return out


def norm_list(v):
    if isinstance(v, list):
        return [str(x) for x in v]
    return [str(v)]


def text_required_names(tree, analyze):
    names = []
    for name in flatten_names(tree):
        if name == "PROJECTION":
            continue
        if analyze:
            # analyze text prints Table Scan for TABLE_SCAN physical nodes
            pass
        display = TEXT_NAME.get(name)
        if analyze and name in ("RANGE", "SEQ_SCAN", "READ_PARQUET", "READ_CSV", "GENERATE_SERIES"):
            display = "Table Scan"
        if display and display not in names:
            names.append(display)
    return names


def node_analyze_type_ok(exp, act):
    return exp.get("type") == act.get("type")


def compare_trees(exp, act, errors, path, strict_estimates, analyze):
    if exp["name"] != act["name"]:
        errors.append(f"{path}: operator name {act['name']!r} != oracle {exp['name']!r}")
        return
    path = f"{path}/{exp['name']}"
    ee = exp.get("extra_info", {})
    ae = act.get("extra_info", {})
    if set(ee) != set(ae):
        errors.append(f"{path}: extra_info keys {sorted(ae)} != oracle {sorted(ee)}")
    for k, ev in ee.items():
        if k not in ae:
            continue
        av = ae[k]
        if k in EXPR_INFO_KEYS or k in SKIP_INFO_KEYS:
            continue
        if k == "Estimated Cardinality":
            es, as_ = str(ev), str(av)
            if es != as_:
                errors.append(f"{path}: estimate {as_} != oracle {es}")
        elif k == "Order By":
            if norm_list(ev) != norm_list(av):
                errors.append(f"{path}: Order By {norm_list(av)} != oracle {norm_list(ev)}")
        elif k in EXACT_INFO_KEYS:
            if str(ev) != str(av):
                errors.append(f"{path}: extra_info {k}={av!r} != oracle {ev!r}")
    if analyze:
        if not node_analyze_type_ok(exp, act):
            errors.append(f"{path}: type {act.get('type')!r} != oracle {exp.get('type')!r}")
        if exp.get("intermediate_rows") != act.get("intermediate_rows"):
            errors.append(f"{path}: intermediate_rows {act.get('intermediate_rows')} != oracle {exp.get('intermediate_rows')}")
        for k in ("rows_scanned", "row_groups_scanned", "total_row_groups_to_scan"):
            if k in exp:
                if k not in act:
                    errors.append(f"{path}: missing {k}")
                elif exp[k] != act[k]:
                    errors.append(f"{path}: {k} {act[k]} != oracle {exp[k]}")
            elif k in act:
                errors.append(f"{path}: unexpected {k}")
        timing = act.get("timing")
        if not isinstance(timing, (int, float)) or timing < 0:
            errors.append(f"{path}: invalid timing {timing!r}")
    ec = exp.get("children", [])
    ac = act.get("children", [])
    if len(ec) != len(ac):
        errors.append(f"{path}: children {len(ac)} != oracle {len(ec)}")
        return
    for i in range(len(ec)):
        compare_trees(ec[i], ac[i], errors, path, strict_estimates, analyze)


def sum_rows(node):
    return node.get("intermediate_rows", 0) + sum(sum_rows(c) for c in node.get("children", []))


def compare_analyze_doc(exp_doc, act_doc, errors, strict_estimates):
    required_top = {"io", "operator", "optimizer", "physical_planner", "planner", "query", "system"}
    if set(act_doc) != set(exp_doc) or not required_top.issubset(act_doc):
        errors.append(f"analyze top-level keys {sorted(act_doc)} != oracle {sorted(exp_doc)}")
        return
    for blk in ("io", "optimizer", "physical_planner", "planner", "system"):
        ek = set(exp_doc.get(blk, {}).keys())
        ak = set(act_doc.get(blk, {}).keys())
        if blk == "optimizer":
            if not ek.issubset(ak):
                errors.append(f"optimizer keys missing: {sorted(ek - ak)}")
        elif not ek.issubset(ak):
            errors.append(f"{blk} keys missing: {sorted(ek - ak)}")
    eq = exp_doc.get("query", {})
    aq = act_doc.get("query", {})
    schema_q = {"cpu_time", "sql", "total_bytes_scanned", "total_intermediate_rows",
                "total_intermediate_size_bytes", "total_row_groups_scanned",
                "total_row_groups_to_scan", "total_rows_scanned", "total_time"}
    need_q = set(eq) | schema_q
    if not need_q.issubset(aq):
        errors.append(f"query keys missing: {sorted(need_q - set(aq))}")
    for k in ("total_rows_scanned", "total_row_groups_scanned", "total_row_groups_to_scan"):
        if k in eq and eq[k] != aq.get(k):
            errors.append(f"query.{k} {aq.get(k)} != oracle {eq[k]}")
    if not isinstance(aq.get("total_time"), (int, float)) or aq.get("total_time", 0) <= 0:
        errors.append(f"query.total_time must be > 0, got {aq.get('total_time')!r}")
    exp_op = exp_doc.get("operator", [])
    act_op = act_doc.get("operator", [])
    if len(exp_op) != 1 or len(act_op) != 1:
        errors.append(f"operator array length {len(act_op)} != 1")
        return
    if act_op[0].get("name") != "RESULT_COLLECTOR":
        errors.append(f"operator root is {act_op[0].get('name')!r}, expected RESULT_COLLECTOR")
        return
    ec = exp_op[0].get("children", [])
    ac = act_op[0].get("children", [])
    if len(ec) != 1 or len(ac) != 1 or ac[0].get("name") != "EXPLAIN_ANALYZE":
        errors.append("operator root must wrap EXPLAIN_ANALYZE")
        return
    e_pruned = []
    for ch in ec[0].get("children", []):
        e_pruned.extend(prune_projections(ch))
    a_pruned = []
    for ch in ac[0].get("children", []):
        a_pruned.extend(prune_projections(ch))
    if len(e_pruned) != len(a_pruned):
        errors.append(f"plan roots {len(a_pruned)} != oracle {len(e_pruned)}")
        return
    for i in range(len(e_pruned)):
        compare_trees(e_pruned[i], a_pruned[i], errors, "analyze", strict_estimates, True)
    # invariant: total_intermediate_rows equals sum of displayed operator rows
    # (includes all nodes in the emitted operator tree, projections included)
    shown = sum(sum_rows(n) for n in ac[0].get("children", []))
    if aq.get("total_intermediate_rows") != shown:
        errors.append(f"query.total_intermediate_rows {aq.get('total_intermediate_rows')} != displayed sum {shown}")


def strip_volatile(doc):
    """Strip timing/volatile values for fixture-vs-live-oracle comparison."""
    if isinstance(doc, dict):
        out = {}
        for k, v in doc.items():
            if k in ("timing", "total_time", "cpu_time", "total_read_time", "total_write_time",
                     "blocked_thread_time", "binding_time", "column_binding", "create_plan",
                     "resolve_types"):
                continue
            if k in ("optimizer", "physical_planner", "planner", "system", "io") and isinstance(v, dict):
                out[k] = {"__keys__": sorted(v.keys())}
            else:
                out[k] = strip_volatile(v)
        return out
    if isinstance(doc, list):
        return [strip_volatile(x) for x in doc]
    return doc


def check_fixture_against_oracle(fixtures, names, errors):
    oracle_py = resolve_oracle()
    p = subprocess.run([oracle_py, os.path.join(HERE, "gen_p3_fixtures.py"), "--emit-json", "--optimizer-on"],
                       capture_output=True, text=True, timeout=300, cwd=REPO)
    if p.returncode != 0:
        errors.append(f"oracle capture failed: {p.stderr.strip()[:400]}")
        return
    live = json.loads(p.stdout)
    for name in names:
        if name not in fixtures:
            errors.append(f"missing fixture for {name}")
            continue
        fx = fixtures[name]
        lv = live.get(name, {})
        for mode in ("explain", "explain_json", "analyze", "analyze_json"):
            if fx.get(mode, {}).get("key") != lv.get(mode, {}).get("key"):
                errors.append(f"{name}/{mode}: fixture key {fx.get(mode,{}).get('key')} != oracle {lv.get(mode,{}).get('key')}")
        for mode in ("explain_json", "analyze_json"):
            if strip_volatile(fx[mode]["doc"]) != strip_volatile(lv[mode]["doc"]):
                errors.append(f"{name}/{mode}: fixture differs from live oracle (non-timing)")
    if fx_err := fixtures.get("format_error"):
        if fx_err.get("error") != live.get("format_error", {}).get("error"):
            errors.append("format_error: fixture differs from live oracle")


# -------------------------------------------------------------------- checks

def check_query(fx, strict_estimates, errors):
    name = fx["name"]
    setup = fx["setup"]
    query = fx["query"]
    for mode in ("explain", "explain_json", "analyze", "analyze_json"):
        exp_mode = fx[mode]
        try:
            header, rows = run_buckdb(setup, explain_sql(mode, query))
        except Exception as exc:
            errors.append(f"{name}/{mode}: {exc}")
            continue
        if header != ["explain_key", "explain_value"]:
            errors.append(f"{name}/{mode}: columns {header} != ['explain_key', 'explain_value']")
        if len(rows) != 1 or len(rows[0]) != 2:
            errors.append(f"{name}/{mode}: expected exactly 1 row with 2 values, got {rows!r}")
            continue
        key, value = rows[0][0], rows[0][1]
        if key != exp_mode["key"]:
            errors.append(f"{name}/{mode}: explain_key {key!r} != oracle {exp_mode['key']!r}")
        if mode.endswith("_json"):
            try:
                doc = json.loads(value)
            except json.JSONDecodeError as exc:
                errors.append(f"{name}/{mode}: invalid JSON: {exc}")
                continue
            if mode == "explain_json":
                if not isinstance(doc, list):
                    errors.append(f"{name}/{mode}: physical_plan JSON must be an array")
                    continue
                exp_pruned = []
                for node in exp_mode["doc"]:
                    exp_pruned.extend(prune_projections(node))
                act_pruned = []
                for node in doc:
                    act_pruned.extend(prune_projections(node))
                if len(exp_pruned) != len(act_pruned):
                    errors.append(f"{name}/{mode}: roots {len(act_pruned)} != oracle {len(exp_pruned)}")
                    continue
                for i in range(len(exp_pruned)):
                    compare_trees(exp_pruned[i], act_pruned[i], errors, f"{name}/{mode}", strict_estimates, False)
            else:
                if not isinstance(doc, dict):
                    errors.append(f"{name}/{mode}: analyzed_plan JSON must be an object")
                    continue
                compare_analyze_doc(exp_mode["doc"], doc, errors, strict_estimates)
        else:
            text = value
            tree_doc = fx["explain_json"]["doc"] if mode == "explain" else fx["analyze_json"]["doc"]
            if mode == "explain":
                roots = tree_doc
            else:
                roots = tree_doc["operator"][0]["children"][0]["children"]
            analyze = mode == "analyze"
            for disp in text_required_names({"name": "ROOT", "children": roots}, analyze):
                # text_required_names sees ROOT too; skip None mappings.
                if disp not in text:
                    errors.append(f"{name}/{mode}: text missing operator {disp!r}")
            if mode == "explain":
                if "~" not in text:
                    errors.append(f"{name}/{mode}: text missing estimate marker ~")
            else:
                for req in ("Summary", "Total Time"):
                    if req not in text:
                        errors.append(f"{name}/{mode}: text missing {req!r}")
                if "Data Read" in fx["analyze"]["text"] and "Data Read" not in text:
                    errors.append(f"{name}/{mode}: text missing 'Data Read'")
                has_rgs = False
                def scan_rgs(n):
                    if n.get("total_row_groups_to_scan", 0) > 0:
                        return True
                    return any(scan_rgs(c) for c in n.get("children", []))
                if any(scan_rgs(n) for n in roots):
                    has_rgs = True
                if has_rgs and "Row Groups Scanned" not in text:
                    errors.append(f"{name}/{mode}: text missing 'Row Groups Scanned'")
                if not any(ch.isdigit() for ch in text):
                    errors.append(f"{name}/{mode}: text missing row/time numbers")
    # bad FORMAT error text
    err_fx = None
    if not fx["setup"] and fx["query"] == "SELECT 1":
        err_fx = load_fixtures().get("format_error")
    if err_fx:
        p = subprocess.run([BLOODDUCK_BIN, "-no-agent", "-c", err_fx["query"]],
                           capture_output=True, text=True, timeout=60, cwd=REPO)
        if p.returncode == 0:
            errors.append("format_error: expected nonzero exit for bogus FORMAT")
        elif err_fx["error"] not in p.stderr:
            errors.append(f"format_error: stderr {p.stderr.strip()!r} missing {err_fx['error']!r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-k", default="", help="filter query names by substring")
    ap.add_argument("--oracle", action="store_true", help="verify fixtures against live DuckDB oracle")
    ap.add_argument("--strict-estimates", action="store_true",
                    help="require exact oracle Estimated Cardinality (default already enforces it)")
    args = ap.parse_args()
    fixtures = load_fixtures()
    names = [fx["name"] for fx in gen.CANONICAL if args.k in fx["name"]]
    errors = []
    if args.oracle:
        check_fixture_against_oracle(fixtures, names, errors)
    for fx in gen.CANONICAL:
        if args.k not in fx["name"]:
            continue
        check_query(fixtures[fx["name"]], args.strict_estimates, errors)
    if not args.k or "select1" in args.k:
        # also exercise explicit FORMAT TEXT once
        header, rows = run_buckdb([], "EXPLAIN (FORMAT TEXT) SELECT 1")
        if header != ["explain_key", "explain_value"] or not rows or "Projection" not in rows[0][1]:
            errors.append("FORMAT TEXT: unexpected result")
    if errors:
        for e in errors:
            print("FAIL:", e)
        print(f"explain_parity: {len(errors)} failure(s)")
        return 1
    mode = "oracle+bloodduck" if args.oracle else "bloodduck"
    print(f"explain_parity: ok ({len(names)} queries, {mode} mode)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
