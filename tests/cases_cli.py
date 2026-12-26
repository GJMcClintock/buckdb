"""CLI regression cases for bloodduck.

`CASES` holds ordinary SQL-level cases loaded by tests/parity_v02.py (the same loader
pattern as cases_w*/cases_p*): DML/DDL and RETURNING behaviour through `--csv -c`.

Running this file directly runs `CLI_GOLDENS`: exact CLI flag / dot-command outputs
captured from the DuckDB 2.0.1 shell oracle (`duckdb -no-agent`).
"""
import os
import shutil
import subprocess
import sys
import tempfile

CASES = [
    {"name": "p8_cli_dml_does_not_change_select",
     "setup": [],
     "query": "CREATE TABLE t(a int); INSERT INTO t VALUES (1),(2); UPDATE t SET a=a+1; "
              "DELETE FROM t WHERE a=2; SELECT a FROM t ORDER BY a",
     "note": "DML statements without RETURNING print nothing"},
    {"name": "p8_cli_insert_returning_rows",
     "setup": [],
     "query": "CREATE TABLE t(a int); INSERT INTO t VALUES (2) RETURNING a",
     "note": "INSERT ... RETURNING still prints its rows"},
    {"name": "p8_cli_update_returning_rows",
     "setup": ["CREATE TABLE t(a int)", "INSERT INTO t VALUES (1)"],
     "query": "UPDATE t SET a=a*10 RETURNING a",
     "note": "UPDATE ... RETURNING still prints its rows"},
    {"name": "p8_cli_delete_returning_rows",
     "setup": ["CREATE TABLE t(a int)", "INSERT INTO t VALUES (1)"],
     "query": "DELETE FROM t WHERE a=1 RETURNING a",
     "note": "DELETE ... RETURNING still prints its rows"},
    {"name": "p8_cli_ddl_then_select",
     "setup": [],
     "query": "CREATE TABLE t(a int); ALTER TABLE t ADD COLUMN b varchar; "
              "INSERT INTO t VALUES (1,'x'); CREATE VIEW v AS SELECT a, b FROM t; "
              "SELECT * FROM v",
     "note": "DDL statements print nothing but affect later queries"},
    {"name": "p8_cli_ctas_then_select",
     "setup": [],
     "query": "CREATE TABLE t AS SELECT 1 AS a UNION ALL SELECT 2; SELECT sum(a) AS s FROM t",
     "note": "CREATE TABLE AS is silent"},
]

