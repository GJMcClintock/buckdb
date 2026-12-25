# W3/W4 function waves — oracle-verified probe matrix

Date: 2026-12-24. Scope: P4 waves **W3 (date/time)** and **W4 (list/array + struct/map + conditional/generic + bit)** per `docs/duckdb-2.0-parity-plan.md` §4 and `docs/audits/duckdb-2.0-missing-functions.md` §2.4–2.9.

Oracles: **DuckDB 2.0.1** (`~/.venvs/duckdb-2.0/bin/python`, primary) and **1.4.0** (`~/workspace/goose/.venv-gt/bin/python`, delta only). Every golden below was computed against 2.0.1 by probing `duckdb_functions()` overloads plus ~450 targeted SQL probes (5 rounds, stored under `~/.hermes/cache/scratch/w34_*.json`). Values shown are what the oracle returned; Python-side float formatting is stripped (`Decimal('1.0')` printed as `1.0`).

Builder conventions: `functions/README-waves.md` (per-wave `wN_registry.blood` + `wN_ext.blood` + `functions_wN_tests.blood` + `tests/cases_wN.py`; hooks already wired in `scalar.blood`/`eval.blood`). This doc does not repeat that contract; it supplies the per-name signatures, goldens, NULL rules, errors, and deltas the builders encode.

## 0. Count reconciliation

| Wave | Audit category | Names | New in 2.0 | This doc |
|---|---|---:|---:|---|
| W3 | date_time | 55 | 2 (`ago*`, `days_in_month*`) | 55 probed, 218/218 total catalog hits |
| W4 | list_array | 119 | 0 | 119 |
| W4 | struct_map | 19 | 2 (`struct_keys`, `struct_values`) | 19 |
| W4 | conditional_generic | 18 | 6 (`get_type`, `make_type`, `cast_to_type`, `switch`, `invoke`, `assert_true*`) | 18 |
| W4 | bit | 7 | 1 (`bitstring_byte_comparable`) | 7 |
| | **Total** | **218** | **11** | 218 unique names, 442 catalog overload rows |

Note: the audit's §2.5 header says "date_time — 56 names" but its complete name list contains 55; the partition is what we probed. `epoch` (date_part field + scalar) already exists in buckdb core and is not in the missing list.

## 1. Global findings (apply to every W3/W4 name)

### 1.1 Case-insensitivity

Function names are case-insensitive: `UPPER('abc')`, `list_SUM([1,2,3])`, `DatePart('year', ...)`, `AGE(DATE, DATE)` all bind (probed 2.0.1). Register lowercase and match case-insensitively like the core does.

### 1.2 NULL propagation (measured)

Default rule: any NULL argument → NULL, with these measured exceptions:

| Shape | Behavior |
|---|---|
| age | `age(NULL::DATE, DATE '2024-01-01')` → `NULL` |
| datepart | `datepart('year', NULL::TIMESTAMP)` → `NULL` |
| datetrunc | `datetrunc('month', NULL::TIMESTAMP)` → `NULL` |
| date_sub | `date_sub('day', NULL::DATE, DATE '2024-01-15')` → `NULL` |
| dayname/monthname | `dayname(NULL::DATE)` → `NULL` |
| make_time | `make_time(NULL::INTEGER, 45, 30.0)` → `NULL` |
| make_timestamp_ms | `make_timestamp_ms(NULL::BIGINT)` → `NULL` |
| make_timestamptz | `make_timestamptz(NULL::INTEGER, 1, 15, 13, 45, 30.0)` → `NULL` |
| epoch_ns | `epoch_ns(NULL::TIMESTAMP)` → `NULL` |
| time_bucket | `time_bucket(INTERVAL '1 day', NULL::DATE)` → `NULL` |
| timezone | `timezone('UTC', NULL::TIMESTAMPTZ)` → `NULL` |
| to_timestamp | `to_timestamp(NULL::BIGINT)` → `NULL` |
| try_strptime | `try_strptime(NULL, '%Y-%m-%d')` → `NULL` |
| normalized_interval | `normalized_interval(NULL::INTERVAL)` → `NULL` |
| julian | `julian(NULL::DATE)` → `NULL` |
| to_days | `to_days(NULL::BIGINT)` → `NULL` |
| list_append | `list_append(NULL, 1)` → `[1]  (NULL list treated as empty)` |
| list_append elem | `list_append([1], NULL)` → `[1, NULL]` |
| array_contains | `array_contains(NULL, 2)` → `NULL` |
| list_slice | `list_slice(NULL, 1, 2)` → `NULL` |
| list_transform | `list_transform(NULL, lambda x: x + 1)` → `NULL` |
| list_aggregate | `list_aggregate(NULL, 'sum')` → `NULL` |
| flatten | `flatten(NULL)` → `NULL` |
| array_value | `array_value(1, NULL)` → `(1, NULL) fixed ARRAY with NULL elem` |
| list_zip | `list_zip([1,NULL],[2,3])` → `[(1, 2), (None, 3)]` |
| map_contains | `map_contains(NULL, 1)` → `NULL` |
| map_extract_value | `map_extract_value(NULL, 1)` → `NULL` |
| map_entries | `map_entries(NULL)` → `NULL` |
| struct_keys | `struct_keys(NULL)` → `NULL` |
| struct_extract_at | `struct_extract_at(NULL, 1)` → `NULL` |
| bit_count | `bit_count(NULL::BIT)` → `NULL` |
| get_bit/set_bit | `get_bit(NULL::BIT, 0)` → `NULL` |
| xor | `xor(NULL::BIGINT, 5)` → `NULL` |
| bitstring | `bitstring(NULL, 8)` → `NULL` |
| switch | `switch(NULL, MAP{'a':1}, 9)` → `9  (NULL key falls to default)` |
| invoke | `invoke(lambda x: x + 1, NULL)` → `NULL` |
| cast_to_type | `cast_to_type(NULL, make_type('VARCHAR'))` → `NULL` |

Builders: leave `wN_null_special(nm) == false` except for `list_append`/`list_concat`/`list_cat`/`array_value` (NULL list or NULL element handling above), `switch` (NULL key → default), and `list_position` (`list_position([1,NULL], NULL)` → `2`, i.e. NULL needle matches NULL element).

### 1.3 2.0 vs 1.4 deltas (measured, relevant to these waves)

- **Lambda syntax:** `x -> expr` (single arrow) works in 1.4, is a hard deprecation error in 2.0: `Binder Error: Deprecated lambda arrow (->) detected...`. New syntax `lambda x, i: expr` (2.0-only) also supports index/2-arg lambdas. buckdb must parse `lambda`-style only.
- **datetrunc return type:** 2.0 `datetrunc('month', TIMESTAMP)` → TIMESTAMP `2024-03-01 00:00:00`; 1.4 returned DATE `2024-03-01`. datetrunc keeps TIMESTAMPTZ when input is TIMESTAMPTZ. (Core `date_trunc` may already match 1.4 — must be updated.)
- **list/array_intersect order:** 2.0 preserves left-list order `[1,2]`; 1.4 returned `[3,2]` (hash order). Order-sensitive goldens needed.
- **list_zip element type:** 2.0 `get_type(list_zip([1],[2])[1])` = `TUPLE(INTEGER, INTEGER)` (new anonymous tuple type); 1.4 returned STRUCT.
- **row() type:** `row(1,'a')` is `TUPLE(INTEGER, VARCHAR)` in 2.0, `STRUCT(...)` in 1.4.
- **list_kurtosis precision:** 2.0 exact `-1.3`; 1.4 `-1.3000000000000114` (numerics tightened).
- **generate_subscripts:** Table-returning macro `unnest(generate_series(1, array_length(arr, dim)))` — new in 2.0 (1.4: no such table function).
- **cardinality on fixed ARRAY:** Works in 2.0 on `INTEGER[2]`; not bound in 1.4.
- **invoke 2-arg lambda:** `invoke(lambda x, y: x + y, 1, 2)` works in 2.0; not in 1.4.
- **New-in-2.0 names (absent in 1.4):** `ago*`, `days_in_month*`, `assert_true*`, `bitstring_byte_comparable`, `struct_keys`, `struct_values`, `get_type`, `make_type`, `cast_to_type`, `switch`, `invoke` (audit counts: W3 new=2, W4 new=8).
- **Unchanged:** timezone/timezone_hour/timezone_minute, now()/transaction_timestamp() TIMESTAMPTZ, current_localtime/localtimestamp TIME/TIMESTAMP, to_timestamp TIMESTAMPTZ behave identically on both oracles.

### 1.4 Lambda syntax (W4 blocker)

2.0.1 accepts only `lambda x: expr` / `lambda a, b: expr`; the index-arg form `lambda x, i: expr` works in `list_transform`/`list_filter`/`apply`/`list_aggregate`-style HOFs. `x -> expr` fails with the deprecation error text in §2 error catalog. buckdb has **no lambda support anywhere in parser/planner** (`grep lambda parser/ planner/` → only a csv_tests hit) — this is a cross-lane dependency for every HOF name in W4.

### 1.5 Type landscape already present in buckdb (verified in source)

`types/types.blood` LogicalType already has: `Bit`, `Json`, `Variant`, `ParquetVariant`, `Type`, `Tuple(Vec<LogicalType>)`, `List`, `Array(_,_)` (fixed), `Map`, `Struct`, `Union`, `Interval`, `UHugeInt`, `Bignum`, `Decimal`; `types/timezone.blood` + `types/tzdata.blood` provide IANA tz lookup (P1b). The P1 prerequisites for W3/W4 are therefore mostly in place; remaining gaps are behavioral (session-TZ honoring, TIMETZ, NS display) not type existence.

## 2. Error-text catalog (exact 2.0.1 strings — reproduce verbatim)

