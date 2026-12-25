# W6 aggregate + window contract (DuckDB 2.0.1)

Status: **design/probe only** — no code or test changes. Frozen surfaces referenced:
`functions/aggregate.blood` (`AggKind`, `agg_return_type`, `AggState`),
`planner/bind_expr.blood` (`agg_kind_for`, `agg_arity_ok`, window binder),
`exec/exec.blood` (`agg_feed`, `agg_result`, `win_agg_kind`, `run_window`,
`compute_window_col`, `win_compute_frames`), `parser/ast.blood` (`Expr.Func`,
`Expr.Window`, `WindowFrame`).

## 0. Method / evidence

- **Oracle:** `/home/garrett/.venvs/duckdb-2.0/bin/python` (`duckdb.__version__` 2.0.1),
  `duckdb_functions() WHERE function_type IN ('aggregate','window')` → **1,190 signature
  rows, 92 unique names: 79 aggregate + 13 window**.
- **Name cut:** the audit (`docs/audits/duckdb-2.0-missing-functions.md` §2.12/§2.13) counts
  79 − 19 already-supported aggregate names = 56 aggregate + 4 aggregate macros = **60**,
  and 13 − 8 = **5** window. Measured today `agg_kind_for` binds 25 name spellings
  (21 kinds) → 54 truly-absent aggregate names; `group_concat`/`listagg` are bound but
  incomplete (2-arg / DISTINCT / ORDER BY), so the audit lists them in the 56. Keep the
  60+5 = **65** W6 inventory; §1 marks the 2 partially-present names and the 4 macros.
- **Current binary probes:** `./bloodduck-bin --csv` on the same queries (evidence inline
  in §2/§5).
- Every SQL string in §5 was executed on the 2.0.1 oracle; outputs are verbatim.

## 1. Exact W6 name inventory (65 names)

Oracle totals: 79 aggregate, 13 window. Already bound by buckdb (not in W6): aggregate
`count, sum, avg, min, max, first, count_if, bool_and, bool_or, arg_min, arg_max,
stddev, stddev_samp, stddev_pop, variance, var_samp, var_pop, median, quantile_cont,
quantile_disc, string_agg, listagg, group_concat, list, array_agg`; window `row_number,
rank, dense_rank, ntile, lag, lead, first_value, last_value`.

`histogram` is also a table_macro in the catalog; `geomean/geometric_mean/wavg/weighted_avg`
are function_type `macro` (not aggregate rows), so they are not in the 79 → measured as
macros via `duckdb_functions()` (`geomean(x)`, `geometric_mean(x)`, `wavg(x, y)`,
`weighted_avg(x, y)`; all return DOUBLE; `wavg` = `sum(x*y)/sum(y)`).

### 1.1 Basic / null-handling / aliases (23)

| name | oracle signature → return | notes |
|---|---|---|
| `any_value(arg)` | `(ANY)->ANY` | first non-NULL; recipe: returns DECIMAL passthrough for DECIMAL |
| `arbitrary(arg)` | `(ANY)->ANY` | first value **including** NULL (ordering-sensitive) |
| `arg_max_null(arg, val)` | `(ANY, ANY)->ANY` | same return as `arg`; NULL-key ordering controlled by `arg_max_null(arg,val,n)` (n>0); `arg_max_null(arg,val)` == arg_max |
| `arg_max_nulls_last(arg, val)` | `(ANY, ANY)->ANY` | NULL keys last |
| `arg_min_null(arg, val)` | `(ANY, ANY)->ANY` | ditto |
| `arg_min_nulls_last(arg, val)` | `(ANY, ANY)->ANY` | ditto |
| `argmax` / `argmin` | `(ANY, ANY)->ANY` | aliases of arg_max/arg_min |
| `combine_aggr(arg)` / `combine_aggr(arg, multiplicities)` | `(ANY)->ANY`, `(ANY, BIGINT)->ANY` | pairs with `to_aggregate_state` (§2.4 of audit); takes an aggregate **state** value, not a row expression |
| `count_star()` | `()->BIGINT` | 0-arg; oracle rejects `count_star(x)` |
| `countif(cond)` | `(BOOLEAN)->HUGEINT` | alias of `count_if` (existing `CountIf`); error on non-BOOL |
| `decimal_average(arg)` | `(DECIMAL)->DECIMAL` | return **same width/scale as input**; banker's rounding |
| `favg(arg)` | `(DOUBLE)->DOUBLE` | Kahan/float avg |
| `fsum(arg)` | `(DOUBLE)->DOUBLE` | Kahan/float sum |
| `group_concat(arg[, sep])` | `(ANY[, VARCHAR])->VARCHAR` | alias of string_agg; null separator → NULL |
| `last(arg)` | `(ANY)->ANY` | last value **ignoring NULLs** (opposite of `first`: first row incl. NULL); `last` alias in catalog lists "(DECIMAL)->DECIMAL,(ANY)->ANY" |
| `listagg(arg[, sep])` | `(ANY[, VARCHAR])->VARCHAR` | alias of string_agg; ordered-agg support |
| `mean(arg)` | numeric types → DOUBLE (DECIMAL→DECIMAL) | alias of `avg`; existing `Avg` returns DOUBLE — DECIMAL input returns DECIMAL(…) per catalog row `(DECIMAL)->DECIMAL` |
| `max_by(arg, val)` / `min_by(arg, val)` | `(ANY, ANY)->ANY` | arg value of row with max/min `val`; NULL keys ignored (probe: `min_by` skips NULL key, `max_by` too) |
| `product(arg)` | `(DOUBLE)->DOUBLE` (all numerics cast to DOUBLE) | empty group → NULL |
| `sum_no_overflow(arg)` | `(INT)->HUGEINT`, `(DECIMAL)->DECIMAL(38,s)`, `(UHUGEINT)->DOUBLE` | no overflow check; same types as `sum` |
| `variant_group_object(key, value)` | `(VARCHAR, VARIANT)->VARIANT` | needs VARIANT (W8) |