# Golden CLI checks. args are passed to the binary; stdin is optional; files are written
# into a fresh temp cwd; HOME is isolated so ~/.duckdb_history never leaks between tests.
AGENT_HELP_OUTPUT = (
    "agent mode: {label}\n"
    "output: markdown tables; a result of up to 1000 rows and 10000 bytes is rendered whole, "
    "a larger one as its first and last rows with the count (.maxrows N, .maxbytes N; -1 / 0 = all); "
    "cells are cut at 500 chars (.maxcellwidth N); the footer has the row count and, when the whole "
    "result was read, an order-independent hash of it; errors are JSON on stderr\n"
    "tips: .tables lists tables with their columns; duckdb_functions() has descriptions and examples; "
    "duckdb_types() lists data types\n"
    "switches: -agent / -no-agent force the mode, and so does DUCKDB_AGENT_MODE=1 / 0 in the "
    "environment (the flags win); an output mode flag (-csv, -json, ...) leaves it off\n"
)
CLI_GOLDENS = [
    {"name": "flag_csv_mode",
     "args": ["-no-agent", "-csv", "-c", "SELECT 1 AS a, 'x,y' AS b, NULL AS c"],
     "out": "a,b,c\n1,\"x,y\",NULL\n"},
    {"name": "flag_csv_noheader",
     "args": ["-no-agent", "-csv", "-noheader", "-c", "SELECT 1 AS a"],
     "out": "1\n"},
    {"name": "flag_json_shape",
     "args": ["-no-agent", "-json", "-c", "SELECT 1 AS a, 'x' AS b, NULL AS c"],
     "out": "[{\"a\":1,\"b\":\"x\",\"c\":null}]\n"},
    {"name": "flag_line_mode",
     "args": ["-no-agent", "-line", "-c", "SELECT 1 AS a, 'x' AS b"],
     "out": "    a = 1\n    b = x\n"},
    {"name": "flag_markdown_mode",
     "args": ["-no-agent", "-markdown", "-c", "SELECT 1 AS a, 'x' AS b"],
     "out": "| a | b |\n|--:|---|\n| 1 | x |\n"},
    {"name": "flag_box_default_header",
     "args": ["-no-agent", "-header", "-c", "SELECT 1 AS a"],
     "out": "┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n"},
    {"name": "flag_multiple_c",
     "args": ["-no-agent", "-c", "SELECT 1 AS a", "-c", "SELECT 2 AS b"],
     "out": "┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n"
            "┌───────┐\n│   b   │\n│ int32 │\n├───────┤\n│     2 │\n└───────┘\n"},
    {"name": "flag_bail_stops",
     "args": ["-no-agent", "-bail", "-c", "SELECT 1 AS a; SELECT bogus_col; SELECT 2 AS b"],
     "rc": 1,
     "out": "┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n"},
    {"name": "flag_cmd_before_c",
     "args": ["-no-agent", "-cmd", ".print hi", "-c", "SELECT 1 AS a"],
     "out": "hi\n┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n"},
    {"name": "flag_f_script",
     "args": ["-no-agent", "-f", "s.sql"],
     "files": {"s.sql": ".print in_f\nSELECT 2 AS b;\n"},
     "out": "in_f\n┌───────┐\n│   b   │\n│ int32 │\n├───────┤\n│     2 │\n└───────┘\n"},
    {"name": "flag_init_script",
     "args": ["-no-agent", "-init", "i.sql", "-c", "SELECT 1 AS a"],
     "files": {"i.sql": ".print in_i\n"},
     "out": "in_i\n┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n"},
    {"name": "flag_storage_version_valid",
     "args": ["-no-agent", "-storage-version", "v1.0.0", "-c", "SELECT 1 AS a"],
     "out": "┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n"},
    {"name": "flag_storage_version_bogus",
     "args": ["-no-agent", "-storage-version", "bogus", "-c", "SELECT 1"],
     "rc": 0, "out": "", "err_contains": "unknown argument (bogus) for '-storage-version'"},
    {"name": "flag_readonly_memory_error",
     "args": ["-no-agent", "-readonly", "-c", "SELECT 1"],
     "rc": 1, "out": "", "err_contains": "Cannot launch in-memory database in read-only mode!"},
    {"name": "dml_silent_in_c_mode",
     "args": ["-no-agent", "-c",
              "CREATE TABLE t(a int); INSERT INTO t VALUES (1),(2); UPDATE t SET a=3; "
              "DELETE FROM t WHERE a=1"],
     "out": ""},
    {"name": "dml_returning_prints",
     "args": ["-no-agent", "-c", "CREATE TABLE t(a int); INSERT INTO t VALUES (1) RETURNING *"],
     "out": "┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n"},
    {"name": "dot_changes_sequence",
     "args": ["-no-agent"],
     "stdin": ".changes on\nCREATE TABLE t(a int);\nINSERT INTO t VALUES (1),(2);\n"
              "UPDATE t SET a=5;\nDELETE FROM t WHERE a=5;\nSELECT * FROM t;\n",
     "out": "changes:   0   total_changes: 0\nchanges:   2   total_changes: 2\n"
            "changes:   2   total_changes: 4\nchanges:   2   total_changes: 6\n"
            "┌────────┐\n│   a    │\n│ int32  │\n└────────┘\n  0 rows\n"
            "changes:   2   total_changes: 6\n"},
    {"name": "dot_bail_on_stops_stdin",
     "args": ["-no-agent"],
     "stdin": ".bail on\nSELECT * FROM nosuch;\nSELECT 2;\n",
     "rc": 1, "out": ""},
    {"name": "dot_bail_off_continues_stdin",
     "args": ["-no-agent"],
     "stdin": ".bail off\nSELECT * FROM nosuch;\nSELECT 2 AS a;\n",
     "rc": 1,
     "out": "┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     2 │\n└───────┘\n"},
    {"name": "dot_columns_renderer",
     "args": ["-no-agent"],
     "stdin": ".columns\nSELECT 1 AS a,2 AS b;\n",
     "out": "┌────────┬───────┬───────┐\n│ Column │ Type  │ Row 1 │\n├────────┼───────┼───────┤\n"
            "│ a      │ int32 │     1 │\n│ b      │ int32 │     2 │\n└────────┴───────┴───────┘\n"},
    {"name": "dot_about",
     "args": ["-no-agent"],
     "stdin": ".about\n",
     "out": "DuckDB v2.0.1 (Cyanoptera)\n\nDuckDB is an in-process analytical database management "
            "system designed for fast execution of complex SQL queries. It runs embedded within its "
            "host process with no external dependencies, and is optimized for OLAP workloads using a "
            "columnar, vectorized execution engine.\n\nDeveloped and maintained by the DuckDB "
            "Foundation, available under the MIT License.\nFor more information, visit "
            "https://duckdb.org or https://github.com/duckdb/duckdb.\n\n"},
    {"name": "dot_version",
     "args": ["-no-agent"],
     "stdin": ".version\n",
     "out": "DuckDB v2.0.1 (Cyanoptera) 8d78114e90\nclang-21.1.8\n"},
    {"name": "dot_history_format",
     "args": ["-no-agent"],
     "stdin": ".print a\n.history 1\n",
     "out": "a\n    2  .history 1\n"},
    {"name": "dot_dump_table",
     "args": ["-no-agent"],
     "stdin": "CREATE TABLE t(a int);\nINSERT INTO t VALUES(1);\n.dump t\n",
     "out": "BEGIN TRANSACTION;\nCREATE TABLE t(a INTEGER);;\n"
            "INSERT INTO main.t VALUES(1);\nCOMMIT;\n"},
    {"name": "dot_import_csv",
     "args": ["-no-agent"],
     "files": {"f.csv": "a,b\n1,x\n2,y\n"},
     "stdin": ".import f.csv imp\nSELECT * FROM imp;\n",
     "out": "┌───────┬─────────┐\n│   a   │    b    │\n│ int64 │ varchar │\n├───────┼─────────┤\n"
            "│     1 │ x       │\n│     2 │ y       │\n└───────┴─────────┘\n"},
    {"name": "dot_once_redirects_next_command",
     "args": ["-no-agent"],
     "stdin": ".once o.txt\nSELECT 1 AS a;\nSELECT 2 AS b;\n",
     "out": "┌───────┐\n│   b   │\n│ int32 │\n├───────┤\n│     2 │\n└───────┘\n",
     "files_out": {"o.txt": "┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n"}},
    {"name": "dot_thousand_sep",
     "args": ["-no-agent"],
     "stdin": ".thousand_sep ,\nSELECT 1000 AS n;\n",
     "out": "┌───────┐\n│   n   │\n│ int32 │\n├───────┤\n│ 1,000 │\n└───────┘\n"},
    {"name": "dot_decimal_sep",
     "args": ["-no-agent"],
     "stdin": ".decimal_sep ,\nSELECT 1000.5 AS n;\n",
     "out": "┌──────────────┐\n│      n       │\n│ decimal(5,1) │\n├──────────────┤\n│       1000,5 │\n└──────────────┘\n"},
    {"name": "dot_pager_status",
     "args": ["-no-agent"],
     "stdin": ".pager\n",
     "out": "Pager mode: automatic\nTrigger pager when rows exceed 50 or result set is wider than "
            "terminalPager command: \n"},
    {"name": "dot_large_number_bogus",
     "args": ["-no-agent"],
     "stdin": ".large_number_rendering bogus\n",
     "out": "",
     "err_contains": "Not a boolean value: \"bogus\". Assuming \"no\"."},
    {"name": "dot_echo_prints_command",
     "args": ["-no-agent"],
     "stdin": ".echo on\nSELECT 1 AS a;\n",
     "out": "SELECT 1 AS a;\n┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n"},
    {"name": "dot_help_mode_multiline",
     "args": ["-no-agent", "-c", ".help mode"],
     "out": ".mode MODE ?TABLE?    Set output mode\n  MODE is one of:\n"
            "    ascii             Columns/rows delimited by 0x1F and 0x1E\n"
            "    box               Tables using unicode box-drawing characters\n"
            "    csv               Comma-separated values\n"
            "    column            Output in columns. (See .width)\n"
            "    duckbox           Tables with extensive features\n"
            "    html              HTML <table> code\n"
            "    insert            SQL insert statements for TABLE\n"
            "    json              Results in a JSON array\n"
            "    jsonlines         Results in a NDJSON\n"
            "    latex             LaTeX tabular environment code\n"
            "    line              One value per line\n"
            "    list              Values delimited by \"|\"\n"
            "    markdown          Markdown table format\n"
            "    quote             Escape answers as for SQL\n"
            "    table             ASCII-art table\n"
            "    tabs              Tab-separated values\n"
            "    tcl               TCL list elements\n"
            "    trash             No output\n"},
    {"name": "dot_show_default_block",
     "args": ["-no-agent"],
     "stdin": ".show\n",
     "out": "        echo: off\n     headers: on\n        mode: duckbox\n   nullvalue: \"NULL\"\n"
            "      output: stdout\ncolseparator: \"|\"\nrowseparator: \"\\n\"\n       width: \n"
            "    filename: :memory:\n       agent: off\n"},
    {"name": "help_agent_plain",
     "args": ["-no-agent", "-c", ".help agent"],
     "env_drop": ["AI_AGENT"],
     "out": AGENT_HELP_OUTPUT.format(label="off")},
    {"name": "help_agent_on",
     "args": ["-agent", "-c", ".help agent"],
     "env_set": {"AI_AGENT": "hermes-agent"},
     "out": AGENT_HELP_OUTPUT.format(label="hermes-agent")},
    {"name": "agent_basic_table",
     "args": ["-agent", "-c", "SELECT 1 AS a, 2 AS b"],
     "env_drop": ["AI_AGENT"],
     "out": "| a:INTEGER | b:INTEGER |\n|---|---|\n| 1 | 2 |\n"},
    {"name": "agent_maxcellwidth",
     "args": ["-agent"],
     "env_drop": ["AI_AGENT"],
     "stdin": ".maxcellwidth 3\nSELECT 'abcdefgh' AS s;\n",
     "out": "| s:VARCHAR |\n|---|\n| abc…(+5 chars) |\n"},
    {"name": "agent_hash_footer",
     "args": ["-agent", "-c", "SELECT * FROM range(10) t(i)"],
     "env_drop": ["AI_AGENT"],
     "out": "| i:BIGINT |\n|---|\n| 0 |\n| 1 |\n| 2 |\n| 3 |\n| 4 |\n| 5 |\n| 6 |\n"
            "| 7 |\n| 8 |\n| 9 |\n10 rows, hash 885edae15671293b\n"},
    {"name": "agent_maxrows_truncation",
     "args": ["-agent"],
     "env_drop": ["AI_AGENT"],
     "stdin": ".maxrows 4\nSELECT * FROM range(30) t(i);\n",
     "out": "| i:BIGINT |\n|---|\n| 0 |\n| 1 |\n| … 26 rows omitted … |\n| 28 |\n| 29 |\n"
            "first 2 and last 2 of 30 rows (.maxrows -1 for all), hash 5c46f8a3666c7c6b\n"},
    {"name": "agent_maxbytes_truncation",
     "args": ["-agent"],
     "env_drop": ["AI_AGENT"],
     "stdin": ".maxbytes 60\nSELECT * FROM range(30) t(i);\n",
     "out": "| i:BIGINT |\n|---|\n| 0 |\n| 1 |\n| 2 |\n| 3 |\n| 4 |\n"
            "| … 21 rows omitted … |\n| 26 |\n| 27 |\n| 28 |\n| 29 |\n"
            "first 5 and last 4 of 30 rows (.maxbytes 0 for all), hash 5c46f8a3666c7c6b\n"},
    {"name": "agent_error_json",
     "args": ["-agent", "-c", "SELECT bogus_col FROM range(3)"],
     "env_drop": ["AI_AGENT"],
     "rc": 1, "out": "",
     "err_contains_all": ["\"exception_type\":\"Binder\"", "\"exception_message\":\""],
     "err_not_contains": ["Binder Error:"]},
    {"name": "flag_separator_before_csv",
     "args": ["-no-agent", "-separator", ":", "-csv", "-c", "SELECT 1 AS a, 2 AS b"],
     "out": "a,b\n1,2\n"},
    {"name": "flag_csv_separator_after",
     "args": ["-no-agent", "-csv", "-separator", ":", "-c", "SELECT 1 AS a, 2 AS b"],
     "out": "a:b\n1:2\n"},
    {"name": "flag_quote_default_separator",
     "args": ["-no-agent", "-quote", "-c", "SELECT 1 AS a, 'x' AS b"],
     "out": "'a'|'b'\n1|'x'\n"},
    {"name": "flag_quote_separator",
     "args": ["-no-agent", "-quote", "-separator", ":", "-c", "SELECT 1 AS a, 'x' AS b"],
     "out": "'a':'b'\n1:'x'\n"},
    {"name": "flag_html_escape",
     "args": ["-no-agent", "-html", "-c", "SELECT '<a>' AS \"h&<b\", 'x&y' AS z"],
     "out": "<tr><th>h&amp;&lt;b</th>\n<th>z</th>\n</tr>\n"
            "<tr><td>&lt;a&gt;</td>\n<td>x&amp;y</td>\n</tr>\n"},
    {"name": "dot_mode_csv_crlf",
     "args": ["-no-agent"],
     "stdin": ".mode csv\nSELECT 1 AS a, 2 AS b;\n",
     "out": "a,b\r\n1,2\r\n"},
    {"name": "dot_mode_quote",
     "args": ["-no-agent"],
     "stdin": ".mode quote\nSELECT 1 AS a, 'x' AS b;\n",
     "out": "'a','b'\n1,'x'\n"},
    {"name": "dot_mode_tcl",
     "args": ["-no-agent"],
     "stdin": ".mode tcl\nSELECT 1 AS a, 'x' AS b;\n",
     "out": "\"a\" \"b\"\n\"1\" \"x\"\n"},
    {"name": "dot_once_clears_output",
     "args": ["-no-agent"],
     "stdin": ".mode csv\n.output o.txt\nSELECT 1 AS a;\n.once o2.txt\nSELECT 2 AS b;\n"
              "SELECT 3 AS c;\n",
     "out": "c\r\n3\r\n",
     "files_out": {"o.txt": "a\r\n1\r\n", "o2.txt": "b\r\n2\r\n"}},
    {"name": "dot_safe_mode_blocks",
     "args": ["-no-agent"],
     "stdin": ".safe_mode on\n.output x.txt\n.once y.txt\n.open z.db\n.import a b\n.read r.sql\n"
              ".cd /tmp\n.log l.txt\n.shell ls\n.pager less\n",
     "rc": 1, "out": "",
     "err_contains_all": [
         ".output/.once/.excel cannot be used in -safe mode",
         ".open cannot be used in -safe mode",
         ".import cannot be used in -safe mode",
         ".read cannot be used in -safe mode",
         ".cd cannot be used in -safe mode",
         ".log cannot be used in -safe mode",
         ".sh/.system cannot be used in -safe mode",
         ".pager cannot be used in -safe mode"]},
    {"name": "dot_pager_off_status",
     "args": ["-no-agent"],
     "stdin": ".pager off\n.pager\n",
     "out": "Pager mode: off\n"},
    {"name": "dot_pager_on_status",
     "args": ["-no-agent"],
     "env_drop": ["DUCKDB_PAGER"],
     "env_set": {"PAGER": "cat"},
     "stdin": ".pager on\n.pager\n",
     "out": "Pager mode: on\nPager command: cat\n"},
    {"name": "dot_progress_bar_bogus",
     "args": ["-no-agent", "-c", ".progress_bar --bogus"],
     "rc": 1, "out": "",
     "err_contains_all": ["Invalid Command Error: Invalid usage of command '.progress_bar'",
                          "Usage: '.progress_bar OPTIONS'"]},
    {"name": "dot_log_creates_empty_file",
     "args": ["-no-agent"],
     "stdin": ".log lg.txt\nSELECT 1 AS a;\n",
     "out": "┌───────┐\n│   a   │\n│ int32 │\n├───────┤\n│     1 │\n└───────┘\n",
     "files_out": {"lg.txt": ""}},
    {"name": "dot_large_number_all",
     "args": ["-no-agent"],
     "stdin": ".large_number_rendering all\nSELECT 123456789 AS x;\n",
     "out": "┌────────────────┐\n│       x        │\n│     int32      │\n├────────────────┤\n"
            "│ 123.46 million │\n└────────────────┘\n"},
    {"name": "dot_large_number_footer",
     "args": ["-no-agent"],
     "stdin": ".large_number_rendering footer\nSELECT 123456789 AS x;\n",
     "out": "┌──────────────────┐\n│        x         │\n│      int32       │\n├──────────────────┤\n"
            "│    123456789     │\n│ (123.46 million) │\n└──────────────────┘\n"},
    {"name": "dot_tables_card",
     "args": ["-no-agent"],
     "stdin": "CREATE TABLE t(a int);\n.tables\n",
     "out": "\x1b[38;5;172m ─ memory ── \n\x1b[00m\x1b[38;5;39m ── main ─── \n\x1b[00m"
            "\x1b[90m┌───────────┐\x1b[00m\x1b[90m\n\x1b[00m"
            "\x1b[90m│     \x1b[00m\x1b[1mt\x1b[00m\x1b[90m     │\x1b[00m\x1b[90m\n\x1b[00m"
            "\x1b[90m│           │\x1b[00m\x1b[90m\n\x1b[00m"
            "\x1b[90m│ \x1b[00ma\x1b[90m \x1b[00m\x1b[90minteger\x1b[00m\x1b[90m \x1b[00m"
            "\x1b[90m│\x1b[00m\x1b[90m\n\x1b[00m"
            "\x1b[90m│           │\x1b[00m\x1b[90m\n\x1b[00m"
            "\x1b[90m│  \x1b[00m\x1b[90m0 rows\x1b[00m\x1b[90m   │\x1b[00m\x1b[90m\n\x1b[00m"
            "\x1b[90m└───────────┘\x1b[00m\x1b[90m\n\x1b[00m"},
    {"name": "readonly_write_error_plain",
     "args": ["-no-agent"],
     "stdin": ".open rw.db\nCREATE TABLE t(a int);\n.open --readonly rw.db\n"
              "INSERT INTO t VALUES (1);\n",
     "rc": 1, "out": "",
     "err_contains": "Invalid Input Error: Cannot execute statement of type \"INSERT\" "
                     "on database \"rw\" which is attached in read-only mode!",
     "err_not_contains": ["Error: Invalid Input Error:"]},
]