| Case | SQL | Exact error |
|---|---|---|
| datepart/datetrunc bad part | `SELECT datepart('bogus', DATE '2024-01-15')` | `Conversion Error: extract specifier "bogus" not recognized` |
| strptime unparseable | `SELECT strptime('not a date', '%Y-%m-%d')` | `Invalid Input Error: Could not parse string "not a date" according to format specifier "%Y-%m-%d" not a date ^ Error: Expected a number` |
| strptime bad specifier | `SELECT strptime('2024-01-15', '%Q')` | `Invalid Input Error: Failed to parse format specifier %Q: Unrecognized format for strftime/strptime: %Q` |
| time_bucket no candidate | `SELECT time_bucket(INTERVAL '5 days', 'x')` | `Binder Error: Could not choose a best candidate function for the function call "time_bucket(INTERVAL, STRING_LITERAL)"...` |
| make_time hour | `SELECT make_time(25, 0, 0)` | `Conversion Error: Time out of range: 25:0:0.000000` |
| make_time sec | `SELECT make_time(13, 45, 99.0)` | `Conversion Error: Time out of range: 13:45:99.000000` |
| array_value empty | `SELECT array_value()` | `Invalid Input Error: array_value requires at least one argument` |
| array_cross_product dim | `SELECT array_cross_product([1.0,2.0],[3.0,4.0])` | `Conversion Error: Cannot cast list with length 2 to array with length 3` |
| array_dot_product size | `SELECT array_dot_product(CAST([1,2] AS DOUBLE[2]), CAST([3,4,5] AS DOUBLE[3]))` | `Binder Error: array_dot_product: Array arguments must be of the same size` |
| array_dot_product NULL elem | `SELECT array_dot_product(CAST([1,NULL] AS DOUBLE[2]), CAST([2,3] AS DOUBLE[2]))` | `Invalid Input Error: array_dot_product: left argument can not contain NULL values` |
| list_transform non-lambda | `SELECT list_transform([1,2,3], 5)` | `Binder Error: No function matches the given name and argument types 'list_transform(INTEGER[], INTEGER_LITERAL)'...` |
| deprecated arrow lambda | `SELECT list_transform([1,2,3], x -> x + 1)` | `Binder Error: Deprecated lambda arrow (->) detected. Please transition to the new lambda syntax, i.e.., lambda x, i: x + i, before DuckDB's next release. Use SET lambda_syntax='ENABLE_SINGLE_ARROW' to ...` |
| flatten mixed depth | `SELECT flatten([[1,2],[3,[4]]])` | `Binder Error: Cannot deduce template type 'T' in function: 'list_value(T, T) -> T[]' Type 'T' was inferred to be: - 'INTEGER_LITERAL'... - 'INTEGER[]', which is incompatible with previously inferred type` |
| list_zip non-list | `SELECT list_zip(1)` | `Binder Error: Parameter type needs to be List` |
| grade_up non-list | `SELECT grade_up(5)` | `Binder Error: No function matches the given name and argument types 'grade_up(INTEGER_LITERAL)'... Candidate: grade_up(list ANY[]) -> BIGINT[]` |
| struct_extract_at OOB | `SELECT struct_extract_at(struct_pack(a := 1), 9)` | `Binder Error: Key index 9 for struct_extract out of range - expected an index between 1 and 1` |
| struct_* named struct | `SELECT struct_has(struct_pack(a := 1), 'a')` | `Binder Error: "struct_has" can only be used on unnamed structs` |
| remap_struct map mapping | `SELECT remap_struct(struct_pack(a := 1, b := 'x'), {'c': 'INTEGER'}, {'c': 'a'}, {'c': 0::INTEGER})` | `Binder Error: The mapping provided to 'remap_struct' should be of type STRUCT if it's not NULL, not 'MAP(VARCHAR, VARCHAR)'` |
| remap_struct default type | `SELECT remap_struct(struct_pack(a := 1, b := 'x'), {'c': 'INTEGER', 'd': 'VARCHAR'}, {'c': 'a', 'd': 'b'}, {'c': 0, 'd': ''})` | `Binder Error: Default key c does not match target type VARCHAR - add a cast` |
| get_bit OOB | `SELECT get_bit(BIT '0010', 9)` | `Out of Range Error: bit index 9 out of valid range (0..3)` |
| set_bit OOB | `SELECT set_bit(BIT '0010', 9, 1)` | `Out of Range Error: bit index 9 out of valid range (0..3)` |
| bitstring bad char | `SELECT bitstring('101012', 8)` | `Conversion Error: Invalid character encountered in string -> bit conversion: '2'` |
| bitstring short length | `SELECT bitstring('1010', 2)` | `Invalid Input Error: Length must be equal or larger than input string` |
| bit_count non-numeric | `SELECT bit_count('x')` | `Binder Error: Could not choose a best candidate function for the function call "bit_count(STRING_LITERAL)"...` |
| error() | `SELECT error('boom')` | `Invalid Input Error: boom` |
| assert_true | `SELECT assert_true(false)` | `Invalid Input Error: Assertion failed` |
| make_type unknown | `SELECT make_type('BOGUS_TYPE')` | `Catalog Error: Type with name BOGUS_TYPE does not exist! Did you mean "PARQUET_VARIANT"?` |
| invoke non-lambda | `SELECT invoke(5, 1)` | `Binder Error: No function matches the given name and argument types 'invoke(INTEGER_LITERAL, INTEGER_LITERAL)'... Candidate: invoke("lambda" LAMBDA ...)` |
| array_where/list_where lambda | `SELECT list_where([1,2,3], lambda x: x > 1)` | `Binder Error: This scalar function does not support lambdas!` |
| list_reduce arity | `SELECT list_reduce([1,2,3], lambda x: x)` | `Binder Error: list_reduce expects a function with 2 or 3 arguments` |
| list_sort bad order | `SELECT list_sort([3,NULL,1], 'DESC NULLS FIRST')` | `Not implemented Error: Enum value: unrecognized value "DESC NULLS FIRST" for enum "OrderType" Candidates: "DESC", "DESCENDING", "DEFAULT", "ASC", "ASCENDING"` |
| constant_or_null non-const | `SELECT constant_or_null(a, 2) FROM (SELECT 1 AS a) t` | `Binder Error: The "arg1" argument in function "constant_or_null" must be a constant expression` |
| date literal range (via days_in_month) | `SELECT days_in_month(DATE '2024-13-01')` | `Conversion Error: date field value out of range: "2024-13-01"` |
| age(TIME,TIME) | `SELECT age(TIME '12:00:00', TIME '09:30:00')` | `Binder Error: No function matches... Candidate: age("timestamp" TIMESTAMP) -> INTERVAL; age(timestamp1 TIMESTAMP, timestamp2 TIMESTAMP) -> INTERVAL; age(d1 DATE, d2 DATE)` |
| array_length dim>1 | `SELECT array_length([1,2,3], 2)` | `Not implemented Error: array_length for lists with dimensions other than 1 not implemented` |

Hostile-input rule: every failure above is a clean `DbError` (`Conversion`, `InvalidInput`, `Binder`, `OutOfRange`, `NotImplemented`, `Catalog`), never a trap/rc=101. Builders must fuzz NULL, empty lists (`[]`, `flatten([[]])` → `[]` typed `"NULL"[]`), negative indices (`list_extract([1,2,3], -1)` → `3`), out-of-range indices, wrong-length arrays, non-lambda third args, and unparseable format strings before review.

## 3. Session/settings probes (2.0.1)

| Probe | Result |
|---|---|
| SELECT enum_code(CAST('medium' AS sz)), typeof(enum_code(CAST('medium' AS sz))); | `1 \| UTINYINT` |
| SELECT enum_code(NULL::sz); | `None` |
| SELECT enum_range_boundary(CAST('medium' AS sz), CAST('small' AS sz)); | `[]` |
| SELECT enum_range_boundary(CAST('small' AS sz), CAST('large' AS sz)); | `['small', 'medium', 'large']` |
| SELECT current_setting('TimeZone'); | `Etc/UTC` |
| SELECT timezone(TIMESTAMPTZ '2024-06-15 13:45:30+00'), timezone_hour(TIMESTAMPTZ '2024-06-15 13:45:30+00'), timezone_minute(TIMESTAMPTZ '2024-06-15 13:45:30+00'); | `0 \| 0 \| 0` |
| SELECT timezone(TIMESTAMPTZ '2024-06-15 13:45:30+00'), timezone_hour(TIMESTAMPTZ '2024-06-15 13:45:30+00'), timezone_minute(TIMESTAMPTZ '2024-06-15 13:45:30+00'); | `-14400 \| -4 \| 0` |
| SELECT timezone('America/New_York', TIMESTAMP '2024-06-15 13:45:30'), typeof(timezone('America/New_York', TIMESTAMP '2024-06-15 13:45:30')); | `2024-06-15 13:45:30-04:00 \| TIMESTAMP WITH TIME ZONE` |
| SELECT timezone('America/Los_Angeles', TIMESTAMPTZ '2024-06-15 20:45:30+00'); | `2024-06-15 13:45:30` |
| SELECT typeof(now()), typeof(transaction_timestamp()), typeof(current_date), typeof(current_localtime()), typeof(current_localtimestamp()), typeof(get_current_time()), typeof(get_current_timestamp()), typeof(today()); | `TIMESTAMP WITH TIME ZONE \| TIMESTAMP WITH TIME ZONE \| DATE \| TIME \| TIMESTAMP \| TIME WITH TIME ZONE \| TIMESTAMP WITH TIME ZONE \| DATE` |
| SELECT now() = transaction_timestamp(), current_date = today(); | `True \| True` |

Key points: default `TimeZone` = `Etc/UTC`; `timezone(TIMESTAMPTZ)` returns the **session-offset in seconds as BIGINT** (`0` in UTC, `-14400` in America/New_York); `timezone(zone, TIMESTAMP)` returns **TIMESTAMPTZ**; `timezone(zone, TIMESTAMPTZ)` returns local TIMESTAMP; `timezone_hour`/`timezone_minute` read the session offset. buckdb currently returns 0 for all of these (datetime.blood `tz_offset_of_val`: "Session timezone is UTC unless overridden (SET TimeZone display only)") — honoring `SET TimeZone` in evaluation is a **cross-lane dependency (P8 settings)**.

## 4. W3 — date/time (55 names)

Scaffolding in buckdb: `functions/datetime.blood` (1208 lines) has `date_part`/`extract` (fields: year, month, day, hour, minute, second, ms, µs, week, quarter, dow/dayofweek/weekday, doy, isodow, isoyear, epoch, timezone/tz_hour/tz_minute), `date_trunc` (10 units), `last_day`, `make_date`, `make_timestamp` (6-arg), `strftime`/`strptime` (+ error texts already matching the oracle), `date_add`, `date_diff`/`datediff`, `epoch`, `epoch_ms`. buckdb's `"extract specifier ... not recognized"` error already matches the oracle exactly.

Cross-lane / engine notes for W3:

- `now()`, `transaction_timestamp()`, `get_current_timestamp()`, `make_timestamptz()`, `to_timestamp()`, `get_current_time()` must return TIMESTAMPTZ / TIMETZ values whose display depends on `SET TimeZone` (session setting, P8; evaluated offset currently hard-zero).
- `timezone` conversion overloads need session-TZ + bundled tzdata (present) wired into eval; currently only a 2-arg stub registered.
- `datetrunc` in 2.0 returns TIMESTAMP (not DATE) for month/week/etc. and keeps TIMESTAMPTZ for TIMESTAMPTZ input; core `scalar_return_type_lit` has no wave hook (README-waves.md §Limits) — needs core-owner literal refinement if the core `date_trunc` return is DATE-shaped.
- `age` has no TIME/TIME overload (`Binder Error` in §2); `julian` has DATE/TIMESTAMP/TIMESTAMPTZ only.
- `era` returns BIGINT `1` (AD) / `0` (BC) in 2.0.1 — not `'AD'/'BC'` text.
- Intervals print day-normalized by the Python client (`to_years(3)` → `1080 days`); goldens below are display strings, builders should compare with DuckDB via the same harness the existing parity suite uses (interval formatting already handled in types.blood `format(.Interval)`).

### 4.1 W3 per-name matrix

