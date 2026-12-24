# Function wave lanes (W3-W9)

Each wave lane owns four files and edits nothing else:

| File | Purpose |
|---|---|
| `functions/wN_registry.blood` | Name registration: exists / return type / arity / NULL rule |
| `functions/wN_ext.blood` | Implementation: `wN_ext_eval` |
| `functions/functions_wN_tests.blood` | Unit tests, auto-discovered by `blood test functions` |
| `tests/cases_wN.py` | Golden parity cases, auto-loaded by `tests/parity_v02.py` |

`N` is 3..9. Do **not** edit `functions/scalar.blood`, `functions/eval.blood`,
`functions/functions_tests.blood`, `tests/cases_v02.py`, or another wave's files.
All files share `namespace bd.functions` (no imports); top-level names (functions,
constants) must be unique across the whole package, so prefix private helpers with
`wN_` (e.g. `w3_my_helper`).

## Core hook chain (already wired; do not edit)

- `scalar_exists`: core match falls through to `w3_scalar_exists` ... `w9_scalar_exists`
  (first `true` wins; core names take precedence, so use new lowercase names).
- `scalar_return_type`: calls `w3_return_type` ... `w9_return_type` **before** core
  arity/type matching; first `.Some(ty)` wins, `.None` means "not my name".
  Cover every name claimed by `wN_scalar_exists` here (a fallen-through name gets the
  core `_ => .Varchar` default).
- `arity_ok`: calls `w3_arity_ok` ... `w9_arity_ok` before the core table; `.Some(ok)` wins.
- `null_special`: core match falls through to `w3_null_special` ... `w9_null_special`.
  Default `false` means any NULL argument short-circuits to NULL before `wN_ext_eval`
  sees it. Return `true` only for functions that must inspect NULLs themselves
  (coalesce/if-like rules).
- `eval.blood` `dispatch`: unknown names try `w3_eval` ... `w9_eval`; each checks its
  own `wN_scalar_exists` and otherwise returns `.None`, then calls `wN_ext_eval`.

## Adding a scalar function (example: `my_fn(a, b)`)

1. `wN_registry.blood`:
   - `wN_scalar_exists`: add `"my_fn"` to the `match` returning `true`.
   - `wN_return_type`: add an arm `"my_fn" => ...` returning `.Some(<LogicalType>)`
     (validate argument types here; `fail bd.types.DbError.new(.Binder, ...)` on bad
     signatures like the core arms do).
   - `wN_arity_ok`: add an arm `"my_fn" => .Some(n == 2)`; default stays `.None`.
   - `wN_null_special`: add `"my_fn"` if NULLs must reach the body, else leave it.
2. `wN_ext.blood`: add an arm to `wN_ext_eval`'s `match nm` returning the value.
   Shared helpers already in the namespace: `vget`, `text_arg`, `text_of`, `i_arg`,
   `f_arg`, `safe_as_f64`, `safe_opt_f64`, `is_text_ty`, `is_int_ty`, `is_num_ty`,
   `is_date_ts`, `unify_all`, etc. Use `.clone()` for owned `str`/payloads.
3. `functions_wN_tests.blood`: add `test "wN <case>" { provide { std.sys.SystemFs } { ... } }`.
   Any `*_tests.blood` file in `functions/` is discovered automatically; name tests
   with a `wN ` prefix so `-k wN` scopes a run. Existing helpers in
   `functions_tests.blood` are `priv` in the same namespace and callable, but prefer
   self-contained test helpers or `wN_` names to avoid collisions.
4. `tests/cases_wN.py`: append dicts to `CASES` (shape shown in the stub
   `tests/cases_w3.py`: `name`, `query`, optional `setup`, `order_sensitive`,
   `expect_error`, `skip_duckdb`, `note`). Cases are merged after `cases_v02.CASES_V02`
   in module order `cases_w3` ... `cases_w9`; keep names unique and prefix `wN_`.

## Scoped gates (run from repo root)

```sh
blood check functions                              # typecheck package (all files)
BLOOD_NO_VERDICT_CACHE=1 blood test functions      # all function tests (must stay green)
BLOOD_NO_VERDICT_CACHE=1 blood test functions -k "wN "   # your wave's tests
blood test functions --list | grep "wN "           # discover your test names
python3 tests/parity_v02.py --list | grep wN       # your golden cases are loaded
python3 tests/parity_v02.py --check-duckdb -k wN_  # validate cases on the oracle
python3 tests/parity_v02.py -k wN_                 # parity vs DuckDB 2.0.1
python3 tests/parity_v02.py                        # full 387+ suite (needs built binary)
```

Full workspace gates (only when siblings are green): `blood check`,
`blood build cli -o bloodduck-bin`, then the parity harnesses.

## Limits of the hook chain

- `scalar_return_type_lit` (literal-dependent return types such as `date_trunc`/`date_part`)
  has no wave hook; wave return types are static by argument type. Report a need for
  literal refinement to the core owner instead of editing `scalar.blood`.
- Aggregates and window functions are **not** wave-split: `AggKind`, `agg_return_type`
  and `AggState` in `aggregate.blood` are a frozen enum shared with planner/exec, which
  map aggregate names to `AggKind`. New aggregates/windows need a dedicated contract
  lane (enum + planner + exec + functions), not a `wN_*.blood` file.
- `blood check functions` / `blood test functions` compile every file in the package.
  This convention removes shared-file edit contention, but a half-written sibling file
  in `functions/` can still fail the whole-package gate transiently; write complete
  files and coordinate commit order.