def _run_goldens(bin_path):
    failures = []
    for g in CLI_GOLDENS:
        td = tempfile.mkdtemp(prefix="bdcli-")
        home = tempfile.mkdtemp(prefix="bdclihome-")
        try:
            for fn, content in g.get("files", {}).items():
                with open(os.path.join(td, fn), "w") as fh:
                    fh.write(content)
            env = dict(os.environ)
            for k in g.get("env_drop", []):
                env.pop(k, None)
            for k, v in g.get("env_set", {}).items():
                env[k] = v
            env["HOME"] = home
            p = subprocess.run([bin_path] + g["args"],
                               input=None if g.get("stdin") is None else g["stdin"].encode(),
                               capture_output=True, cwd=td, env=env, timeout=30)
            p_stdout = p.stdout.decode("utf-8", errors="replace")
            p_stderr = p.stderr.decode("utf-8", errors="replace")
            want_rc = g.get("rc", 0)
            if p.returncode != want_rc:
                failures.append(f"{g['name']}: rc {p.returncode} != {want_rc}; stderr={p_stderr[:160]!r}")
                continue
            if "out" in g and p_stdout != g["out"]:
                failures.append(f"{g['name']}: stdout {p_stdout!r} != {g['out']!r}")
                continue
            if "err_contains" in g and g["err_contains"] not in p_stderr:
                failures.append(f"{g['name']}: stderr missing {g['err_contains']!r}: {p_stderr[:160]!r}")
                continue
            missing = [s for s in g.get("err_contains_all", []) if s not in p_stderr]
            if missing:
                failures.append(f"{g['name']}: stderr missing {missing!r}: {p_stderr[:160]!r}")
                continue
            bad = [s for s in g.get("err_not_contains", []) if s in p_stderr]
            if bad:
                failures.append(f"{g['name']}: stderr unexpectedly has {bad!r}: {p_stderr[:160]!r}")
                continue
            for fn, content in g.get("files_out", {}).items():
                path = os.path.join(td, fn)
                got = open(path, newline="").read() if os.path.exists(path) else None
                if got != content:
                    failures.append(f"{g['name']}: file {fn} {got!r} != {content!r}")
        finally:
            shutil.rmtree(td, ignore_errors=True)
            shutil.rmtree(home, ignore_errors=True)
    return failures