| Name | Overloads (2.0.1) | Goldens (measured) | NULL | buckdb now |
|---|---|---|---|---|
| `age` | (timestamp) → INTERVAL; (timestamp1, timestamp2) → INTERVAL | `age(DATE '2024-05-06', DATE '2022-01-31')`→`816 days, 0:00:00`; `age(TIMESTAMP '2024-03-01 00:00:00', TIMESTAMP '2024-01-31 23:59:59')`→`30 days, 0:00:01`; `typeof(age(DATE '2024-05-06', DATE '2022-01-31'))`→`INTERVAL` (+1) | — | absent |
| `ago` | ('i',) (macro: `(current_timestamp - CAST(i AS INTERVAL))`) | `ago(INTERVAL 3 DAY)`→`2026-12-21 23:05:42.566200+00:00`; `typeof(ago(INTERVAL 3 DAY))`→`TIMESTAMP WITH TIME ZONE`; `INTERVAL '3 days ago'`→`-3 days, 0:00:00` | — | interval parser accepts `ago` suffix (types/types.blood:1218); no scalar |
| `century` | (ts) → BIGINT | `century(DATE '2024-01-15')`→`21`; `century(DATE '1999-12-31')`→`20`; `century(DATE '2000-01-01')`→`20` | — | interval unit parse only (types.blood:1251); no scalar/date_part field |
| `current_date` | () → DATE | `typeof(current_date)`→`DATE` | — | absent (no zero-arg session scalars in scalar.blood) |
| `current_localtime` | () → TIME | `typeof(current_localtime())`→`TIME`; `typeof(current_localtime()), typeof(current_localtimestamp())`→`TIME \| TIMESTAMP` | — | absent |
| `current_localtimestamp` | () → TIMESTAMP | `typeof(current_localtimestamp())`→`TIMESTAMP` | — | absent |
| `date_sub` | (part, startdate, enddate) → BIGINT | `date_sub('day', DATE '2024-01-10', DATE '2024-01-15')`→`5`; `date_sub('month', DATE '2024-01-31', DATE '2024-03-01')`→`1` | — | absent (date_diff/datediff registered) |
| `datepart` | (part, ts) → DOUBLE; (part_list, ts) → STRUCT | `datepart('year', TIMESTAMP '2024-01-15 13:45:30')`→`2024`; `datepart('dayofweek', DATE '2024-01-15')`→`1`; `datepart('quarter', DATE '2024-05-06')`→`2` (+2) | — | core as date_part/extract (parser sugar), fields limited |
| `datesub` | (part, startdate, enddate) → BIGINT | `datesub('day', DATE '2024-01-10', DATE '2024-01-15')`→`5` | — | absent |
| `datetrunc` | (part, timestamp) → TIMESTAMP WITH TIME ZONE; (part, timestamp) → TIMESTAMP; (part, timestamp) → INTERVAL | `datetrunc('month', TIMESTAMP '2024-03-15 10:22:33')`→`2024-03-01 00:00:00`; `datetrunc('week', DATE '2024-01-15')`→`2024-01-15 00:00:00`; `datetrunc('hour', TIMESTAMP '2024-03-15 10:22:33')`→`2024-03-15 10:00:00` (+2) | — | core date_trunc (10 units; missing decade/century/millennium/isoyear) |
| `dayname` | (ts) → VARCHAR | `dayname(DATE '2024-01-15')`→`Monday` | — | absent (not even a date_part field) |
| `dayofmonth` | (ts) → BIGINT | `dayofmonth(DATE '2024-01-15')`→`15` | — | absent (day exists via date_part) |
| `days_in_month` | ('date',) (macro: `"day"(last_day(date))`) | `days_in_month(DATE '2024-02-15')`→`29`; `days_in_month(DATE '2023-02-15')`→`28` | — | priv helper days_in_month(y,m) in datetime.blood:114, unregistered |
| `decade` | (ts) → BIGINT | `decade(DATE '2024-01-15')`→`202`; `decade(DATE '2019-06-01')`→`201` | — | interval unit parse only; no scalar/field |
| `epoch_ns` | (temporal) → BIGINT | `epoch_ns(TIMESTAMP '2024-01-15 13:45:30')`→`1705326330000000000`; `epoch_ns(TIMESTAMP_NS '2024-01-15 13:45:30.123456789')`→`1705326330123456789`; `epoch_ns(DATE '2024-01-15'), epoch_us(DATE '2024-01-15')`→`1705276800000000000 \| 1705276800000000` | — | absent |
| `epoch_us` | (temporal) → BIGINT | `epoch_us(TIMESTAMP '2024-01-15 13:45:30')`→`1705326330000000`; `epoch_us(TIMESTAMPTZ '2024-01-15 13:45:30+00')`→`1705326330000000` | — | absent |
| `era` | (ts) → BIGINT | `era(DATE '2024-01-15')`→`1`; `era(DATE '-0044-03-15')`→`0`; `typeof(era(DATE '2024-01-15'))`→`BIGINT` (+2) | — | absent |
| `get_current_time` | () → TIME WITH TIME ZONE | `typeof(get_current_time())`→`TIME WITH TIME ZONE` | — | absent |
| `get_current_timestamp` | () → TIMESTAMP WITH TIME ZONE | `typeof(get_current_timestamp())`→`TIMESTAMP WITH TIME ZONE` | — | absent |
| `isodow` | (ts) → BIGINT | `isodow(DATE '2024-01-15')`→`1`; `isodow(DATE '2024-01-14')`→`7` | — | date_part field only (datetime.blood:288) |
| `isoyear` | (ts) → BIGINT | `isoyear(DATE '2024-01-01')`→`2024`; `isoyear(DATE '2023-12-31')`→`2023`; `isoyear(DATE '2026-01-01')`→`2026` | — | date_part field only (datetime.blood:289) |
| `julian` | (ts) → DOUBLE | `julian(DATE '2000-01-01')`→`2451545.0`; `julian(TIMESTAMP '2000-01-01 12:00:00')`→`2451545.5` | — | absent |
| `make_time` | (hour, minute, seconds) → TIME | `make_time(13, 45, 30.5)`→`13:45:30.500000`; `typeof(make_time(13, 45, 30.5))`→`TIME` | — | absent (make_date/make_timestamp exist) |
| `make_timestamp_ms` | (nanos) → TIMESTAMP | `make_timestamp_ms(1705321530000::BIGINT)`→`2024-01-15 12:25:30`; `typeof(make_timestamp_ms(1705321530000::BIGINT))`→`TIMESTAMP`; `typeof(make_timestamp_ms(0::BIGINT)), typeof(make_timestamp_ns(0::BIGINT))`→`TIMESTAMP \| TIMESTAMP_NS` | — | absent |
| `make_timestamp_ns` | (nanos) → TIMESTAMP_NS | `make_timestamp_ns(1705321530000123456::BIGINT)`→`2024-01-15 12:25:30.000123`; `epoch_ns(make_timestamp_ns(1705321530000123456::BIGINT))`→`1705321530000123456` | — | absent |
| `make_timestamptz` | (micros) → TIMESTAMP WITH TIME ZONE; (year, month, day, hour, minute, seconds) → TIMESTAMP WITH TIME ZONE; (year, month, day, hour, minute, seconds, timezone) → TIMESTAMP WITH TIME ZONE | `make_timestamptz(2024, 1, 15, 13, 45, 30.0)`→`2024-01-15 13:45:30+00:00`; `typeof(make_timestamptz(2024, 1, 15, 13, 45, 30.0))`→`TIMESTAMP WITH TIME ZONE`; `make_timestamptz(1704067200::BIGINT)`→`1970-01-01 00:28:24.067200+00:00` | — | make_timestamp(6 args) exists — returns TIMESTAMP, not TIMESTAMPTZ |
| `millennium` | (ts) → BIGINT | `millennium(DATE '2024-01-15')`→`3`; `millennium(DATE '0999-01-15')`→`1` | — | interval unit parse only |
| `monthname` | (ts) → VARCHAR | `monthname(DATE '2024-01-15')`→`January` | — | absent |
| `nanosecond` | (tsns) → BIGINT | `nanosecond(TIMESTAMP_NS '2024-01-15 13:45:30.123456789')`→`30123456789`; `nanosecond(TIME_NS '13:45:30.123456789')`→`30123456789` | — | absent (µs helpers exist in types) |
| `normalized_interval` | (interval) → INTERVAL | `normalized_interval(INTERVAL 25 MONTH)`→`750 days, 0:00:00`; `normalized_interval(INTERVAL '36 months 100 days')`→`1180 days, 0:00:00`; `typeof(normalized_interval(INTERVAL 25 MONTH))`→`INTERVAL` (+1) | — | absent |
| `now` | () → TIMESTAMP WITH TIME ZONE | `typeof(now())`→`TIMESTAMP WITH TIME ZONE` | — | absent (no SQL now()) |
| `time_bucket` | (bucket_width, timestamp) → TIMESTAMP WITH TIME ZONE; (bucket_width, timestamp) → TIME; (bucket_width, timestamp) → TIMESTAMP; (bucket_width, timestamp) → DATE (+9 more overloads) | `time_bucket(INTERVAL '1 month', DATE '2024-03-15')`→`2024-03-01`; `time_bucket(INTERVAL '5 days', DATE '2024-01-01')`→`2023-12-28`; `time_bucket(INTERVAL '1 hour', TIMESTAMP '2024-01-15 13:45:30', INTERVAL '15 minutes')`→`2024-01-15 13:15:00` (+2) | — | absent |
| `timetz_byte_comparable` | (time_tz) → UBIGINT | `timetz_byte_comparable(CAST(TIME '12:34:56+05' AS TIME WITH TIME ZONE))`→`1726291640320057599` | — | absent |
| `timezone` | (offset, time_tz) → TIME WITH TIME ZONE; (timezone, date) → TIMESTAMP WITH TIME ZONE; (timezone, timestamp) → TIME WITH TIME ZONE; (timezone, timestamp) → TIMESTAMPTZ_NS (+4 more overloads) | `timezone('America/Los_Angeles', TIMESTAMPTZ '2024-01-15 13:45:30+00')`→`2024-01-15 05:45:30`; `timezone(TIMESTAMPTZ '2024-06-15 13:45:30+00')`→`0`; `typeof(timezone(TIMESTAMPTZ '2024-06-15 13:45:30+00'))`→`BIGINT` (+2) | — | registered core (n==2, eval_datetime) — conversion overload only; date_part field returns 0 (session TZ not honored) |
| `timezone_hour` | (ts) → BIGINT | `timezone_hour(TIMESTAMPTZ '2024-01-15 13:45:30+00')`→`0`; `timezone_hour(TIMESTAMPTZ '2024-01-15 13:45:30+02')`→`0` | — | date_part field only (returns 0) |
| `timezone_minute` | (ts) → BIGINT | `timezone_minute(TIMESTAMPTZ '2024-01-15 13:45:30+00')`→`0`; `timezone_minute(TIMESTAMPTZ '2024-01-15 13:45:30+02:30')`→`0` | — | date_part field only (returns 0) |
| `to_centuries` | (integer) → INTERVAL | `to_centuries(2)`→`72000 days, 0:00:00` | — | absent |
| `to_days` | (integer) → INTERVAL | `to_days(3)`→`3 days, 0:00:00` | — | absent |
| `to_decades` | (integer) → INTERVAL | `to_decades(2)`→`7200 days, 0:00:00` | — | absent |
| `to_hours` | (integer) → INTERVAL | `to_hours(5)`→`5:00:00` | — | absent |
| `to_microseconds` | (integer) → INTERVAL | `to_microseconds(1500)`→`0:00:00.001500` | — | absent |
| `to_milliseconds` | (double) → INTERVAL | `to_milliseconds(1500)`→`0:00:01.500000` | — | absent |
| `to_minutes` | (integer) → INTERVAL | `to_minutes(90)`→`1:30:00` | — | absent |
| `to_months` | (integer) → INTERVAL | `to_months(25)`→`750 days, 0:00:00` | — | absent |
| `to_quarters` | (integer) → INTERVAL | `to_quarters(5)`→`450 days, 0:00:00` | — | absent |
| `to_seconds` | (double) → INTERVAL | `to_seconds(90)`→`0:01:30` | — | absent |
| `to_timestamp` | (sec) → TIMESTAMP WITH TIME ZONE | `to_timestamp(1704067200)`→`2024-01-01 00:00:00+00:00`; `typeof(to_timestamp(1704067200))`→`TIMESTAMP WITH TIME ZONE` | — | absent |
| `to_weeks` | (integer) → INTERVAL | `to_weeks(2)`→`14 days, 0:00:00` | — | absent |
| `to_years` | (integer) → INTERVAL | `to_years(3)`→`1080 days, 0:00:00` | — | absent |
| `today` | () → DATE | `today()`→`2026-12-24`; `typeof(today())`→`DATE` | — | absent |
| `transaction_timestamp` | () → TIMESTAMP WITH TIME ZONE | `typeof(transaction_timestamp())`→`TIMESTAMP WITH TIME ZONE` | — | absent |
| `try_strptime` | (text, format) → TIMESTAMP | `try_strptime('2024-01-15', '%Y-%m-%d')`→`2024-01-15 00:00:00`; `try_strptime('not a date', '%Y-%m-%d')`→`None` | — | absent (strptime exists) |
| `weekday` | (ts) → BIGINT | `weekday(DATE '2024-01-15')`→`1`; `weekday(DATE '2024-01-14'), weekday(DATE '2024-01-15'), weekday(DATE '2024-01-13')`→`0 \| 1 \| 6` | — | date_part field only (dow semantics, Sunday=0 — same as oracle standalone) |
| `weekofyear` | (ts) → BIGINT | `weekofyear(DATE '2024-01-15')`→`3`; `weekofyear(DATE '2026-01-01')`→`1`; `weekday(DATE '2024-01-14'), weekofyear(DATE '2024-01-01')`→`0 \| 1` | — | date_part 'week' only |
| `yearweek` | (ts) → BIGINT | `yearweek(DATE '2024-01-15')`→`202403`; `yearweek(DATE '2026-01-01')`→`202601` | — | absent |

### 4.2 W3 aliases and overload notes