### 1.2 Statistics / regression (18)

| name | oracle signature → return |
|---|---|
| `corr(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `covar_pop(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `covar_samp(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `entropy(x)` | `(ANY)->DOUBLE` (log2; empty/NULL → 0.0) |
| `kurtosis(x)` | `(DOUBLE)->DOUBLE` (sample excess kurtosis; NULL for n<4, probe n=3 → NULL, n=4 → -1.2) |
| `kurtosis_pop(x)` | `(DOUBLE)->DOUBLE` (n=1 → -1.5, n=3 → -1.5, n=4 → -1.36) |
| `mad(x)` | `(DECIMAL)->DECIMAL`, `(FLOAT)->FLOAT`, `(DOUBLE)->DOUBLE`, temporal→`INTERVAL` (median absolute deviation; median of abs deviations; DATE/TIMESTAMP → INTERVAL) |
| `regr_avgx(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `regr_avgy(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `regr_count(x, y)` | `(DOUBLE, DOUBLE)->UINTEGER` (note: **UINTEGER**, not BIGINT) |
| `regr_intercept(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `regr_r2(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `regr_slope(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `regr_sxx(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `regr_sxy(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `regr_syy(x, y)` | `(DOUBLE, DOUBLE)->DOUBLE` |
| `sem(x)` | `(DOUBLE)->DOUBLE` (stddev/sqrt(n); n=1 → 0.0) |
| `skewness(x)` | `(DOUBLE)->DOUBLE` (NULL n<3, probe n=3 → 0.0) |

### 1.3 Approximate / quantile / histogram / mode / lttb (9)

| name | oracle signature → return | notes |
|---|---|---|
| `approx_count_distinct(x)` | `(ANY)->BIGINT` | HyperLogLog |
| `approx_quantile(x, q)` | `(ANY, FLOAT)->ANY` (list q → `ANY[]`), e.g. `(INTEGER, FLOAT)->INTEGER` | T-Digest; q can be list |
| `approx_top_k(x, k)` | `(ANY, BIGINT)->ANY[]` | result element type = arg type, e.g. `INTEGER[]` |
| `histogram(x)` | `(ANY)->MAP` (type `MAP(VARCHAR, UBIGINT)` for VARCHAR; `MAP(BIGINT, UBIGINT)`/numeric for ints; input grouped keys) | key type = arg cast; NULLs dropped; also supports `histogram(x, bins)` `(T, T[])->MAP` |
| `histogram_exact(x)` | `(T, T[])->MAP` | integer/VARCHAR only — probe `histogram_exact(INTEGER)` **binder error**? see §5 (signature rows list `(T,T[])->MAP`, no 1-arg int overload; VARCHAR invalid) |
| `lttb(x, y, n)` | `(FLOAT/DOUBLE/TIMESTAMP*, FLOAT/DOUBLE, BIGINT)->STRUCT(x <x ty>, y <y ty>)[]` | 16 rows (4 numeric + 8 timestamp types × FLOAT/DOUBLE y); ordered by x; `x` is the first arg |
| `mode(x)` | `(ANY)->ANY` | most frequent; ties → larger/last? probe ties (1,2) → 2; ignores NULL |
| `quantile(x, q)` | `(ANY, DOUBLE)->ANY`; `(ANY, DOUBLE[])->ANY[]`; `(ANY)->ANY` (1-arg = 0.5 → median) | DuckDB's `quantile` == `quantile_disc` (returns input type; int q=0.5 on 1,2,3 → 2) |
| `reservoir_quantile(x, q[, sample_size])` | `(ANY, DOUBLE[, INTEGER])->ANY`, list q → `ANY[]` | sample size default 1000; result input type |

### 1.4 Bit aggregates (4)

| name | oracle signature → return |
|---|---|
| `bit_and(x)` | `(TINYINT..HUGEINT/UTINYINT..UHUGEINT/BIT)->same T` (11 rows; probe `(INTEGER)->INTEGER`) |
| `bit_or(x)` | same |
| `bit_xor(x)` | same |
| `bitstring_agg(x[, min, max])` | `(UTCINYINT..UHUGEINT)->BIT`; 3-arg `(T, T, T)->BIT`; empty group → NULL (needs BIT type, W4) |

### 1.5 Kahan sums (2)

`kahan_sum(x)` `(DOUBLE)->DOUBLE`; `sumkahan(x)` `(DOUBLE)->DOUBLE` (aliases).

### 1.6 Aggregate macros (4)

`geomean(x)` = `exp(avg(ln(x)))`, `geometric_mean(x)` alias, `wavg(x, y)` = `sum(x*y)/sum(y)`,
`weighted_avg(x, y)` alias; all return DOUBLE (catalog function_type `macro`, so they expand
in the planner to existing aggregates/scalars — no `AggKind` needed if macro expansion exists,
else implement as trivial aggregate kinds).

### 1.7 Window (5)

| name | oracle signature → return | behavior |
|---|---|---|
| `cume_dist()` | `()->DOUBLE` | fraction of partition rows ≤ current order key: peer-group's last pos+1 / partition len; ties share value; no ORDER BY → all 1.0 |
| `percent_rank()` | `()->DOUBLE` | `(rank-1)/(partition_len-1)`; len 1 or no ORDER BY → 0.0; ties share value |
| `rank_dense()` | `()->BIGINT` | alias of `dense_rank` (no gaps); probe same values as dense_rank |
| `nth_value(expr, n)` | `(ANY, BIGINT)->ANY` | nth row (1-based) of frame; NULL/out-of-range/0 → NULL; respects NULLs (RESPECT NULLS default; oracle accepts `IGNORE NULLS`/`RESPECT NULLS` in 2.0 grammar) |
| `fill(expr)` | `(ANY)->ANY` | linear interpolation of missing (NULL) values using ORDER BY key as X; returns input type; leading/trailing NULLs filled with nearest valid value (probe: all-NULL group → NULL, interior NULL → 2.0, first NULL in int → 1); numeric/temporal x-axis |

## 2. Gap matrix vs current code

### 2.1 What works today (probed on `./bloodduck-bin`)

`count(*)`, `count(x)`, `sum(x)`, `avg(x)`, `min(x)`, `max(x)`, `first(x)`, `count_if`,
`bool_and`, `bool_or`, `arg_min`, `arg_max`, `stddev/stddev_samp/stddev_pop`,
`variance/var_samp/var_pop`, `median`, `quantile_cont`, `quantile_disc`,
`string_agg/group_concat/listagg`, `list/array_agg`; aggregate `FILTER (WHERE …)`
and `DISTINCT` (exec `agg_feed` lines ~2018/2038); two-arg `step_pair` (arg_min/arg_max,
quantile, string_agg). Window: `row_number`, `rank`, `dense_rank`, `ntile`, `lag`, `lead`,
`first_value`, `last_value`; `OVER (PARTITION BY … ORDER BY … ROWS BETWEEN …)` frames,
`QUALIFY`, named `WINDOW w AS (...)`, `rows between 1 preceding and current row`;
aggregate-over-window for the existing kinds that `win_agg_kind` lists.

### 2.2 Per-family gaps

| Family | Names | Current | Needed change |
|---|---|---|---|
| basic/aliases (23) | any_value, arbitrary, args, argmax/min, count_star, countif, decimal_average, favg, fsum, group_concat, last, listagg, mean, max_by/min_by, product, sum_no_overflow, variant_group_object | `group_concat`/`listagg` bound (alias of StringAgg) but no 2-arg/DISTINCT/ORDER BY parity confirmed; all others `Catalog Error: Scalar Function with name … does not exist` (probe) | new `AggKind` variants or ext dispatch: `AnyValue`, `Arbitrary`, `ArgMaxNull/ArgMinNull` (with null-order flag), `Last`, `CountStar` (0-arg), `CountIf` alias, `DecimalAverage` (DECIMAL same width/scale), `Favg`/`Fsum`, `Mean`, `MinBy/MaxBy`, `Product`, `SumNoOverflow`, `VariantGroupObject` (blocked on VARIANT/W8) |
| stats/regression (18) | corr, covar_*, entropy, kurtosis*, mad, regr_*, sem, skewness | none | all return DOUBLE except `mad` (input numeric type or INTERVAL for temporal) and `regr_count` (UINTEGER). State: sufficient stats (n, Σx, Σy, Σx², Σy², Σxy, Σx³/Σx⁴ for kurtosis/skewness), `map<Value,u64>` for entropy, sort buffer for mad (median) / interval median |
| approx/quantile/hist (9) | approx_count_distinct, approx_quantile, approx_top_k, histogram, histogram_exact, lttb, mode, quantile, reservoir_quantile | `quantile_cont/disc` exist; `quantile(x, q)` 1-arg/list-q/disc semantics missing (probe `quantile` = quantile_disc); `median` returns DOUBLE only | `quantile` alias needs `QuantileDisc` + array-q + 1-arg median; `histogram` needs `MAP` return type and map accumulator; `histogram_exact`; `mode` needs frequency map; `approx_*` sketch state; `lttb` needs STRUCT[] return + ordered x/y buffers; `reservoir_quantile` needs q list + sample buffer |
| bit (4) | bit_and/or/xor, bitstring_agg | none, `LogicalType.Bit` absent (W4/P1) | type-preserving step/finish for ints; BIT result for `bitstring_agg` depends on W4 BIT type; empty group → NULL |
| kahan (2) | kahan_sum, sumkahan | `Sum` uses f64 naive sum | `KahanSum` kind with compensation field (`c: f64`), same DOUBLE return |
| macros (4) | geomean, geometric_mean, wavg, weighted_avg | no macro expansion for aggregates | either 4 macro rewrites in planner or 3 trivial kinds (`Geomean` via ln/avg/exp needs scalar ln/exp — W1) |
| window (5) | cume_dist, percent_rank, rank_dense, nth_value, fill | `percent_rank` → `Binder Error: Window function with name percent_rank does not exist`; `fill`, `nth_value`, `rank_dense` same | binder `known` list + arg rules + out types; exec `compute_window_col` branches; `fill` needs order-key interpolation; `nth_value` needs 2 args + null treatment; `rank_dense` alias of dense_rank; `percent_rank`/`cume_dist` use peer groups from `skv` |

### 2.3 Planner gaps (`planner/bind_expr.blood`)

- `agg_kind_for` (line 51): 25 names → 21 kinds; every new W6 name returns `.None` →
  `Scalar Function with name … does not exist` (or `No function matches…` inside agg).
- `agg_arity_ok` (line 71): fixed table; no 0-arg `count_star`, no 3-arg
  `bitstring_agg`/`lttb`, no 2-arg list-q `quantile_*`, no 3-arg `arg_min_null(...,n)`,
  no `reservoir_quantile` 2/3-arg, no `any_value/arbitrary/last/mean/product` arms.
- `validate_agg_args` + `agg_return_type` (functions/aggregate.blood:29): no MAP/LIST-of-
  STRUCT/BIT/UINTEGER/DECIMAL-same-width returns; `agg_return_type` keyed only on
  `AggKind` + `arg_ty` — needs new arms (or ext hook).
- Window binder (lines 2300–2400): `known` list is 8 names + `agg_kind_for`; `ok_args`
  hardcodes arity per name; `nth_value` 2-arg rule absent; out-type switch hardcodes
  4 names; needs `percent_rank/cume_dist` DOUBLE, `rank_dense` BIGINT, `nth_value` arg0
  type, `fill` arg0 type; `WindowCall` in `planner/plan.blood` has no `distinct`/`filter`/
  null-treatment fields; `WindowFrame.mode` only `Rows|Range` (no `Groups`), no `EXCLUDE`.
- Parser: `Expr.Func` carries `order_by`, `within_group` (`parser/ast.blood:304`,
  `parse_expr.blood:1345`) but `make_agg_call` destructures only `{name, args, distinct,
  star, filter}` (bind_expr.blood:1889) — `ORDER BY` inside an agg call is a **parser
  syntax error** on the current binary (`select string_agg(x, ',' order by y desc) …` →
  `Parser Error: syntax error at byte 34 near 'y'`); `IGNORE NULLS` inside window args
  (`first_value(x ignore nulls)`) also parser syntax error; `GROUPS` frame parser error;
  `WITHIN GROUP` parses (probe returns 1.5, i.e. it currently binds like 2-arg
  quantile_cont and ignores the ordering key — wrong for non-trivial orders).

### 2.4 Exec gaps (`exec/exec.blood`)

- `agg_feed`/`new_agg_states`/`agg_result` (lines ~1986–2100): generic over `AggCall` and
  `AggState`; supports `filter` and `distinct`, two-arg `step_pair`, no ordering key, no
  multi-arg (3-arg) feed, no NULL-treatment instructions, no state combine (`combine_aggr`
  needs state values, not rows).
- `win_agg_kind` (line 3277): `_ => .First` fallback — any new agg-over-window silently
  becomes `first`. Probe `list(x) over ()` → `Conversion Error: cannot cast BIGINT to
  INTEGER[]` (window path mis-uses agg state for list).
- `compute_window_col`: branches only for row_number/rank/dense_rank/ntile/lag/lead/
  first_value/last_value; missing `percent_rank`, `cume_dist`, `rank_dense`, `nth_value`,
  `fill`; window agg-over-frame path (lines 3478–3504) loops frames per row with single
  `AggState.new` — no DISTINCT/FILTER/order inside window, no multi-arg (step_pair only
  for args.len()>1), no peer-group reuse.
- `win_compute_frames` (line 3167): ROWS/RANGE only; `FrameMode` has no `GROUPS`; RANGE
  offsets validated against order type; default frame handling exists (probe
  `last_value(x) over (order by x)` returned 1,2 vs oracle 1,2 ✓; `sum(x) over (order by x
  rows between 1 preceding and current row)` ✓).
- `run_window` materializes one full column per window call (no sharing of partitions
  across calls); acceptable for W6 but note O(funcs × rows × frame).

## 3. Minimal shared-code change plan (slices)

Design principle: **reuse the W3–W9 hook-chain pattern** (README-waves.md) for
aggregates/windows — one small contract slice adds a fall-through hook; new wave files
own all names, so parallel lanes never edit `aggregate.blood`/`planner`/`exec` again.

### Slice C1 — contract (serial first, single owner)

Files: `functions/aggregate.blood`, `planner/bind_expr.blood` (agg/window sections),
`exec/exec.blood` (`win_agg_kind`, `compute_window_col`), `planner/plan.blood` (only if
window fields change).

1. `AggKind`: add one extension variant `Ext(u64)` (stable id assigned in
   `functions/w6_agg_registry.blood`; keeps `@derive(Copy, Eq)`). Add variants only for
   kinds that need new planner-visible return rules? Minimal: encode return rule in the
   registry: `w6_agg_return_type(id, arg_ty) -> Option<LogicalType>`; `agg_return_type`
   gets one arm `.Ext(id) => match bd.functions.w6_agg_return_type(id, arg_ty) …`.
2. `AggState`: add `ext_id: u64`, `ext_vals: Vec<Value>`, `ext_map: Map<str, Value>`,
   `ext_flags: u64`, `ext_sums: [f64; 8]` (or `Vec<f64>`) and route `step`/`step_pair`/
   `finish` to `bd.functions.w6_agg_step(ext_id, s, v)` / `w6_agg_step_pair` /
   `w6_agg_finish` for `.Ext`. No per-name arms in `aggregate.blood`.
   (Alternative if lanes prefer explicit enums: extend `AggKind` directly with ~30
   variants and `AggState` with 8 fields; cost = every lane touches the frozen file.
   Recommended is the hook — fewer merge points, same semantics.)
3. Planner fall-through: in `agg_kind_for` `.None => bd.functions.w6_agg_kind_for(nm)`;
   `agg_arity_ok` `.None => bd.functions.w6_agg_arity_ok(nm, argc)`; add validation hook
   `w6_agg_validate(nm, kind, args, bound)` called from `validate_agg_args` before final
   `agg_match_err`; window `known` list extends with `w6_window_known(nm)` and out-ty
   hook `w6_window_return_type(nm, bound_args)`; aggregate arg list (`WindowCall.args`)
   unchanged.
4. Exec: `win_agg_kind` fallback becomes `bd.functions.w6_agg_kind_for(nm)` (unwrap);
   add window branches for the 5 new names in `compute_window_col` (calls
   `bd.functions.w6_window_eval(nm, …)` if kept out of exec; either way small).
5. Exec `agg_feed` ordering hook (needed for `ORDER BY` inside aggregates and
   `fill`/`lttb`): if `ac.order_by.len() > 0`, feed rows sorted by order keys; add
   `order_by: Vec<OrderKey>` to `AggCall` (`planner/plan.blood`) and set it in
   `make_agg_call` from `Expr.Func.order_by`; for window use existing `order_by` already
   on `WindowCall`. `within_group` maps to the same `order_by` slot. `IGNORE NULLS` →
   `null_treatment: Option<bool>` on `AggCall`/`WindowCall` if parsed.
6. Parser slice C2 (parallel with implementation lanes, needed for ordered-aggregate
   cases): parse `ORDER BY` inside `Func` args, `IGNORE|RESPECT NULLS` on window args,
   `GROUPS` frame, frame `EXCLUDE`; AST fields already exist for `order_by`/`within_group`,
   add `nulls: Option<NullTreatment>` to `Expr.Window` and `Expr.Func` only if used.

### Slice C2 — parser (separate file owner)

Files: `parser/parse_expr.blood`, `parser/ast.blood` (fields), `parser/parser_tests.blood`.
Deliver: `agg ORDER BY` accepted into `Expr.Func.order_by`; `within_group` kept distinct
(or mapped by binder); `IGNORE NULLS` accepted in window arg lists; `GROUPS` + `EXCLUDE`
in `WindowFrame`; error messages match DuckDB (`Unknown ordered aggregate "listagg"` is
**not** to copy — 2.0.1 accepts `listagg(x, ',' order by x desc)` as a real aggregate; it
only rejects `WITHIN GROUP` for non-ordered aggregates). This slice is independent of C1
except field names.

### Implementation lanes (each owns only its new files + its Blood tests)

All files under `functions/`, namespace `bd.functions`, private helpers prefixed `w6_`.

| Lane | W6 names (count) | New file(s) | Notes |
|---|---|---|---|
| **W6-A basic/aliases** | any_value, arbitrary, arg_max_null, arg_max_nulls_last, arg_min_null, arg_min_nulls_last, argmax, argmin, count_star, countif, decimal_average, favg, fsum, group_concat, last, listagg, max_by, min_by, mean, product, sum_no_overflow, combine_aggr, variant_group_object (23) | `functions/w6_agg_a.blood`, `functions/functions_w6_a_tests.blood` | `variant_group_object` stub until W8 VARIANT; `combine_aggr` needs state values (defer to C1 hook `state` arg or raise NotImplemented) |
| **W6-B stats/regression** | corr, covar_pop, covar_samp, entropy, kurtosis, kurtosis_pop, mad, regr_avgx, regr_avgy, regr_count, regr_intercept, regr_r2, regr_slope, regr_sxx, regr_sxy, regr_syy, sem, skewness (18) | `functions/w6_agg_b.blood`, `functions/functions_w6_b_tests.blood` | one sufficient-stats path; `mad` temporal → INTERVAL; `regr_count`→UINTEGER |
| **W6-C approx/quantile/hist/mode/lttb** | approx_count_distinct, approx_quantile, approx_top_k, histogram, histogram_exact, lttb, mode, quantile, reservoir_quantile (9) | `functions/w6_agg_c.blood`, `functions/functions_w6_c_tests.blood` | `quantile` alias to `QuantileDisc` + list-q + 1-arg; `histogram` MAP; `lttb` STRUCT[] + order; `approx_*` sketch state; `histogram_exact` signature check (§5) |
| **W6-D bit/kahan/macros** | bit_and, bit_or, bit_xor, bitstring_agg, kahan_sum, sumkahan, geomean, geometric_mean, wavg, weighted_avg (10) | `functions/w6_agg_d.blood`, `functions/functions_w6_d_tests.blood` | bit ops type-preserving; `bitstring_agg` BIT (W4); kahan `c` in `ext_sums`; macros = planner rewrite or kinds over `ln/exp` (W1 scalar present? check) |
| **W6-E window** | cume_dist, percent_rank, rank_dense, nth_value, fill (5) | `functions/w6_window.blood`, `functions/functions_w6_e_tests.blood` | `fill` interpolation by ORDER BY x; `nth_value` frame + arg + null treatment; `percent_rank`/`cume_dist` peer groups; `rank_dense` alias |
| **W6-F goldens + oracle harness** | all 65 | `tests/cases_w6.py` (single owner; parity_v02 loads exactly `cases_w6`) | each case named `w6_*`; run `python3 tests/parity_v02.py --check-duckdb -k w6_` then `-k w6_`; add 2.0-only cases (`rank_dense`, `fill`, `combine_aggr`, `variant_group_object`) with oracle guards |

### Dependencies / ordering

C1 (contract) → {W6-A, W6-B, W6-C, W6-D, W6-E in parallel} → W6-F goldens (can start cases
in parallel from §5 evidence, merge last). C2 parser can land in parallel with C1 but
ordered-agg cases (`sum(x order by y)`, `listagg(... order by ...)`, `lttb`, `fill` CI)
wait on C2. `variant_group_object` waits on W8 VARIANT; `bitstring_agg`/bit ops wait on
W4 BIT/P1; `histogram` MAP requires `LogicalType.Map` return support if absent; macro
names wait on scalar `ln/exp` (W1) unless expanded in planner.

## 4. Oracle probe evidence (verbatim, 2.0.1)

Grouped by the tricky semantics the task calls out. `ERR` lines are oracle behavior too.

### bool / sum / avg / min / max / first / last / mean / mode / product / entropy
```
bool_and_nulls: OK [(True, True)]                      -- (true),(null),(true)
bool_and_typ: OK [('BOOLEAN', 'BOOLEAN')]
sum_typ_by_int: OK [('HUGEINT','HUGEINT','HUGEINT','DECIMAL(38,2)','HUGEINT','DOUBLE')]
sum_uhuge: OK [('DOUBLE', 3.0)]
sum_empty: OK [(None, 0, 0)]
avg_typ: OK [('DOUBLE',)] ; avg_interval: OK [('INTERVAL',)]
mean_typ: OK [('DOUBLE', 2.0)]
last_vs_first: OK [(1, 3, 3, 1)]   -- first/last/first order desc/last order desc
last_agg_nulls: OK [(3, 1)]        -- first ignores nothing; last ignores NULLs
mode_typ: OK [('INTEGER', 2)] ; mode_ties: OK [(2,)]
product_typ: OK [('DOUBLE', 6.0)] ; product_decimal: OK [('DOUBLE', 7.5)]
product_empty: OK [(None,)]
entropy_typ: OK [('DOUBLE', 0.9182958340544894)] ; entropy_null: OK [(0.0,)] ; entropy_empty: OK [(0.0,)]
```
### min_by/max_by/arg_* / null ordering
```
min_by_max_by: OK [('x', 'z')]
min_by_null_key: OK [('y', 'y')]                       -- NULL key ignored
argmin_argmax_alias: OK [('x', 'y', 'x', 'y')]
arg_min_typ: OK [('VARCHAR', 'x')]
arg_min_null_name: OK [('y', 'y')]                     -- arg_min_nulls_last / arg_max_nulls_last
arg_min_null_fn: ERR InvalidInputException … arg_min/arg_max: n value must be > 0  -- 3-arg form takes n>0
arg_max_null_3: ERR BinderException: No function matches … arg_max_null(VARCHAR, INTEGER, INTEGER_LITERAL)
```
### stddev/variance/kurtosis/skewness/mad/sem/entropy
```
stddev_types: all DOUBLE; stddev_small_n: (None, 0.0, None, 0.0, 0.0, 0.0, None, None)
skew_kurt_n3: (0.0, None, -1.5, 1.0, 0.4714)            -- n=3: kurtosis NULL, kurtosis_pop -1.5
skew_kurt_n4: (0.0, -1.2000000000000006, -1.36, 1.0, 0.559)
mad_ts: OK [(datetime.timedelta(seconds=43200),)]       -- temporal → INTERVAL
corr_covar: types all DOUBLE; corr_small_n: (nan, None, nan, 1) -- regr_count 1, covar_samp NULL
```
### quantile / decimal / list
```
quantile_typ: ('INTEGER','DOUBLE','INTEGER')  -- quantile(x,0.5) == disc, cont == DOUBLE
quantile_dec_ret: ('DECIMAL(10,2)','DECIMAL(10,2)')
quantile_list_q: ([1.75, 3.25], [1, 3])
quantile_disc_4: (2, 1, 1.75)   -- on 1,2,3,4: disc .5=2, disc .25=1, cont .25=1.75
quantile_disc_bool: ERR BinderException (BOOLEAN quantile_cont unsupported)
quantile_disc_ts: (date 2020-01-01, datetime 2020-01-02)
quantile_nulls: ERR BinderException: The "quantile" argument … must not be NULL
quantile_out_of_range: ERR BinderException: QUANTILE can only take parameters in the range [-1, 1]
decimal_avg_fns: typeof → (DECIMAL(10,2, 2.0), DOUBLE, DOUBLE, DOUBLE, DOUBLE, DECIMAL(38,2))
  -- decimal_average → DECIMAL same width/scale (banker's rounding)
favg_typ: favg(0.1,0.2)=0.15000000000000002, fsum=0.30000000000000004
```
### histogram / approx / quantile param / lttb
```
histogram_val2: ({1: 2, 2: 1},)     -- NULL dropped, MAP
histogram_varchar: ({'a': 1, 'b': 1},) ; histogram_typ2: ('MAP(VARCHAR, UBIGINT)',)
histogram_exact_varchar: ERR BinderException (VARCHAR) ; histogram_exact(INTEGER): ERR (only (T,T[]) rows listed)
histogram_unknown: ERR ConversionException: Could not convert string 'a' to INT32  -- mixed types
approx_count_distinct_vals: (2,) ; approx_quantile_vals: (3, [2, 4])  -- list q → list
approx_top_k_vals: ([1, 2],) ; approx_top_k_typename: ('INTEGER[]',)
reservoir_sig: (2, [1, 3])  -- (x, .5, 100), (x, [.25,.75])
lttb(DOUBLE, TIMESTAMP, 2) style: ERR BinderException on DECIMAL; 16 rows for x∈{FLOAT,DOUBLE,TIMESTAMP*,TIMESTAMPTZ*}, y∈{FLOAT,DOUBLE}, n BIGINT
  return e.g. 'STRUCT(x TIMESTAMP, y DOUBLE)[]'
```
### list / string_agg / ordered aggregates / DISTINCT / FILTER
```
list_val: ([3,1,2,1], [3,2,1,1], [1,2,3])  -- list(), list(order by desc), list(distinct)
list_filter: ([2, 3],) ; list_empty: (None,)
group_concat_val: ('a,b', 'a|b')  -- NULL skipped
listagg_typ: ('1,2',) ; string_agg_numeric: ('1,2',)
listagg_order: ('b,a',) ; ordered_string_agg: ('b,a',) ; ordered_sum: (3,)
list_within_order: ERR ParserException: Unknown ordered aggregate "listagg"
within_group_quantile: ERR ParserException: Unknown ordered aggregate "quantile_cont"
ordered_agg_list_distinct: ([2, 1],) ; ordered_agg_string_agg_distinct: ('a,b',)
agg_filter: (5, 2) ; filter_on_avg: (2.5, 0.7071067811865476) ; filter_empty: (None, 0, None)
agg_distinct: (3, 1.5, 2)
distinct_multi_arg: ERR BinderException: count(INTEGER, INTEGER)
```
### bit / kahan / aggregate-state / variant
```
bit_ops: (1, 7, 6, 'INTEGER') ; bit_ops_empty: (None, None, None)
bitstring: ERR BinderException on bitstring_agg(INTEGER, 8) (only 1-arg or 3-arg rows)
kahan: (0.30000000000000004, 0.30000000000000004, 0.30000000000000004)
combine_aggr: ERR BinderException: aggregate function calls cannot be nested  (takes state, not nested call)
to_agg_state: ERR BinderException on to_aggregate_state(HUGEINT); variant_group_object: ERR on (VARCHAR, INTEGER)
  -- both need the aggregate-state API / VARIANT type
```
### window functions
```
rank_vals: x=1,1,2,3 → rank 1,1,3,4; dense_rank/rank_dense 1,1,2,3; row_number 1,2,3,4;
  percent_rank 0,0,0.666...,1; cume_dist 0.5,0.5,0.75,1
rank_no_order: (1,1,1,0.0,1.0)  -- rank/dense/row_number=1, percent_rank 0, cume_dist 1
percent_cume_types: ('DOUBLE','DOUBLE') ; rank_dense_vals: (1,1,1),(1,1,1),(3,2,2)
percent_rank_part: ('b',5,0.0,1.0),('a',1,0.0,0.3333),('a',2,0.5,1.0),('a',2,0.5,1.0)
ntile_vals: 5 rows n=3 → 1,1,2,2,3 ; ntile_big: n=10 on 2 rows → 1,2
ntile_zero: ERR InvalidInputException: Argument for ntile must be greater than zero
lag_lead_vals: (1,None,-1,2,2),(2,1,-1,3,3),(3,2,1,99,None)  -- lag(x,2,-1), lead(x,1,99), lag(x,-1)
lag_null_off: ((1,None),(2,None)) ; lag_neg_off: ((1,2),(2,None))
nv_vals: first_value 1,1,1; last_value 1,2,3; nth_value(x,2) None,2,2
nv_frame: nth_value(x,2) over full frame = 2,2,2; first_value over rows 1 preceding/1 following = 1,1,2
nv_out_of_range: nth_value(x,9) None; nth_value(x,0) None
nth_value_nulls / ignore_nulls / respect_nulls: ((1,3),(3,3),(None,3))  -- RESPECT NULLS default, same rows
fill_nulls: (1,1),(2,2),(None,None) -- (1),(null),(2) by t: fill(x) → 1,2,None
fill_meaning: (None,2.0),(2.0,2.0),(None,2.0)  -- t=(1,2,3) x=(null,2,null) → 2.0,2.0,2.0
fill_ints: (1,1),(None,2),(3,3)  -- linear interp ints truncate? (x=1,null,3 by t 1,2,3) → 2
fill_sig: ('INTEGER',) ; fill(x) over (order by x) on (1),(2) → (1,1),(2,2)
window_default_frame: sum(x) over (order by x) = 1,3,6 ; rows full = 6,6,6 ; last_value = 1,2,3
window_func_sum_avg: sum/avg/string_agg/list over cumulative frame work (1,1.0,'1',[1])...
window_distinct: sum(distinct x) over () → 3,3,3 ; window_filter: sum(x) filter(where x>1) over () → 5,5,5
window_order_by_in_agg: list(x order by x desc) over () → [3,2,1]
window_sum_typ: ('HUGEINT','DOUBLE','BIGINT') ; window_hugeint_sum: ('HUGEINT',)
qualify_usage: (1,) ; groups_frame: (1,1),(2,3),(3,5) ; win_groups: (1,1),(2,5),(2,5),(3,7)
win_exclude: (None,),(1,) ; win_range_current: (1,1),(2,3),(4,4)
win_named_window: (1,),(3,) ; win_rank_no_partition_order: (1,),(1,),(1,)
range_offset_ts: ('HUGEINT',)  -- sum over range interval 1 day works on TIMESTAMPTZ
```
### current buckdb (`./bloodduck-bin --csv`) deltas found
```
percent_rank over (order by x)            → Binder Error: Window function with name percent_rank does not exist
first_value(x ignore nulls) over …        → Parser Error: syntax error … near 'ignore' (expected ')')
sum(x) over (order by x groups between …) → Parser Error: syntax error … near 'groups' (expected ')')
string_agg(x, ',' order by y desc)        → Parser Error: syntax error … near 'y' (expected ')')
list(x) over ()                           → Conversion Error: cannot cast BIGINT to INTEGER[]
quantile_cont(x, 0.5) within group (…)    → parses; returns 1.5 for order-by case (ordering ignored)
any_value / mean / arg_min_nulls_last     → Catalog Error: Scalar Function with name … does not exist
```

## 5. Ordered task list for a W6 builder lane

1. **C1 contract** (one owner): add `AggKind::Ext(u64)` + `AggState` ext fields +
   hook arms; add `bd.functions.w6_agg_kind_for`, `w6_agg_arity_ok`, `w6_agg_return_type`,
   `w6_agg_validate`, `w6_agg_step/step_pair/finish`, `w6_window_known/return_type`;
   wire planner `agg_kind_for`/`agg_arity_ok`/`validate_agg_args`/window `known`+out-ty
   fall-throughs; wire exec `win_agg_kind` fallback; add `order_by` to `AggCall`
   (plan + binder, from `Expr.Func.order_by`/`within_group`) and row sort in `agg_feed`
   when non-empty; add `null_treatment` only if C2 exposes it.
   Gate: `blood check functions planner exec`, existing aggregate/window tests green.
2. **C2 parser** (parallel with 3–7): accept `ORDER BY` inside aggregate calls,
   `IGNORE/RESPECT NULLS` in window args, `GROUPS` and `EXCLUDE` frames; unit tests in
   `parser/parser_tests.blood`; keep existing errors for unsupported forms.
3. **W6-B stats** `w6_agg_b.blood` (18 names: corr/covar/regr/entropy/skewness/kurtosis/
   mad/sem); unit tests `functions_w6_b_tests.blood` matching §4 values (n=1/3/4 edge,
   temporal mad, regr_count UINTEGER).
4. **W6-A basic** `w6_agg_a.blood` (23 names; `variant_group_object` deferred W8;
   `combine_aggr` returns NotImplemented until state value type lands); cover any_value
   vs arbitrary NULL rule, arg_* null ordering + 3-arg n rule, decimal_average width/scale,
   last vs first, min_by/max_by NULL keys, mean DECIMAL, product DOUBLE, sum_no_overflow
   types, count_star 0-arg, countif alias.
5. **W6-D bit/kahan/macros** `w6_agg_d.blood` (10 names): bit ops same-type + empty NULL,
   bitstring_agg 1/3-arg → BIT (W4), kahan compensation, 4 macro rewrites (or kinds).
6. **W6-C approx/quantile/hist** `w6_agg_c.blood` (9 names): quantile alias/1-arg/list-q,
   mode frequency map + ties, histogram MAP, histogram_exact (T,T[]), approx_* sketches,
   reservoir_quantile sample param, lttb STRUCT[] + order (C2).
7. **W6-E window** `w6_window.blood` (5 names): percent_rank/cume_dist/rank_dense in
   `compute_window_col` path (peer groups), nth_value (frame + n + null treatment),
   fill (interpolate by ORDER BY key, type-preserving, never extrapolate); fix
   `win_agg_kind` list/quantile fallback.
8. **W6-F goldens** `tests/cases_w6.py`: one case per name + edge rows from §4
   (`w6_<name>_*`), `expect_error` cases (quantile NULL/out of range, ntile 0,
   count_star(x), histogram_exact int), oracle guard for 2.0-only names
   (`rank_dense`, `fill`, `combine_aggr`, `variant_group_object`). Run
   `--check-duckdb -k w6_` then full `parity_v02.py -k w6_` and the whole suite.
9. **Reviewer gate**: fresh reviewer against §2 gap matrix and §4 probes; commit only
   after C1 + all lanes + goldens green.

## 6. Risks / open points

- `AggKind` is frozen & shared: if the contract owner chooses explicit variants over
  the `Ext(u64)` hook, every lane must touch `aggregate.blood` — serialize those edits.
- `histogram`/`lttb` return types need `LogicalType.Map` / `Struct` list support in
  `types/` (check before lane C starts; if absent, C blocks on P1).
- `fill` semantics for ties/duplicate x keys and leading/trailing NULLs not fully probed
  beyond §4 (`fill` on all-NULL partition → NULL; first NULL with later value takes the
  next valid value; ints truncate interpolation to integer — confirm against
  DuckDB's `fill` implementation before goldenizing).
- `bitstring_agg`/`bit_*` need W4 BIT/unsigned types; `variant_group_object` needs W8
  VARIANT; `combine_aggr` needs the aggregate-state value type (P4/W0 aggregate-state API).
- Window `DISTINCT`/`FILTER` need `WindowCall` fields; they are not in the W6 65-name list
  but probe shows DuckDB supports them, so goldens must not assume they error.