def _run_agent_help_claims(bin_path):
    """Exercise every tip, switch and output claim made by `.help agent`."""
    failures = []
    total = 0

    def check(name, cond, detail=""):
        nonlocal total
        total += 1
        if not cond:
            failures.append(f"help_agent_claim {name}: {detail}")

    td = tempfile.mkdtemp(prefix="bdclaim-")
    home = tempfile.mkdtemp(prefix="bdclaimhome-")
    base_env = {k: v for k, v in os.environ.items() if k != "AI_AGENT"}
    base_env["HOME"] = home

    def run(args, stdin=None, env=None):
        e = dict(base_env)
        for k, v in (env or {}).items():
            e[k] = v
        return subprocess.run([bin_path] + args,
                              input=None if stdin is None else stdin.encode(),
                              capture_output=True, cwd=td, env=e, timeout=30)

    def out(p):
        return p.stdout.decode("utf-8", errors="replace")

    try:
        help_out = out(run(["-no-agent", "-c", ".help agent"]))
        for dead in ("DESCRIBE", "SUMMARIZE", "max_execution_time", "startup_text"):
            check(f"no_unimplemented_{dead}", dead not in help_out, help_out[:200])

        p = run(["-agent"], stdin="CREATE TABLE t(a int);\n.tables\n")
        check(".tables", p.returncode == 0 and "memory.main.t" in out(p)
              and "a INTEGER" in out(p), out(p)[:200])

        p = run(["-agent", "-c",
                 "SELECT function_name, description, examples FROM duckdb_functions() LIMIT 1"])
        o = out(p)
        check("duckdb_functions", p.returncode == 0 and "function_name" in o
              and "description" in o and "examples" in o, o[:200])

        p = run(["-agent", "-c", "SELECT type_name, logical_type FROM duckdb_types() LIMIT 1"])
        check("duckdb_types", p.returncode == 0 and "type_name" in out(p)
              and "logical_type" in out(p), out(p)[:200])

        p = run(["-agent"], stdin=".maxrows 2\nSELECT * FROM range(5) t(i);\n")
        o = out(p)
        check(".maxrows", "first 1 and last 1 of 5 rows (.maxrows -1 for all)" in o
              and "hash " in o, o[:200])
        p = run(["-agent"], stdin=".maxrows -1\nSELECT * FROM range(5) t(i);\n")
        o = out(p)
        check(".maxrows -1", "omitted" not in o and "| 4 |" in o and "hash " not in o, o[:200])
        p = run(["-agent"], stdin=".maxbytes 60\nSELECT * FROM range(30) t(i);\n")
        o = out(p)
        check(".maxbytes", "rows (.maxbytes 0 for all)" in o and "omitted" in o, o[:200])
        p = run(["-agent"], stdin=".maxbytes 0\nSELECT * FROM range(30) t(i);\n")
        o = out(p)
        check(".maxbytes 0", "omitted" not in o and "| 29 |" in o, o[:200])
        p = run(["-agent"], stdin=".maxcellwidth 3\nSELECT 'abcdefgh' AS s;\n")
        check(".maxcellwidth", "abc…(+5 chars)" in out(p), out(p)[:200])

        p = run(["-agent", "-c", "SELECT bogus_col FROM range(3)"])
        o = out(p)
        err = p.stderr.decode("utf-8", errors="replace")
        check("errors_json", p.returncode == 1 and o == ""
              and '"exception_type":"Binder"' in err
              and '"exception_message":"' in err, err[:200])

        p = run(["-agent", "-c", "SELECT 1"])
        check("-agent", p.returncode == 0 and out(p).startswith("| 1:INTEGER |"), out(p)[:200])
        p = run(["-no-agent", "-c", "SELECT 1"])
        check("-no-agent", p.returncode == 0 and out(p).startswith("┌"), out(p)[:200])
        p = run(["-agent", "-c", "SELECT 1"], env={"DUCKDB_AGENT_MODE": "0"})
        check("-agent beats DUCKDB_AGENT_MODE=0",
              p.returncode == 0 and out(p).startswith("| 1:INTEGER |"), out(p)[:200])
        p = run(["-no-agent", "-c", "SELECT 1"], env={"DUCKDB_AGENT_MODE": "1"})
        check("-no-agent beats DUCKDB_AGENT_MODE=1",
              p.returncode == 0 and out(p).startswith("┌"), out(p)[:200])
        p = run(["-c", "SELECT 1"], env={"DUCKDB_AGENT_MODE": "1"})
        check("DUCKDB_AGENT_MODE=1", p.returncode == 0
              and out(p).startswith("| 1:INTEGER |"), out(p)[:200])
        p = run(["-c", "SELECT 1"], env={"DUCKDB_AGENT_MODE": "0"})
        check("DUCKDB_AGENT_MODE=0", p.returncode == 0 and out(p).startswith("┌"), out(p)[:200])
        p = run(["-csv", "-c", "SELECT 1"], env={"AI_AGENT": "hermes-agent"})
        check("output mode flag leaves agent off",
              p.returncode == 0 and not out(p).startswith("|"), out(p)[:200])
        p = run(["-agent", "-c", ".show"], env={"AI_AGENT": "hermes-agent"})
        check("live agent label", "       agent: hermes-agent\n" in out(p), out(p)[-80:])
        p = run(["-no-agent", "-c", ".show"], env={"AI_AGENT": "hermes-agent"})
        check("plain agent label", "       agent: off\n" in out(p), out(p)[-80:])
    finally:
        shutil.rmtree(td, ignore_errors=True)
        shutil.rmtree(home, ignore_errors=True)
    return total - len(failures), total, failures


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    bin_path = os.environ.get("BLOODDUCK_BIN", os.path.join(os.path.dirname(here), "bloodduck-bin"))
    if not os.path.isfile(bin_path):
        print(f"bloodduck binary not found: {bin_path}")
        return 2
    failures = _run_goldens(bin_path)
    claim_passed, claim_total, claim_failures = _run_agent_help_claims(bin_path)
    failures += claim_failures
    for f in failures:
        print("FAIL " + f)
    print(f"\n{len(CLI_GOLDENS) - (len(failures) - len(claim_failures))}/{len(CLI_GOLDENS)} CLI goldens passed")
    print(f"{claim_passed}/{claim_total} agent help claims passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