- `date_sub(part, start, end)` = `datesub` = signed `end - start` in whole `part` units: `date_sub('day', DATE '2024-01-10', DATE '2024-01-15')` → `5`; `date_sub('month', DATE '2024-01-31', DATE '2024-03-01')` → `1`; `date_sub('quarter', ...)` → `4` for a year span. Distinct from `date_diff` (bounds-inclusive month/week counting) — verify both against oracle per unit.
- `datepart`/`datetrunc` accept the same specifier set as `date_part`/`date_trunc` plus `decade`, `century`, `millennium`, `era`, `julian`, `dayname`, `monthname`, `weekofyear`, `yearweek`, `nanosecond` (probed: `datepart('yearweek', DATE '2024-01-01')` → `202401`; `datepart('julian', DATE '2000-01-01')` → `2451545.0`; `datepart('era', ...)` → `1`; `datepart('dayname')` **errors** — not a specifier; `epoch_us`/`epoch_ms` are **not** specifiers).
- `datetrunc('week', ...)` truncates to Monday; `time_bucket` sub-month default origin is 2000-01-03 (`time_bucket(INTERVAL '5 days', DATE '2024-01-01')` → `2023-12-28`), month/year origin 2000-01-01; overloads: `(bucket_width, ts[, offset[, origin]])`, TZ-aware form `(bucket_width, TIMESTAMPTZ, timezone_string)` and 5-arg `(bucket_width, TIMESTAMPTZ, interval, origin TIMESTAMPTZ, timezone)` fails to bind — the probed TZ forms are `(INTERVAL, TIMESTAMPTZ, 'UTC')` and 4-arg with TIMESTAMPTZ origin. `time_bucket` return type tracks input (DATE in, DATE out; TIMESTAMPTZ in, TIMESTAMPTZ out).
- `normalized_interval` is **day-normalized** in 2.0.1: `INTERVAL 25 MONTH` → `750 days` (not `2 years 1 month`); negative intervals keep the sign (`-750 days`).
- `ago(INTERVAL)` = `now() - INTERVAL` → TIMESTAMPTZ (nondeterministic; parity tests must compare shape/typeof only).
- `to_*` constructors all return INTERVAL with day-normalized display: `to_years(3)` → `1080 days`, `to_months(25)` → `750 days`, `to_quarters(5)` → `450 days`, `to_weeks(2)` → `14 days`, `to_decades(2)` → `7200 days`, `to_centuries(2)` → `72000 days`, `to_hours(5)` → `05:00:00`-style (probe r1).
- `make_timestamptz` overloads: 6 numeric args (y,m,d,h,m,s) → TIMESTAMPTZ; 1 BIGINT arg = **microseconds** since epoch (`make_timestamptz(1704067200::BIGINT)` → `1970-01-01 00:28:24.067200+00:00`, i.e. seconds value interpreted as µs); fractional args fail to bind (DECIMAL literals).
- `make_timestamp_ms(ns_millis)` → TIMESTAMP; `make_timestamp_ns(ns_nanos)` → TIMESTAMP_NS (`epoch_ns(make_timestamp_ns(1705321530000123456::BIGINT))` → `1705321530000123456` — round-trip golden).
- `timezone` triple-check: `(VARCHAR zone, TIMESTAMP)` → TIMESTAMPTZ; `(VARCHAR zone, TIMESTAMPTZ)` → local TIMESTAMP (`timezone('America/Los_Angeles', TIMESTAMPTZ '2024-01-15 13:45:30+00')` → `2024-01-15 05:45:30`); `(TIMESTAMPTZ)` → session offset seconds BIGINT.
- `timetz_byte_comparable(TIME WITH TIME ZONE)` → BIGINT sort key (`1726291640320057599` for `12:34:56+05`). Requires TIMETZ values, which buckdb can construct via `CAST(TIME '...' AS TIME WITH TIME ZONE)`.
- `weekday` standalone = `dow` semantics (Sunday=0): `weekday(DATE '2024-01-14')` (Sunday) → `0`, Monday → `1`. Matches buckdb's existing date_part `weekday` field.
- `try_strptime` returns NULL on failure (strptime raises); error text for strptime in §2 catalog; buckdb's strptime error text already matches.

## 5. W4 — list/array (119 names)

Critical binding rules (measured 2.0.1):

- **Fixed ARRAY vs LIST are distinct types.** `[1,2,3]` is `INTEGER[]`; `CAST([1,2,3] AS INTEGER[3])` / `array_value(1,2,3)` (`INTEGER[2]` type for 2 args) is fixed ARRAY. The vector-math family (`array_distance`, `array_dot_product`, `array_inner_product`, `array_cosine_*`, `array_cross_product`, `array_negative_*`) binds **only fixed ARRAY of FLOAT/DOUBLE** — `[1,2]::DOUBLE[]` (LIST) fails; `CAST([1,2] AS DOUBLE[2])` works. The `list_*` twins accept LIST of DOUBLE.
- List literals with decimal elements bind as `DECIMAL(2,1)[]` and miss the FLOAT/DOUBLE candidates — vector functions need explicit DOUBLE/FLOAT casts; builders must reproduce the `No function matches... Candidate functions:` binder text or pick the DOUBLE[] candidate exactly.
- `array_value()` (0 args) is the 2.0 empty-ARRAY error: `Invalid Input Error: array_value requires at least one argument`. `array_value(1,2)` → type `INTEGER[2]`; empty literal `[]` has type `"NULL"[]`.
- `||` on two lists failed in 2.0.1 probe (`Cannot concatenate types VARCHAR and VARCHAR[]` for the mixed case) — list `||` exists as parser sugar for `list_concat` but VARCHAR+LIST mixing errors; not part of this wave (W9a operators).
- `cardinality` works on both LIST and fixed ARRAY; `array_length(list, 1)` second arg optional in the common overload (probed `array_length([1,2,3])` → `3`), `dim != 1` raises `Not implemented Error: array_length for lists with dimensions other than 1 not implemented`.
- Negative indices: `list_extract`/`array_extract`/`list_element` accept negatives (−1 = last); out-of-range → NULL (no error). `list_slice`/`array_slice` support negatives and a 4-arg step form (`array_slice([1,2,3,4,5], 5, 1, -2)` → `[5, 3, 1]`).
- `list_distinct` drops NULLs entirely (`[NULL,NULL]` → `[]`; `[1,NULL,1,NULL,2]` → `[2, 1]`); `list_unique` counts distinct incl. NULL handling (`list_unique([1,NULL,1,2])` → `2`); order of `list_distinct` is first-occurrence; `list_intersect([1,1,2],[2,1])` → `[1, 2]` (2.0 order, left-list order preserved — 1.4 returned `[2,1]`).
- `list_sort` order strings: `ASC`, `ASCENDING`, `DESC`, `DESCENDING`, `DEFAULT` only; NULLs go last by default (`[3,1,None]` for DESC of `[3,NULL,1]`); `DESC NULLS FIRST` errors (§2 catalog).
- `list_zip` truncates to shortest, element type `TUPLE(...)`: `list_zip([1,2,3],[4,5])` → `[(1, 4), (2, 5)]`.
- `flatten` only removes one level of nesting; mixed depths fail (§2 catalog). `flatten([[]])` → `[]` typed `"NULL"[]`.
- `grade_up`/`array_grade_up`/`list_grade_up` return BIGINT[] of positions (1-based), NULLs sort last: `grade_up([NULL,3,1])` → `[3, 2, 1]`.
- `list_select(list, indices)` keeps order of the index list: `list_select(['a','b','c'], [3,1])` → `['c', 'a']`.
- `list_aggregate(list, 'name'[, extra])` dispatches by aggregate name incl. multi-arg: `list_aggregate([1,2,3], 'string_agg', ',')` → `1,2,3`. The `list_sum/list_avg/list_max/...` names (42 of them, mostly macros in DuckDB: `list_string_agg(l)` = `list_aggr(l, 'string_agg')`) expand through it — implement as one dispatcher + macro-table, not 42 bodies.
- `equi_width_bins(min, max, bin_count[, nice_rounding])` → ANY[]; only the 4-arg form with DOUBLE min/max bound in probes (`equi_width_bins(0.0, 10.0, 5, true)` → `[2.0, 4.0, 6.0, 8.0, 10.0]`); 3-arg forms hit binder candidate errors with literal int/decimal args — reproduce or support both, verify against oracle per signature.
- `is_histogram_other_bin(x)` → false for everything probed (sentinel check; goldens: `false` for 'other', 3, 'a').
- `generate_subscripts(arr[, dim])` is a **table-returning macro** = `unnest(generate_series(1, array_length(arr, dim)))`: scalar call returns rows 1..n (`SELECT generate_subscripts([10,20,30])` → 1,2,3 rows; joins positionally: `SELECT unnest([10,20,30]), generate_subscripts([10,20,30]) FROM (SELECT 1)` → (10,1),(20,2),(30,3)). Table-macro expansion is a **cross-lane dependency** (buckdb table-function binder has no macro expansion).
- `unpivot_list` is the internal scalar used by UNPIVOT: `unpivot_list(1,2,3)` → `[1, 2, 3]`, `unpivot_list([1,2,3])` → `[[1, 2, 3]]` (wraps into nested list). Low value; register + implement as variadic wrap.

### 5.1 W4 list/array per-name matrix

| Name | Overloads (2.0.1) | Goldens (measured) | NULL | buckdb now |
|---|---|---|---|---|
| `apply` | (list, lambda) → ANY[] | `apply([1,2,3], lambda x: x * 10)`→`[10, 20, 30]` | — | absent |
| `array_aggr` | (list, function_name) → ANY | `array_aggr([1,2,3], 'sum')`→`6` | — | absent |
| `array_aggregate` | (list, function_name) → ANY | `array_aggregate([1,2,3], 'sum')`→`6` | — | absent |
| `array_append` | ('arr', 'el') (macro: `list_append(arr, el)`) | `array_append([1,2,3], 4)`→`[1, 2, 3, 4]` | — | absent |
| `array_apply` | (list, lambda) → ANY[] | `array_apply([1,2,3], lambda x: x * 10)`→`[10, 20, 30]` | — | absent |
| `array_cat` | () → ANY[] | `array_cat([1,2],[3])`→`[1, 2, 3]` | — | absent |
| `array_concat` | () → ANY[] | `array_concat([1,2],[3],[4])`→`[1, 2, 3, 4]` | — | absent |
| `array_contains` | (list, element) → BOOLEAN | `array_contains([1,2,3], 2)`→`True`; `array_contains([1,2,3], 9)`→`False`; `array_contains([1,NULL], NULL)`→`None` | — | absent |
| `array_cosine_distance` | (array1, array2) → DOUBLE; (array1, array2) → FLOAT | `array_cosine_distance(CAST([1,0] AS DOUBLE[2]), CAST([0,1] AS DOUBLE[2]))`→`1.0` | — | absent |
| `array_cosine_similarity` | (array1, array2) → DOUBLE; (array1, array2) → FLOAT | `array_cosine_similarity(CAST([1,0] AS DOUBLE[2]), CAST([1,2] AS DOUBLE[2]))`→`0.4472135954999579` | — | absent |
| `array_cross_product` | (array1, array2) → DOUBLE[3]; (array1, array2) → FLOAT[3] | `array_cross_product([1,0,0],[0,1,0])`→`(0.0, 0.0, 1.0)`; `array_cross_product([1.0,0.0,0.0],[0.0,1.0,0.0])`→`(0.0, 0.0, 1.0)`; `array_cross_product(CAST([1,0,0] AS DOUBLE[3]), CAST([0,1,0] AS DOUBLE[3]))`→`(0.0, 0.0, 1.0)` | — | absent |
| `array_distance` | (array1, array2) → FLOAT; (array1, array2) → DOUBLE | `array_distance(CAST([0,0] AS DOUBLE[2]), CAST([3,4] AS DOUBLE[2]))`→`5.0`; `array_distance(CAST([0,0] AS FLOAT[2]), CAST([3,4] AS FLOAT[2])), typeof(array_distance(CAST([0,0] AS FLOAT[2]), CAST([3,4] AS FLOAT[2])))`→`5.0 \| FLOAT` | — | absent |
| `array_distinct` | (list) → T[] | `array_distinct([1,1,2,3,3])`→`[3, 2, 1]` | — | absent |
| `array_dot_product` | (array1, array2) → DOUBLE; (array1, array2) → FLOAT | `array_dot_product(CAST([1,2] AS DOUBLE[2]), CAST([3,4] AS DOUBLE[2]))`→`11.0` | — | absent |
| `array_extract` | (list, index) → T; (string, index) → VARCHAR; (struct, entry) → ANY; (tuple, index) → ANY | `array_extract([10,20,30], 2)`→`20`; `array_extract(ARRAY[10,20,30]::INTEGER[3], 2)`→`20`; `array_extract(CAST([1,2,3] AS INTEGER[3]), -1)`→`3` | — | absent |
| `array_filter` | (list, lambda) → ANY[] | `array_filter([1,2,3,4], lambda x: x % 2 = 0)`→`[2, 4]` | — | absent |
| `array_grade_up` | (list) → BIGINT[]; (list, sort_order) → BIGINT[]; (list, sort_order, null_order) → BIGINT[] | `array_grade_up([30,10,20])`→`[2, 3, 1]` | — | absent |
| `array_has` | (list, element) → BOOLEAN | `array_has([1,2,3], 2)`→`True` | — | absent |
| `array_has_all` | (list1, list2) → BOOLEAN | `array_has_all([1,2,3],[2,3])`→`True`; `array_has_all([1,2,3],[2,9])`→`False` | — | absent |
| `array_has_any` | (list1, list2) → BOOLEAN | `array_has_any([1,2,3],[9,2])`→`True` | — | absent |
| `array_indexof` | (list, element) → INTEGER | `array_indexof([10,20,30], 20)`→`2` | — | absent |
| `array_inner_product` | (array1, array2) → DOUBLE; (array1, array2) → FLOAT | `array_inner_product(CAST([1,2] AS DOUBLE[2]), CAST([3,4] AS DOUBLE[2]))`→`11.0` | — | absent |
| `array_intersect` | (list1, list2) → T[] | `array_intersect([1,2,3],[2,3,4])`→`[2, 3]` | — | absent |
| `array_length` | (list) → BIGINT; (list, dimension) → BIGINT | `array_length([1,2,3], 1)`→`3`; `array_length(ARRAY[1,2,3]::INTEGER[3], 1)`→`3`; `array_length([1,2,3])`→`3` (+1) | — | absent |
| `array_negative_dot_product` | (array1, array2) → DOUBLE; (array1, array2) → FLOAT | `array_negative_dot_product(CAST([1,2] AS DOUBLE[2]), CAST([3,4] AS DOUBLE[2]))`→`-11.0` | — | absent |
| `array_negative_inner_product` | (array1, array2) → DOUBLE; (array1, array2) → FLOAT | — | — | absent |
| `array_pop_back` | ('arr',) (macro: `arr[:(len(arr) - 1)]`) | `array_pop_back([1,2,3])`→`[1, 2]` | — | absent |
| `array_pop_front` | ('arr',) (macro: `arr[2:]`) | `array_pop_front([1,2,3])`→`[2, 3]` | — | absent |
| `array_position` | (list, element) → INTEGER | `array_position([10,20,30], 30)`→`3` | — | absent |
| `array_prepend` | ('el', 'arr') (macro: `list_prepend(el, arr)`) | `array_prepend(0, [1,2])`→`[0, 1, 2]` | — | absent |
| `array_push_back` | ('arr', 'e') (macro: `list_concat(arr, list_value(e))`) | `array_push_back([1,2], 3)`→`[1, 2, 3]` | — | absent |
| `array_push_front` | ('arr', 'e') (macro: `list_concat(list_value(e), arr)`) | `array_push_front([1,2], 0)`→`[0, 1, 2]` | — | absent |
| `array_reduce` | (list, lambda) → ANY; (list, lambda, initial_value) → ANY | `array_reduce([1,2,3], lambda a, b: a + b)`→`6` | — | absent |
| `array_resize` | (list, size) → ANY[]; (list, size, value) → ANY[] | `array_resize([1,2], 4, 9)`→`[1, 2, 9, 9]` | — | absent |
| `array_reverse` | ('l',) (macro: `list_reverse(l)`) | `array_reverse([1,2,3])`→`[3, 2, 1]` | — | absent |
| `array_reverse_sort` | (list) → ANY[]; (list, null_order) → ANY[] | `array_reverse_sort([3,1,2])`→`[3, 2, 1]` | — | absent |
| `array_select` | (value_list, index_list) → T[] | `array_select([10,20,30,40], [2,4])`→`[20, 40]` | — | absent |
| `array_slice` | (list, begin, end) → ANY; (list, begin, end, step) → ANY | `array_slice([1,2,3,4,5], 2, 4)`→`[2, 3, 4]`; `array_slice([1,2,3,4,5], -3, -2)`→`[3, 4]` | — | absent |
| `array_sort` | (list) → ANY[]; (list, sort_order) → ANY[]; (list, sort_order, null_order) → ANY[] | `array_sort([3,1,2])`→`[1, 2, 3]`; `array_sort([3,1,2], 'DESC')`→`[3, 2, 1]` | — | absent |
| `array_to_string` | ('arr', 'sep') (macro: `CASE  WHEN ((len(CAST(arr AS VARCHAR[])) = 0)) THEN ('') ELS`) | `array_to_string([1,2,3], ', ')`→`1, 2, 3`; `array_to_string([1,NULL,3], ',')`→`1,3` | — | absent |
| `array_to_string_comma_default` | ('arr', 'sep') (macro: `CASE  WHEN ((len(CAST(arr AS VARCHAR[])) = 0)) THEN ('') ELS`) | `array_to_string_comma_default([1,2,3])`→`1,2,3` | — | absent |
| `array_transform` | (list, lambda) → ANY[] | `array_transform([1,2,3], lambda x: x + 1)`→`[2, 3, 4]` | — | absent |
| `array_unique` | (list) → UBIGINT | `array_unique([1,1,2])`→`2` | — | absent |
| `array_value` | () → ARRAY | `array_value(1,2,3)`→`(1, 2, 3)`; `typeof(array_value(1,2,3))`→`INTEGER[3]`; `typeof([1,2,3])`→`INTEGER[]` | — | absent (List type exists; fixed Array type exists in types.blood) |
| `array_where` | (value_list, mask_list) → T[] | — | — | absent |
| `array_zip` | () → STRUCT[] | `array_zip([1,2,3],[4,5])`→`[(1, 4), (2, 5), (3, None)]` | — | absent |
| `equi_width_bins` | (min, max, bin_count, nice_rounding) → ANY[] | `equi_width_bins(0.0, 10.0, 5, true)`→`[2.0, 4.0, 6.0, 8.0, 10.0]` | — | absent |
| `filter` | (list, lambda) → ANY[] | `filter([1,2,3,4], lambda x: x > 2)`→`[3, 4]` | — | absent |
| `flatten` | (nested_list) → T[] | `flatten([[1,2],[3],[4,5]])`→`[1, 2, 3, 4, 5]`; `flatten([[]])`→`[]`; `flatten([[]]), typeof(flatten([[]]))`→`[] \| "NULL"[]` | — | absent |
| `generate_subscripts` | ('arr', 'dim') (macro: `unnest(generate_series(1, array_length(arr, dim)))`) | `generate_subscripts([10,20,30])`→`1`; `unnest([10,20,30]), generate_subscripts([10,20,30]) FROM (SELECT 1)`→`10 \| 1` | — | absent (table-returning macro; core generate_series table fn exists) |
| `grade_up` | (list) → BIGINT[]; (list, sort_order) → BIGINT[]; (list, sort_order, null_order) → BIGINT[] | `grade_up([30,10,20])`→`[2, 3, 1]`; `grade_up([NULL,3,1])`→`[3, 2, 1]` | — | absent |
| `is_histogram_other_bin` | (val) → BOOLEAN | `is_histogram_other_bin('a')`→`False`; `is_histogram_other_bin(3)`→`False` | — | absent |
| `list_aggr` | (list, function_name) → ANY | `list_aggr([1,2,3], 'sum')`→`6` | — | absent |
| `list_aggregate` | (list, function_name) → ANY | `list_aggregate([1,2,3], 'sum')`→`6`; `list_aggregate([1,2,3], 'max')`→`3`; `list_aggregate([1,2,3], 'max'), list_aggregate([1,2,3], 'string_agg', ',')`→`3 \| 1,2,3` | — | absent (AggState machinery exists in aggregate.blood; name-dispatch needs wiring) |
| `list_any_value` | ('l',) (macro: `list_aggr(l, 'any_value')`) | `list_any_value([1,2,3])`→`1` | — | absent |
| `list_append` | ('l', 'e') (macro: `list_concat(l, list_value(e))`) | `list_append([1,2], 3)`→`[1, 2, 3]` | — | absent |
| `list_apply` | (list, lambda) → ANY[] | `list_apply([1,2,3], lambda x, i: x + i)`→`[2, 4, 6]` | — | absent |
| `list_approx_count_distinct` | ('l',) (macro: `list_aggr(l, 'approx_count_distinct')`) | `list_approx_count_distinct([1,1,2,3])`→`3` | — | absent |
| `list_avg` | ('l',) (macro: `list_aggr(l, 'avg')`) | `list_avg([1,2,3])`→`2.0` | — | absent |
| `list_bit_and` | ('l',) (macro: `list_aggr(l, 'bit_and')`) | `list_bit_and([7,3,1])`→`1` | — | absent |
| `list_bit_or` | ('l',) (macro: `list_aggr(l, 'bit_or')`) | `list_bit_or([1,2,4])`→`7` | — | absent |
| `list_bit_xor` | ('l',) (macro: `list_aggr(l, 'bit_xor')`) | `list_bit_xor([1,2,4])`→`7` | — | absent |
| `list_bool_and` | ('l',) (macro: `list_aggr(l, 'bool_and')`) | `list_bool_and([true,true,false])`→`False` | — | absent |
| `list_bool_or` | ('l',) (macro: `list_aggr(l, 'bool_or')`) | `list_bool_or([false,false,true])`→`True` | — | absent |
| `list_cat` | () → ANY[] | `list_cat([1,2],[3])`→`[1, 2, 3]` | — | absent |
| `list_concat` | () → ANY[] | `list_concat([1,2],[3],[4])`→`[1, 2, 3, 4]` | — | absent |
| `list_cosine_distance` | (list1, list2) → FLOAT; (list1, list2) → DOUBLE | `list_cosine_distance([1,0],[0,1])`→`1.0`; `list_cosine_distance([1.0,0.0],[0.0,1.0])`→`1.0`; `list_cosine_distance([1,0]::DOUBLE[],[0,1]::DOUBLE[])`→`1.0` | — | absent |
| `list_cosine_similarity` | (list1, list2) → DOUBLE; (list1, list2) → FLOAT | `list_cosine_similarity([1,0],[1,0])`→`1.0`; `list_cosine_similarity([1.0,0.0],[1.0,2.0])`→`0.4472135954999579`; `list_cosine_similarity([1,0]::DOUBLE[],[1,2]::DOUBLE[])`→`0.4472135954999579` | — | absent |
| `list_count` | ('l',) (macro: `list_aggr(l, 'count')`) | `list_count([1,2,3])`→`3` | — | absent |
| `list_distance` | (list1, list2) → DOUBLE; (list1, list2) → FLOAT | `list_distance([0,0],[3,4])`→`5.0`; `list_distance([0.0,0.0],[3.0,4.0])`→`5.0`; `list_distance([0,0]::DOUBLE[],[3,4]::DOUBLE[])`→`5.0` | — | absent |
| `list_distinct` | (list) → T[] | `list_distinct([1,1,2,3,3])`→`[3, 2, 1]`; `list_distinct([NULL,NULL])`→`[]` | — | absent |
| `list_dot_product` | (list1, list2) → DOUBLE; (list1, list2) → FLOAT | `list_dot_product([1,2],[3,4])`→`11.0`; `list_dot_product([1.0,2.0],[3.0,4.0])`→`11.0`; `list_dot_product([1,2]::DOUBLE[],[3,4]::DOUBLE[])`→`11.0` | — | absent |
| `list_element` | (list, index) → T; (string, index) → VARCHAR | `list_element([10,20,30], 2)`→`20` | — | absent |
| `list_entropy` | ('l',) (macro: `list_aggr(l, 'entropy')`) | `list_entropy([1,1,2])`→`0.9182958340544893` | — | absent |
| `list_filter` | (list, lambda) → ANY[] | `list_filter([1,2,3,4], lambda x: x % 2 = 0)`→`[2, 4]`; `list_filter([1,2,3], lambda x, i: i < 2)`→`[1]` | — | absent |
| `list_first` | ('l',) (macro: `list_aggr(l, 'first')`) | `list_first([10,20])`→`10` | — | absent |
| `list_grade_up` | (list) → BIGINT[]; (list, sort_order) → BIGINT[]; (list, sort_order, null_order) → BIGINT[] | `list_grade_up([30,10,20])`→`[2, 3, 1]` | — | absent |
| `list_has` | (list, element) → BOOLEAN | `list_has([1,2,3], 2)`→`True` | — | absent |
| `list_has_all` | (list1, list2) → BOOLEAN | `list_has_all([1,2,3],[2,3])`→`True` | — | absent |
| `list_has_any` | (list1, list2) → BOOLEAN | `list_has_any([1,2,3],[9,2])`→`True` | — | absent |
| `list_histogram` | ('l',) (macro: `list_aggr(l, 'histogram')`) | `list_histogram([1,1,2])`→`{1: 2, 2: 1}` | — | absent |
| `list_indexof` | (list, element) → INTEGER | `list_indexof([10,20,30], 20)`→`2` | — | absent |
| `list_inner_product` | (list1, list2) → DOUBLE; (list1, list2) → FLOAT | `list_inner_product([1,2],[3,4])`→`11.0`; `list_inner_product([1.0,2.0],[3.0,4.0])`→`11.0`; `list_inner_product([1,2]::DOUBLE[],[3,4]::DOUBLE[])`→`11.0` | — | absent |
| `list_intersect` | (list1, list2) → T[] | `list_intersect([1,2,3],[2,3,4])`→`[2, 3]` | — | absent |
| `list_kurtosis` | ('l',) (macro: `list_aggr(l, 'kurtosis')`) | `list_kurtosis([1,2,3,4,5])`→`-1.2000000000000002` | — | absent |
| `list_kurtosis_pop` | ('l',) (macro: `list_aggr(l, 'kurtosis_pop')`) | `list_kurtosis_pop([1,2,3,4,5])`→`-1.3` | — | absent |
| `list_last` | ('l',) (macro: `list_aggr(l, 'last')`) | `list_last([10,20])`→`20` | — | absent |
| `list_mad` | ('l',) (macro: `list_aggr(l, 'mad')`) | `list_mad([1,2,3,10])`→`1.0` | — | absent |
| `list_max` | ('l',) (macro: `list_aggr(l, 'max')`) | `list_max([1,5,3])`→`5` | — | absent |
| `list_median` | ('l',) (macro: `list_aggr(l, 'median')`) | `list_median([1,2,3,4])`→`2.5` | — | absent |
| `list_min` | ('l',) (macro: `list_aggr(l, 'min')`) | `list_min([1,5,3])`→`1` | — | absent |
| `list_mode` | ('l',) (macro: `list_aggr(l, 'mode')`) | `list_mode([1,1,2])`→`1` | — | absent |
| `list_negative_dot_product` | (list1, list2) → FLOAT; (list1, list2) → DOUBLE | `list_negative_dot_product([1,2],[3,4])`→`-11.0`; `list_negative_dot_product([1.0,2.0],[3.0,4.0])`→`-11.0`; `list_negative_dot_product([1,2]::DOUBLE[],[3,4]::DOUBLE[])`→`-11.0` | — | absent |
| `list_negative_inner_product` | (list1, list2) → DOUBLE; (list1, list2) → FLOAT | `list_negative_inner_product([1,2],[3,4])`→`-11.0`; `list_negative_inner_product([1.0,2.0],[3.0,4.0])`→`-11.0`; `list_negative_inner_product([1,2]::DOUBLE[],[3,4]::DOUBLE[])`→`-11.0` | — | absent |
| `list_pack` | () → "NULL"[]; (value) → T[] | `list_pack(1,2,3)`→`[1, 2, 3]` | — | absent |
| `list_position` | (list, element) → INTEGER | `list_position([10,20,30], 30)`→`3`; `list_position([1,NULL], NULL)`→`2` | — | absent |
| `list_prepend` | ('e', 'l') (macro: `list_concat(list_value(e), l)`) | `list_prepend(0, [1,2])`→`[0, 1, 2]` | — | absent |
| `list_product` | ('l',) (macro: `list_aggr(l, 'product')`) | `list_product([2,3,4])`→`24.0` | — | absent |
| `list_reduce` | (list, lambda) → ANY; (list, lambda, initial_value) → ANY | `list_reduce([1,2,3], lambda a, b: a + b)`→`6` | — | absent |
| `list_resize` | (list, size) → ANY[]; (list, size, value) → ANY[] | `list_resize([1,2], 4, 9)`→`[1, 2, 9, 9]`; `list_resize([1,2,3,4], 2)`→`[1, 2]`; `list_resize([1,2], 4)`→`[1, 2, None, None]` | — | absent |
| `list_reverse` | ('l',) (macro: `l[:-:-1]`) | `list_reverse([1,2,3])`→`[3, 2, 1]` | — | absent |
| `list_reverse_sort` | (list) → ANY[]; (list, null_order) → ANY[] | `list_reverse_sort([3,1,2])`→`[3, 2, 1]` | — | absent |
| `list_select` | (value_list, index_list) → T[] | `list_select([10,20,30,40], [2,4])`→`[20, 40]` | — | absent |
| `list_sem` | ('l',) (macro: `list_aggr(l, 'sem')`) | `list_sem([1,2,3,4])`→`0.5590169943749475` | — | absent |
| `list_skewness` | ('l',) (macro: `list_aggr(l, 'skewness')`) | `list_skewness([1,2,3,4,5])`→`0.0` | — | absent |
| `list_slice` | (list, begin, end) → ANY; (list, begin, end, step) → ANY | `list_slice([1,2,3,4,5], 2, 4)`→`[2, 3, 4]` | — | absent |
| `list_sort` | (list) → ANY[]; (list, sort_order) → ANY[]; (list, sort_order, null_order) → ANY[] | `list_sort([3,1,2])`→`[1, 2, 3]`; `list_sort([3,NULL,1],'DESC')`→`[3, 1, None]` | — | absent |
| `list_stddev_pop` | ('l',) (macro: `list_aggr(l, 'stddev_pop')`) | `list_stddev_pop([1,2,3,4])`→`1.118033988749895` | — | absent |
| `list_stddev_samp` | ('l',) (macro: `list_aggr(l, 'stddev_samp')`) | `list_stddev_samp([1,2,3,4])`→`1.2909944487358056` | — | absent |
| `list_string_agg` | ('l',) (macro: `list_aggr(l, 'string_agg')`) | `list_string_agg(['a','b','c'])`→`a,b,c` | — | absent |
| `list_sum` | ('l',) (macro: `list_aggr(l, 'sum')`) | `list_sum([1,2,3])`→`6` | — | absent |
| `list_transform` | (list, lambda) → ANY[] | `list_transform([1,2,3], lambda x: x + 1)`→`[2, 3, 4]`; `list_transform([10,20,30], lambda x, i: i + 1)`→`[2, 3, 4]` | — | absent |
| `list_unique` | (list) → UBIGINT | `list_unique([1,1,2])`→`2` | — | absent |
| `list_var_pop` | ('l',) (macro: `list_aggr(l, 'var_pop')`) | `list_var_pop([1,2,3,4])`→`1.25` | — | absent |
| `list_var_samp` | ('l',) (macro: `list_aggr(l, 'var_samp')`) | `list_var_samp([1,2,3,4])`→`1.6666666666666667` | — | absent |
| `list_where` | (value_list, mask_list) → T[] | — | — | absent |
| `list_zip` | () → STRUCT[] | `list_zip([1,2,3],[4,5])`→`[(1, 4), (2, 5), (3, None)]`; `get_type(list_zip([1],[2])[1])::VARCHAR`→`TUPLE(INTEGER, INTEGER)` | — | absent |
| `reduce` | (list, lambda) → ANY; (list, lambda, initial_value) → ANY | `reduce([1,2,3], lambda a, b: a + b)`→`6` | — | absent |
| `unpivot_list` | () → LIST | `unpivot_list([1,2,3])`→`[[1, 2, 3]]`; `unpivot_list(1,2,3)`→`[1, 2, 3]` | — | absent (internal unpivot helper; scalar returning nested list) |


## 6. W4 — struct/map (19 names)

- Unnamed-struct family (`struct_contains`, `struct_has`, `struct_indexof`, `struct_position`) **only** binds on unnamed structs (`row(...)` / TUPLE values): `struct_has(row(1,'x'), 'x')` → true; on `struct_pack(a := 1)` → `Binder Error: "struct_has" can only be used on unnamed structs`. The lookup arg matches both values and (for row) field names loosely — probed `struct_contains(row(1,'x'), 1)` and `('x')` both true.
- `row(1,'a')` must produce the 2.0 `TUPLE(INTEGER, VARCHAR)` type (buckdb `Tuple` LogicalType exists; parser `row(` special form exists at parse_expr.blood:440 and currently binds a struct — needs a TUPLE ret).
- `struct_extract_at(row(1,'x'), 1)` → `1`; OOB → `Key index 9 ... out of range - expected an index between 1 and 1`.
- `struct_keys`/`struct_values` (2.0-new) work on named structs: `struct_keys(struct_pack(a := 1, b := 2))` → `['a', 'b']` (r1 probes), `struct_values` → field values; NULL struct → NULL.
- `struct_concat(struct_pack(a := 1), struct_pack(b := 'x'))` merges fields; `struct_insert(struct_pack(a := 1), c := 3)` / `struct_update(struct_pack(a := 1), a := 5)` are keyword-arg forms (binder must accept `:=`).
- `map_extract(map, key)` returns a LIST (`[20]`), while `map_extract_value(map, key)` returns the single value `20` (missing key → NULL); `map_entries(map([1,2],[10,20]))` → `STRUCT(key, value)[]`; `map_from_entries` takes `STRUCT(key, value)[]` (probed with `struct_pack(k/v)` names — binds regardless of field names: `{1: 2}`); `map_concat(map([1],[10]), map([2],[20]))` merges in order.
- `map_contains(map, key)` / `map_contains_entry(map, key, value)` / `map_contains_value(map, value)` → BOOLEAN; NULL map → NULL.
- `remap_struct(input, target_type, mapping, defaults)`: the probed literal shapes that bind were not found — measured errors: mapping must be STRUCT-shaped (`The mapping provided to 'remap_struct' should be of type STRUCT if it's not NULL, not 'MAP(VARCHAR, VARCHAR)'`), defaults must match target types (`Default key c does not match target type VARCHAR - add a cast`), duplicate target entries error (`Duplicate value provided for target c`). **Unverified: no successful golden found in probes; builders must find the working literal shape against the oracle (likely STRUCT literals of TYPE values) before implementing.**

### 6.1 W4 struct/map per-name matrix

| Name | Overloads (2.0.1) | Goldens (measured) | NULL | buckdb now |
|---|---|---|---|---|
| `map_concat` | () → LIST | `map_concat(map([1],[10]), map([2],[20]))`→`{1: 10, 2: 20}` | — | absent (map/map_extract/map_keys? map_values? registered — map, map_extract, element_at exist) |
| `map_contains` | (map, key) → BOOLEAN | `map_contains(map([1,2],[10,20]), 2)`→`True` | — | absent |
| `map_contains_entry` | ('map', 'key', 'value') (macro: `contains(map_entries("map"), struct_pack("key" := "key", "va`) | `map_contains_entry(map([1,2],[10,20]), 2, 20)`→`True` | — | absent |
| `map_contains_value` | ('map', 'value') (macro: `contains(map_values("map"), "value")`) | `map_contains_value(map([1,2],[10,20]), 20)`→`True` | — | absent |
| `map_entries` | (map) → STRUCT("key" K, "value" V)[] | `map_entries(map([1,2],[10,20]))`→`[{'key': 1, 'value': 10}, {'key': 2, 'value': 20}]` | — | absent |
| `map_extract_value` | (map, key) → V | `map_extract_value(map([1,2],[10,20]), 2)`→`20` | — | absent |
| `map_from_entries` | (map) → MAP(K, V) | `map_from_entries([struct_pack(key := 1, value := 'a'), struct_pack(key := 2, value := 'b')])`→`{1: 'a', 2: 'b'}` | — | absent |
| `remap_struct` | (input, target_type, mapping, defaults) → ANY | — | — | absent |
| `row` | () → TUPLE | `row(1, 'a')`→`(1, 'a')`; `typeof(row(1,'a'))`→`TUPLE(INTEGER, VARCHAR)` | — | parser special form `row(...)` exists (parse_expr.blood:440) — binds to unnamed struct; 2.0 needs TUPLE type |
| `struct_concat` | () → STRUCT | `struct_concat(struct_pack(a := 1), struct_pack(b := 'x'))`→`{'a': 1, 'b': 'x'}` | — | absent |
| `struct_contains` | (struct, entry) → BOOLEAN | `struct_contains(row(1,'x'), 1)`→`True`; `struct_contains(row(1,'x'), 'x')`→`True` | — | absent |
| `struct_extract_at` | (struct, index) → ANY | `struct_extract_at(struct_pack(a := 1, b := 2), 1)`→`1`; `struct_extract_at(row(1,'x'), 1)`→`1` | — | absent |
| `struct_has` | (struct, entry) → BOOLEAN | `struct_has(row(1,'x'), 1)`→`True`; `struct_has(row(1,'x'), 'x')`→`True` | — | absent |
| `struct_indexof` | (struct, entry) → INTEGER | `struct_indexof(row(1,2), 2)`→`2` | — | absent |
| `struct_insert` | (struct) → STRUCT | `struct_insert(struct_pack(a := 1), c := 3)`→`{'a': 1, 'c': 3}` | — | absent |
| `struct_keys` | (struct) → VARCHAR[] | `struct_keys(struct_pack(a := 1, b := 2))`→`['a', 'b']` | — | absent |
| `struct_position` | (struct, entry) → INTEGER | `struct_position(row(1,2), 2)`→`2` | — | absent |
| `struct_update` | (struct) → STRUCT | `struct_update(struct_pack(a := 1), a := 5)`→`{'a': 5}` | — | absent |
| `struct_values` | (struct) → TUPLE | `struct_values(struct_pack(a := 1, b := 2))`→`(1, 2)` | — | absent |


## 7. W4 — conditional/generic/type machinery (18 names)

- TYPE values work end-to-end in 2.0.1: `make_type('INTEGER')` → value of type `TYPE`; `get_type(expr)` → TYPE (`get_type([1,2])::VARCHAR` → `INTEGER[]`; `typeof(get_type(1))` → `TYPE`; `get_type(NULL)` returns table-form result). `make_type('DECIMAL(5,2)')` errors (`Catalog Error: Type with name DECIMAL(5,2) does not exist!` — parameterized names rejected).
- `cast_to_type(x, type_value)` **casts x to the TYPE value's own type, not the referenced type** in probes: `cast_to_type(5, make_type('VARCHAR'))` → `Conversion Error: Unimplemented type for cast (INTEGER -> TYPE)`; the working form is `cast_to_type(5, 'VARCHAR')` → `'5'` (second arg as a string). Record this quirk; builders should probe the exact accepted shapes before implementing.
- `can_cast_implicitly('INTEGER','BIGINT')`, `('VARCHAR','INTEGER')`, `('INTEGER','VARCHAR')` all → true in probes (very permissive).
- `switch(key, MAP{...}[, default])`: key first, MAP second (MAP literal form only — STRUCT literal fails to bind): `switch('b', MAP{'a':1,'b':2}, -1)` → `2`; missing key with default → `-1`; without default → NULL; NULL key → default.
- `invoke(lambda, arg1[, arg2...])`: `invoke(lambda x: x * 2, 5)` → `10`; 2-arg lambdas supported (`invoke(lambda x, y: x + y, 1, 2)` → `3`); string arg works (`invoke(lambda x: x || '!', 'abc')` → `abc!`).
- `aggregate(list, function_name)` scalar: `aggregate([1,2,3], 'sum')` → `6` (same as `list_aggregate`).
- `error(msg)` → `Invalid Input Error: boom` (message only); `assert_true(expr)` (macro `CASE WHEN expr THEN NULL ELSE error('Assertion failed') END`-shaped): `assert_true(false)` → `Invalid Input Error: Assertion failed`; true → NULL. `error()` inside `try_cast` still throws (no TRY swallow).
- Aggregate-state API (`to_aggregate_state(data, name, signature[, constants[, order_by]])`, `combine(state1, state2)`, `finalize(state)`): **could not produce a binding call from SQL in any probed shape** — `to_aggregate_state(5::INTEGER, 'sum', 'INTEGER')` fails (`No function matches...`), signature as TYPE value fails, `'INTEGER[]'` fails; `combine(1, 2)` → `Can only "combine" INTEGER, not AGGREGATE_STATE`; `finalize(list_sum([1,2]))` → `Can only "finalize" HUGEINT, not AGGREGATE_STATE`. **Unverified: these need the AGGREGATE_STATE value producer; recommend registering the names and returning the exact binder errors, and deferring real semantics to the W6/P3 aggregate-state contract lane.**
- `constant_or_null(arg1, arg2)`: returns arg1 unless arg2 is NULL (→ NULL); arg1 must be a **constant expression** (`constant_or_null(a, 2)` on a column → `Binder Error: The "arg1" argument in function "constant_or_null" must be a constant expression`).
- `alias(expr)` returns the source column name as VARCHAR: `alias(a)` → `'a'`; `alias(a+b)` → `'(a + b)'` — binder must keep the raw expression text; on literals it binds but has no meaningful name.
- `vector_type(col)` returns the execution vector kind: `vector_type(x)` over `[1,2,3]` → `CONSTANT_VECTOR` (probe) — depends on P3 execution vectors; return `CONSTANT_VECTOR`/`FLAT_VECTOR` per plan; not meaningful before P3.
- `enum_code(enum)` → UTINYINT backing code (`enum_code(CAST('medium' AS sz))` → `1` for a 3-value enum; NULL → NULL); `enum_range_boundary(start, end)` → VARCHAR[] inclusive range; `(medium, small)` → `[]` (backwards → empty). Both bind only on real ENUM values — needs P2 enum type support in the binder.
- `replace_type(value, type1, type2)`: desc "Casts all fields of type1 to type2"; probes returned the input unchanged (`replace_type([1,2], 'INTEGER', 'DOUBLE')` → `[1, 2]`; `replace_type(struct_pack(a := 1, b := 'x'), 'a', 'DOUBLE')` → unchanged) — **effect not observable in probes; treat semantics as unverified**.

### 7.1 W4 conditional/generic per-name matrix

| Name | Overloads (2.0.1) | Goldens (measured) | NULL | buckdb now |
|---|---|---|---|---|
| `aggregate` | (list, function_name) → ANY | `aggregate([1,2,3], 'sum')`→`6` | — | absent (needs lambda) |
| `alias` | (expr) → VARCHAR | `alias(a) FROM (SELECT 5 AS a) t`→`a`; `alias(b) FROM (SELECT 5 AS a, 6 AS b) t`→`b`; `alias(a+b) FROM (SELECT 1 AS a, 2 AS b) t`→`(a + b)` | — | absent |
| `assert_true` | ('condition',) (macro: `CASE  WHEN (condition) THEN (NULL) ELSE "error"('Assertion f`); ('condition', 'message') (macro: `CASE  WHEN (condition) THEN (NULL) ELSE "error"(COALESCE(('A`) | `assert_true(1 = 1)`→`None` | — | absent |
| `can_cast_implicitly` | (source_type, target_type) → BOOLEAN | `can_cast_implicitly('INTEGER', 'BIGINT')`→`True`; `can_cast_implicitly('VARCHAR', 'INTEGER')`→`True` | — | absent |
| `cast_to_type` | (param, type) → ANY | `cast_to_type(5, 'VARCHAR')`→`5` | — | absent |
| `combine` | (state1, state2) → ANY | — | — | absent |
| `constant_or_null` | (arg1, arg2) → ANY | `constant_or_null(1, 2)`→`1`; `constant_or_null(1, NULL)`→`None` | — | absent |
| `enum_code` | (enum) → ANY | — | — | absent |
| `enum_range_boundary` | (start, end) → VARCHAR[] | — | — | absent |
| `error` | (message) → "NULL" | — | — | no error() scalar; DbError machinery exists |
| `finalize` | (state) → INVALID | — | — | absent |
| `get_type` | (expression) → TYPE | `get_type([1,2])::VARCHAR`→`INTEGER[]`; `typeof(get_type(1))`→`TYPE` | — | absent |
| `invoke` | (lambda, arg1) → ANY | `invoke(lambda x: x * 2, 5)`→`10`; `invoke(lambda x: x \|\| '!', 'abc')`→`abc!`; `invoke(lambda x, y: x + y, 1, 2)`→`3` | — | absent |
| `make_type` | (name) → TYPE | `typeof(make_type('INTEGER'))`→`TYPE` | — | absent |
| `replace_type` | (param, type1, type2) → ANY | `replace_type([1,2], 'INTEGER', 'DOUBLE')`→`[1, 2]`; `replace_type(struct_pack(a := 1, b := 'x'), 'a', 'DOUBLE')`→`{'a': 1, 'b': 'x'}` | — | absent |
| `switch` | (key, map) → V; (key, map, value) → V; (map) → V; (map, value) → V | `switch('b', MAP{'a':1,'b':2}, -1)`→`2`; `switch('zzz', MAP{'a':1,'b':2}, -1)`→`-1`; `switch('b', MAP{'a':1,'b':2})`→`2` | — | absent |
| `to_aggregate_state` | (data, name, signature) → ANY; (data, name, signature, constant_parameters) → ANY; (data, name, signature, constant_parameters, order_by) → ANY | — | — | absent |
| `vector_type` | (col) → VARCHAR | `vector_type([1,2,3])`→`CONSTANT_VECTOR`; `vector_type(x) FROM (SELECT [1,2,3] AS x) t`→`CONSTANT_VECTOR` | — | absent |


## 8. W4 — bit (7 names)

- BIT type exists end-to-end in 2.0.1 probes and in buckdb types: `'1010'::BIT` displays `1010`, round-trips to VARCHAR, `bit_length(BIT '1010')` → `4`, `octet_length` → `1`.
- `bitstring(text, length)` pads with zeros: `bitstring('1010', 8)` → `00001010`; shorter than input → `Length must be equal or larger than input string`; invalid char → `Invalid character encountered in string -> bit conversion: '2'`. **2.0 requires 2 args** (1-arg call does not bind — candidate list shows `(bitstring VARCHAR, length INTEGER)` only).
- `get_bit(bitstring, n)` is **leftmost-index-0**: `get_bit(BIT '0001', 3)` → `1`, index 0 → `0`; OOB → `Out of Range Error: bit index 9 out of valid range (0..3)`. `set_bit` mirrors it.
- `bit_count` accepts BIT (`'1011'::BIT` → 3) and all int widths (`5::UBIGINT/TINYINT/BIGINT` → 2); non-numeric → binder candidate error. `bit_position(substring BIT, bitstring BIT)` → first 1-based leftmost index or 0 (`bit_position(BIT '0010', BIT '01001010')` → `3`).
- `xor(a, b)` works on ints (`xor(3,5)` → `6`, INTEGER) and BIT (`xor(BIT '1010', BIT '0110')` → `1100`).
- `bitstring_byte_comparable(BIT)` → BLOB sort key (2.0-new; not golden-probed — **unverified value shape**).

### 8.1 W4 bit per-name matrix

| Name | Overloads (2.0.1) | Goldens (measured) | NULL | buckdb now |
|---|---|---|---|---|
| `bit_count` | (x) → TINYINT; (x) → SMALLINT; (x) → BIGINT | `bit_count(BIT '1011')`→`3`; `bit_count(45::UBIGINT)`→`4`; `bit_count('1011'::BIT)`→`3` (+2) | — | absent |
| `bit_position` | (substring, bitstring) → INTEGER | `bit_position(BIT '0010', BIT '01001010')`→`3` | — | absent |
| `bitstring` | (bitstring, length) → BIT | `bitstring('1010', 8)`→`00001010`; `bitstring('1010', 6), bitstring('1010', 8)`→`001010 \| 00001010`; `'1010'::BIT, typeof('1010'::BIT), BIT '1010'::VARCHAR`→`1010 \| BIT \| 1010` | — | absent; BIT type + bitstring casts exist (types/structured.blood, planner bind 'bit'\|'bitstring' => .Bit) |
| `bitstring_byte_comparable` | (bitstring) → BLOB | `bitstring_byte_comparable(BIT '1010')`→`b'\x03\x02\x03\x02'` | — | absent |
| `get_bit` | (bitstring, index) → INTEGER | `get_bit(BIT '0010', 1)`→`0`; `get_bit(BIT '0010', 0)`→`0`; `get_bit(BIT '0001', 3), get_bit(BIT '0001', 0)`→`1 \| 0` | — | absent |
| `set_bit` | (bitstring, index, new_value) → BIT | `set_bit(BIT '0010', 0, 1)`→`1010`; `set_bit(BIT '0010', 0, 1), set_bit(BIT '0010', 1, 0)`→`1010 \| 0010` | — | absent |
| `xor` | (left, right) → TINYINT; (left, right) → SMALLINT; (left, right) → INTEGER; (left, right) → BIGINT (+7 more overloads) | `xor(3, 5)`→`6`; `xor(6, 5)`→`3`; `xor(3,5), typeof(xor(3,5)), xor(BIT '1010', BIT '0110')`→`6 \| INTEGER \| 1100` | — | absent |


## 9. buckdb implementation sketch (per wave, aligned with functions/README-waves.md)

Registration points are the already-wired hooks (do NOT touch scalar.blood/eval.blood): `wN_scalar_exists`, `wN_return_type`, `wN_arity_ok`, `wN_null_special`, `wN_ext_eval`.

### 9.1 W3 — owned files: `functions/w3_registry.blood`, `functions/w3_ext.blood`, `functions/functions_w3_tests.blood`, `tests/cases_w3.py`

- Reuse from datetime.blood namespace (same `bd.functions` namespace, no imports): `date_part_impl`, `date_trunc_impl`, `days_to_parts`, `days_from_civil`, `epoch_secs`, week/ISO helpers, `strftime_impl`/`strptime_impl`, interval helpers in `types/types.blood` (`interval` arithmetic, `format(.Interval)`).
- New helpers needed in w3_ext: civil-date math wrappers for century/decade/millennium/era/julian; `monthname`/`dayname` tables (12/7 names); `yearweek` = ISO week-year ×100 + ISO week; `normalized_interval` via interval µs→months/days normalize (month=30d, day-normalized per probes); `to_*` constructors; `time_bucket` bucket math with sub-month origin 2000-01-03 (Monday) / month origin 2000-01-01; TIMESTAMPTZ/TIMETZ micros handling via `types/timezone.blood`.
- `w3_return_type` static table: date_part-field aliases → BIGINT/INTEGER per probe; `age` → INTERVAL; `*_name` → VARCHAR; `make_time` → TIME; `make_timestamp_*` → TIMESTAMP / TIMESTAMP_NS; `make_timestamptz`/`to_timestamp`/`now`/`get_current_timestamp`/`transaction_timestamp` → TIMESTAMPTZ; `get_current_time`/`current_localtime` variants per probe (`TIME WITH TIME ZONE` vs `TIME`); `era` → BIGINT; `julian` → DOUBLE; `timezone(ts)` overload → BIGINT; `timezone(zone, ts)` → per input type (TIMESTAMP↔TIMESTAMPTZ).
- `w3_null_special`: only functions where NULL handling differs from short-circuit — none required for W3 (all probed NULL → NULL); keep false everywhere except consider `switch`-like future entries.
- Size estimate: **M** (~2-3 days): 55 names, but ~25 are thin aliases/fields and 14 `to_*`/`epoch` constructors share one helper.

### 9.2 W4a list/array — owned files: `functions/w4_registry.blood`, `functions/w4_ext.blood`, `functions/functions_w4_tests.blood`, `tests/cases_w4.py`

- Split into three sub-lanes if parallel (disjoint `w4_` prefixed helpers): (a) list shape ops (append/prepend/cat/concat/slice/sort/reverse/resize/select/distinct/unique/intersect/where/zip/flatten/pack), (b) list aggregates via AggState dispatch (`list_aggregate`/`list_aggr` + 42 `list_<agg>` names through one name→AggKind table; AggState lives in aggregate.blood, same namespace), (c) vector math (fixed-ARRAY FLOAT/DOUBLE loops) + grade_up + bins/entropy/mad/stats wrappers.
- Fixed ARRAY (`types.blood .Array(_,_)`) needs element read/write helpers in w4_ext: iterate fixed size, enforce same-size binds, produce `DOUBLE[3]` for cross_product.
- The 42 macro names (`list_sum` etc.): DuckDB marks them macro; implement as static rewrite to `list_aggregate(l, '<agg>')` inside `w4_ext_eval` (no parser changes needed) — DuckDB's own `list_string_agg(l)` macro is `list_aggr(l, 'string_agg')` per catalog.
- HOF names (`apply`, `filter`, `reduce`, `list_transform`, `list_filter`, `list_apply`, `list_where`, `array_*` twins, `aggregate`, `invoke`) need **lambda AST** — cross-lane (P2/W0). Register names + binder error text now, implement bodies when lambdas land.
- Size estimate: **L** (~1-1.5 weeks): 119 names but huge macro/alias amortization; vector math is mechanical.

### 9.3 W4b struct/map — same owned files as W4a (or separate `functions/w4s_*.blood` split if a second builder is added)

- Reuse existing Struct/Map/Tuple value plumbing (`struct_pack`, `struct_extract`, `map`, `map_extract`, parser `row(`). New: `TUPLE` return for `row` (needs planner return-type change — cross-lane, core `row` binding lives in parse_expr/bind_expr, not wave files), unnamed-struct predicates, `struct_keys`/`struct_values`/`struct_indexof`/`struct_position`/`struct_concat`/`struct_insert`/`struct_update`/`struct_extract_at`, map family, `remap_struct` (resolve oracle shape first).
- Size estimate: **S/M** (~1-2 days for 17 names + remap_struct investigation).

### 9.4 W4c conditional + bit — same wave files as W4a/b

- `error`/`assert_true`/`constant_or_null`/`alias` are binder+eval concerns: `alias` needs the raw expression text (binder keeps it for `alias(a+b)` → `'(a + b)'`) — if the binder cannot supply it from wave files, report to core owner; `constant_or_null` needs constant folding info; both are cross-lane flags.
- TYPE machinery (`make_type`, `get_type`, `cast_to_type`, `replace_type`, `can_cast_implicitly`) maps to buckdb `LogicalType.Type` values; parse type-name strings through the binder's existing `resolve_type_go` (planner/bind_expr.blood) — accessible from functions/? No: planner is a different package. **Cross-lane:** `wN_ext_eval` cannot resolve type names without a planner helper; expose one via core owner or encode a minimal name→LogicalType parser in functions/ (duplicating alias resolution is acceptable short-term: shortcut: minimal parser, upgrade when planner exposes a resolver).
- bit family: `types/structured.blood` already has BIT cast/bit helpers (`duck_bits_name`, bitstring fits checks); add `get_bit`/`set_bit`/`bit_count`/`bit_position`/`xor`/`bitstring`/`bitstring_byte_comparable` over Value.Bit.
- Size estimate: **S** (~1 day bit) + **M** (conditional/TYPE machinery, partly deferred).

## 10. Cross-lane dependencies (explicit flags)

1. Lambdas (parser + planner + exec lambda frames) — blocks `apply`, `filter`, `reduce`, `list_transform`, `list_filter`, `list_apply`, `list_where`, `array_apply`, `array_transform`, `array_filter`, `array_where`, `array_reduce`, `list_reduce`, `aggregate` (HOF form), `invoke` (P2/W0 foundation, per plan §P4).
2. Session timezone honoring in eval (`SET TimeZone`) — blocks `timezone(TIMESTAMPTZ)` seconds-offset overload, `timezone_hour`/`timezone_minute`, display of `now()`/`get_current_time()`/`make_timestamptz()` (P8 settings; tzdata already bundled).
3. `scalar_return_type_lit` literal-dependent return types — `datetrunc`/`datepart` return-type refinement (2.0 returns TIMESTAMP, keeps TIMESTAMPTZ) has no wave hook (README-waves.md §Limits); core-owner change.
4. Table-returning macros — `generate_subscripts` (and `unpivot_list` if used as table) need table-macro expansion in the planner table-function binder (P2/P7).
5. `row()` returning TUPLE — parser/bind_expr core change (currently binds unnamed struct); `Tuple` LogicalType exists in types.
6. Aggregate-state API (`to_aggregate_state`/`combine`/`finalize`) — needs an AGGREGATE_STATE value producer; belongs with W6 aggregates / P3 aggregate-state contract (README-waves.md: aggregates are not wave-split).
7. Enum type binding for `enum_code`/`enum_range_boundary` — needs enum creation (`CREATE TYPE ... AS ENUM`) and enum values through the binder (P2 catalog).
8. `vector_type` — meaningful only after P3 execution vectors (CONSTANT/FLAT vector kinds).
9. Window/aggregate name-dispatch for `list_aggregate`/`list_aggr` — reads AggKind table in aggregate.blood (same namespace, no lane conflict, but changes shared dispatch helper `agg_kind_for` semantics if generalized — coordinate).
10. `constant_or_null` constant-expression detection and `alias` expression-text capture — binder-side metadata not available to wave files (core owner).
11. Prereqs outside waves: P1 TIMETZ (`TIME WITH TIME ZONE` values, `timetz_byte_comparable`), NS timestamp display round-trip (`make_timestamp_ns` ↔ `epoch_ns` golden), fixed-ARRAY type binding in binder (`INTEGER[3]` casts) — binder support for `CAST(list AS T[N])` must exist before W4 vector math binds.

## 11. Unverified / open items

- - `remap_struct` — no binding call shape found in probes (mapping/defaults STRUCT-vs-MAP confusion); need an oracle-verified working example before building.
- - `to_aggregate_state` / `combine` / `finalize` — no binding call found from the SQL surface; semantics deferred to aggregate-state contract lane.
- - `replace_type` — binds but probes show input unchanged; effect semantics unverified.
- - `cast_to_type` — only the `('VARCHAR')` string-arg shape produced a result; TYPE-value second arg errors; exact contract unverified.
- - `bitstring_byte_comparable` — 2.0-new, golden value shape not captured (only overloads).
- - `vector_type` — single probe (`CONSTANT_VECTOR`); full value set depends on P3.
- - `equi_width_bins` 3-arg forms fail to bind with literal args; only 4-arg DOUBLE form golden-ed.
- - `time_bucket` 5-arg TIMESTAMPTZ origin+TZ form does not bind; the probed TZ forms are 3-arg `(interval, TIMESTAMPTZ, 'UTC')` and 4-arg `(interval, TIMESTAMPTZ, interval, TIMESTAMPTZ origin)`.
- - `days_in_month`/`ago` goldens captured; `ago` nondeterministic (parity tests shape-only).
- - Audit §2.5 header says 56 date_time names but the complete list has 55; confirm no 56th name was dropped.
- - Zero-arg session functions: typeof goldens captured; value-level parity must be shape-only (nondeterministic).
- - Hostile-input fuzzing (NULL/empty/negative/OOB matrices of §1.2 and §2) is the builders' responsibility to re-run under `tests/robustness.py` — this doc provides the cases, not the harness wiring.
