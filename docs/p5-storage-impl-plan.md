# P5 implementation plan: `.duckdb` v2 storage (DuckDB 2.0.1 format) in Blood

Scope: read (then write) the single-file `.duckdb` **v2.0.0 storage format** (main-header
marker **999**, DB-header storage version **69**) written by DuckDB 2.0.1. This is the
concrete slice plan for P5; the format spec itself lives in
`docs/duckdb-v2-format.md` (v2.0.1 tag `8d78114e90a53823803660bf821f6073ac87da8c`) and the
current-state gap analysis in `docs/audits/duckdb-2.0-missing-engine.md` §4. No code is
changed by this document.

Evidence classes used below:

- **SPEC** — from `docs/duckdb-v2-format.md` / DuckDB v2.0.1 source (source-read).
- **PROBE** — re-verified or newly established on 2026-12-24 with a fresh scratch parser
  (`~/.hermes/cache/scratch/p5/v2insp.py`, not committed) against
  `tests/fixtures/v20/duckdb2_v2.duckdb` and **15 newly generated probe DBs** in `/tmp`
  (ephemeral; regeneration recipes in §3.0). Oracle:
  `/home/garrett/.venvs/duckdb-2.0/bin/python`, `duckdb.__version__ == '2.0.1'`.
- **UNVERIFIED** — no fixture/probe proof; collected in §6.

Status today (audit §4.1): `storage/duckdb_format.blood` + `storage/duckdb_reader.blood`
implement a **v1** reader (header 64/67/68, compat 1..7). `dck_open` checks magic and
encryption flag but **not the version number** — a 999 file currently falls into the v1
parser and fails deep in catalog decode. Reader supports Uncompressed/Constant segments
and flat types only; no deletes, no writer, no WAL.

---

## 1. v2 deltas vs the implemented v1 reader

Everything not listed here is unchanged from v1 (file layout, 3×4 KiB headers, block
geometry `BLOCK_START = 12288`, metadata slot chains, wire primitives LEB128/u16-field-id
with `0xFFFF` terminators, default-omission).

| # | Area | v1 (implemented) | v2 (target) | Where it bites |
|---:|---|---|---|---|
| 1 | Version identity | main header 64..68; DB-header field 7 = serialization int 1..7 | main header **999**; DB-header field 7 = **69** (raw `StorageVersion`). Reader must accept 999+69, keep 64..68 on the v1 path, reject >69/0/unknown | `dck_open` has no version check today — first change in S1 |
| 2 | Checksums | never verified | seed-5381 xor-multiply checksum over every header and block payload must be ported (formula in §2.1) | S1; also needed by the writer and WAL |
| 3 | `CreateInfo` common fields | 101 catalog + 102 schema plain strings | **101/102 removed**; qualification moved to **111 `QualifiedName`** (object, field 100 = list of identifiers); **105 on_conflict** always written; 106 sql; 107 comment `Value`; 108 tags map; **109 dependencies** (always written in v2 — v1 compat-1 omitted it); 110 extension name | S2. The v1 catalog parser misreads a v2 entry at field 101 |
| 4 | Table entry tail | fields up to 102 | adds **103 index_pointers** (list, may be non-empty), **104 index_storage_infos** (list of `IndexStorageInfo`), **105 next_row_id** (row-id gaps are legal) | S2 |
| 5 | Catalog entry set | tables (+minimal view) | order is schema → TYPE → SEQUENCE → tables → VIEWs → macros → INDEX entries; new subtypes: sequence 200..207 (207 `last_value` optional, v2-only), type 200/201 (`LogicalType` with `LogicalTypeInfo`), index 200..209 + `IndexStorageInfo`, view 200/201/202/203(query)/204/206/207 | S2 |
| 6 | Table statistics | legacy string stats fields 200..204; HLL v1 | **string stats v2**: fields 204 max_string_length (optional), 205 min_max data-ptr (12B min slot + 12B max slot), 206 packed_field bitfield, 207 total_string_length (optional); **HLL_V2** (type=2, 64-byte registers); `table_sample` (101) must be parsed/skipped to reach the row-group count | S3. Fixture `name` column: packed=10927 (0x2AAF), min `alpha` max `gamma`, total 14 (**PROBE**) |
| 7 | RowGroup | fields 100..103 (+104/105 legacy) | v2 always writes **104 has_metadata_blocks**, 105 legacy mirrors, **106 has_per_column_metadata_blocks = true**, **107 per_column_metadata_blocks** = packed `PerColumnMetadataBlock` list (bit63 = column-index marker, low 63 bits = packed block\|slot<<56 of the column's extra metadata slot) | S3. Present only when a column's metadata stream crosses a slot boundary (**PROBE** §3.2) |
| 8 | DataPointer | 100 row_start … 105 segment_state | **100 deleted** (never written in v2), row_start recomputed cumulatively from tuple_count; **106 byte_size** optional (new; 0/absent = legacy segment) | S3 |
| 9 | Deletes | field 103 rejected | `delete_pointers` (field 103, list of MetaBlockPointer) opens a `RowVersionManager` raw stream: `u64 chunk_count`, per chunk `u64 vector_index`, `u8 ChunkInfoType` (0 CONSTANT whole-vector, 1 VECTOR partial + mask, 2 EMPTY), mask tag 0 = 256-byte bitmask / tag 1,2 = `u32 count` + `u16` index list; **bit semantics: tag-1 indices are the deleted rows** (**PROBE** §3.4). One logical stream; the field's multiple pointers are the chain's slots | S3/S5 |
| 10 | WAL / MVCC | none | checkpointed files persist committed rows + committed delete masks only; uncommitted state lives in `PATH.wal` (framing + v2 entry shapes in §3.5). A clean 2.0.1 close always checkpoints (**PROBE**), so WAL-only files come from crashes | S6 |
| 11 | Encryption | rejected by flag | same flag; encrypted = 40-byte block headers + WAL version 3 — out of scope, reject cleanly | S1 gate |

Types: `LogicalType` = {100 id, 101 optional `LogicalTypeInfo`} with DECIMAL width/scale at
info fields 200/201 and ENUM at 200 count / 201 values list — wire-compatible with the v1
`ExtraTypeInfo` shapes the reader already handles; new LogicalTypeIds (BIGNUM 39, BIT 36,
GEOMETRY 60, VARIANT 109, TUPLE 110, TIMESTAMP_NS 20/33, TIME_NS/TZ 34/35…) must map or
fail with named `NotImplemented` (P1 dependency for the full matrix).

---

## 2. Fixture walkthrough — `tests/fixtures/v20/duckdb2_v2.duckdb`

Fully re-parsed on 2026-12-24 with the scratch parser; every fact below marked **PROBE**
reproduces from bytes (the spec's §5 walkthrough is confirmed, plus new checks).

### 2.1 Checksums (PROBE)

All five header/block checksums recompute exactly with the v2.0.1 source algorithm
(`src/common/checksum.cpp`: `result = 5381; result ^= w * 0xbf58476d1ce4e5b9` per LE u64
word; remainder via Murmur2-64 `M=0xc6a4a7935bd1e995, SEED=0xe17a1465, R=47`, `h = SEED ^
(len*M)` … then `result ^= h`):

- main header @0x0000: `0x6d230952218d15f6` ✓ (over bytes [8,4096))
- DB header 1 @0x1000 `0x8fc3a601f2df5913` ✓, copy 2 @0x2000 `0x412b6fb6d7f277d8` ✓
- block 0 @12288 `0x921edd9b5d51724b` ✓, block 1 @28672 `0x4b7ab69f2e57eb69` ✓
  (each over the block payload `[start+8, start+alloc)`)

### 2.2 Headers (PROBE)

Main: magic `DUCK`@8, version **999**@0x0c, flags 0, `v2.0.1`@0x34, `8d78114e90`@0x54,
db_identifier `9b8ddd4be6b1093d2e782199661f76bb`@0x7c, encryption fields zero.
DB copy 1 (active, iteration 1): meta_block 0x0 (block 0 slot 0), free_list
`0x0700000000000000` (block 0 slot 7), block_count 2, alloc **16384**, vector_size 2048,
compat **69**. Copy 2 stale (iteration 0, meta/free −1). metadata_block_size = 248 =
Align8((16384−8)/64).

### 2.3 Catalog (PROBE)

Root stream = slot 0 → 1 → 6 (720 logical bytes), starts file 12304. Entries in order:

1. **SCHEMA** `main` — qname `["main",""]` (trailing empty identifier confirmed).
2. **SEQUENCE** `item_seq` — increment 2, min 1, max 9223372036854775807, start 10,
   field 207 `last_value` **absent**; qname `["fx","main","item_seq"]`.
3. **TABLE** `items` — dependency list = one entry `{entry:{type 2 SCHEMA, name "main"},
   catalog "fx"}`; qname `["fx","main","items"]`; columns id INTEGER(13), name VARCHAR(25),
   price DECIMAL(21, info width 10 scale 2); entry tail: table_pointer `{block 0 slot 3,
   offset 110}` (file 13150), total_rows 3, index_pointers [], index_storage_infos [],
   next_row_id 3.
4. **VIEW** `items_v` — sql `CREATE VIEW items_v AS SELECT id, name FROM items WHERE
   id <= 2;`; 202 types [INTEGER, VARCHAR]; 203 query payload (logical 420..590) left
   opaque; 204 names `["id","name"]`.

### 2.4 Table data (PROBE)

Table stream 13150→13706 (slots 3→4→5, 618 bytes): TableStatistics = 3 ColumnStatistics
(id: min 1 max 3; name: v2 string stats packed 10927, min_max `alpha`/`gamma` 12-byte
slots, total_len 14; price: has_null, min 1234 max 5678; all with distinct
`{3,3,HLL type 2 len 64}` — price distinct_count 2), then `table_sample` present
(RESERVOIR_SAMPLE, sample_count 2048, min_weight_threshold 0.0), then **raw LE u64
row_group_count @ file 13595 = 1**, then one RowGroup @13603: row_start 0, tuple_count 3,
data_pointers `[slot2+8, slot2+113, slot2+237]`, delete_pointers **[]**,
has_metadata_blocks true, extra_metadata_blocks `[0x0300000000000000]`,
has_per_column true, per_column `[0x8000000000000002 (marker col 2), 0x0300000000000000]`.

Per-column PCD streams (logical slot 2/3):

| col | main segment | validity |
|---|---|---|
| id | comp 1 UNCOMPRESSED, block 1 off 0, 3 rows, byte_size 12 | comp 2 CONSTANT, block −1, byte_size 256 |
| name | comp 15 DICT_FSST, block 1 off 16, byte_size 56 (mode 0, dict `alphabetagamma`, widths 3/2) | comp 2 CONSTANT, byte_size 0 |
| price | comp 3 RLE, block 1 off 72, byte_size 28 (rle_count_offset 24, values [1234,5678], counts [1,2]) | comp 1 UNCOMPRESSED, block 1 off 104, byte_size 256, mask word `fb ff …` (row 2 NULL) |

Data block 1 payload @28680 decodes to `[1,'alpha',12.34], [2,'beta',56.78],
[3,'gamma',NULL]` — matches the fixture MANIFEST and the 2.0.1 oracle (SPEC §5.3).

Free list (slot 7 @14032): 0 free blocks; multi-use block 1 usage 4; metadata block 0
free-slot mask `0xffffffffffffff00` (slots 8..63 free).

---

## 3. Probe evidence: minimal v2 DBs per feature (2.0.1 oracle)

### 3.0 Generation recipes

All probes: `ATTACH '<path>' AS fx (BLOCK_SIZE 16384); USE fx; <statements>;
CHECKPOINT` (unless noted) via the 2.0.1 python oracle. Scripts (scratch, not committed):
`~/.hermes/cache/scratch/p5/{gen.py,v2insp.py}`; DBs in `/tmp/p5probe/`. Recipes:

| probe | statements |
|---|---|
| no_deletes | `CREATE TABLE items(id INTEGER, name VARCHAR, price DECIMAL(10,2)); INSERT 3 rows` |
| deletes_ckpt | 10 rows `'row'||i`; `DELETE FROM t WHERE a % 2 = 0` |
| deletes_multi | 5000 BIGINT rows; `DELETE WHERE a < 2048`; `DELETE WHERE a >= 4900` |
| with_index | 100 rows; `CREATE INDEX idx_a ON t(a)` |
| seq_view_enum | `CREATE SEQUENCE item_seq START 10 INCREMENT 2`; `nextval` ×2; `CREATE TYPE mood AS ENUM('happy','sad','meh')`; table with `m mood` 3 rows (one NULL); `CREATE VIEW tv AS SELECT a FROM t WHERE a <= 2` |
| two_rowgroups | 150000 BIGINT/VARCHAR rows (default row-group size 122880) |
| comp_{rle,bitpacking,alp,zstd,dictionary,fsst} | `SET force_compression='<x>'` before ATTACH; 10000 rows |
| wal_only2 | create/insert/delete/update/insert, then `os._exit(0)` (no checkpoint — a clean `close()` always checkpoints, probed) |
| overflow_strings | 50 VARCHAR rows of length 401–402 |

Every probe: main+DB-header checksums and **all block checksums verify** with the §2.1
algorithm (e.g. two_rowgroups: 78/78 blocks OK). Header shape identical to the fixture
(999 / 69 / alloc 16384 / mbs 248) except where noted.

### 3.1 Deletes + checkpoint (PROBE)

- `deletes_ckpt`: RowGroup field 103 = `[(slot 1, off 0)]`; stream = `chunk_count=1`,
  `{vector_index 0, ChunkInfoType 1 VECTOR_INFO, start 0, mask tag 1, u32 count 5,
  u16 indices [0,2,4,6,8]}` — exactly the rows the oracle deleted (`a % 2 = 0` over
  a=0..9). **Tag 1 indices are the deleted row ids within the vector.**
- `deletes_multi`: field 103 = **two** packed pointers `[slot 2, slot 3]` — one chained
  logical stream (slot 2's next pointer = slot 3), not two streams. Contents:
  `chunk_count=2`; chunk 1 `{vector 0, CONSTANT_INFO, start 0}` (rows 0..2047);
  chunk 2 `{vector 2, VECTOR_INFO, start 4096, tag 1, count 100, indices 804..903}`
  → absolute rows 4900..4999. Oracle: 2852 rows remain, min 2048 max 4899 ✓.
- Reader rule: parse **one** stream from the first pointer (following slot links);
  the remaining pointers must equal the chain's continuation slots.
- No insert transaction ids anywhere; all on-disk deletes are committed (SPEC §4.1).

### 3.2 Index (PROBE)

- Catalog gains an **INDEX entry** (type 4, after the table): `CreateIndexInfo` fields
  200 name `idx_a`, 201 table `t`, 203 constraint_type 0, 204 parsed_expressions
  (1 element: present byte, then `{100 class=4 COLUMN_REF, 101 ExpressionType=331,
  200 column_names ["a"]}`), 207 column_ids `[0]`, 209 index_type_name `"ART"`.
- The **table** entry's field 104 `index_storage_infos` = one
  `{100 name "idx_a", 101 root = 0x0100000000000000 (block 1 slot 0), 102 allocators =
  9 × FixedSizeAllocatorInfo (segment sizes 16, 48, 40, 152, 648, 2056, 8, 16, 40; e.g.
  {segment_size 16, buffer_ids [0], block_pointers [(2,0)], segment_counts [1],
  allocation_sizes [144], buffers_with_free_space [0]}, …), 103 options =
  map<string,Value> {storage_version: UBIGINT 69, v1_0_0_storage: BOOLEAN false}}`.
- Feasible read-only at the metadata level (skip the ART structure itself); file grew
  45 056 → 61 440 (one extra data block for ART nodes).

### 3.3 Sequence / enum / view (PROBE)

- `seq_view_enum`: after two `nextval`, the persisted sequence is `{usage_count 2,
  increment 2, min 1, max i64max, start_value 14, cycle false, field 207 last_value
  **present** = 12}` — i.e. v2 persists `start_value` advanced by usage
  (10 + 2·2 = 14) **and** an explicit `last_value` (inferred semantics; see §6).
- ENUM: catalog **TYPE entry** (type 8) `{200 name "mood", 201 LogicalType
  {id 104, info {kind 6 ENUM, values_count 3, values ["happy","sad","meh"]}}}`; the
  table column serializes tid 104 with no type_info (reference by name via catalog);
  segment = UNCOMPRESSED 1 byte/row (byte_size 3), stats unsigned min 0 max 1; NULL row
  via validity. Enum ordinal → label resolution needs the TYPE entry.
- VIEW `tv` (single column): 202 types [INTEGER], 203 query payload opaque (skipped),
  204 names `["a"]`, sql preserved at field 106.

### 3.4 Row groups / large tables (PROBE)

`two_rowgroups` (150000 rows, file 1 290 240 B, 78 blocks):
catalog root moved to **block 77** (meta_block `0x4d`), free list block 27 slot 77.
`row_group_count = 2` (raw LE u64 @ file 1279784); RG1 `{row_start 0, tuple_count
122880}`, RG2 `{row_start 122880, tuple_count 27120}`. Per-column metadata blocks appear
whenever a column's PCD stream crosses a slot: RG1 col0 `per_column` = 19 entries
(marker `0x8000000000000000` + 17 slot pointers + …). Segment sizing observed:
BIGINT UNCOMPRESSED segments hold **2047 rows** each (=(16384−8)/8; 60 + 14 segments);
VARCHAR **DICT_FSST** segments hold up to ~43 552 rows (3 + 1 segments). Multi-use block
76 (usage 3) shared by column streams.

### 3.5 Compression / segment codecs (PROBE, 10000 rows each)

| probe (`SET force_compression=…`) | observed segments (DataPointer comp ids) |
|---|---|
| rle | INTEGER → **3 RLE**, 1 segment, byte_size 618 |
| bitpacking | SMALLINT → **6 BITPACKING**, 1 segment, byte_size 12 580 |
| alp | DOUBLE → **10 ALP**, 5 segments × 2048 rows, byte_size 13 096 each |
| zstd | VARCHAR → **12 ZSTD** with non-empty `segment_state` (field 105; not walked — §6); BIGINT stayed UNCOMPRESSED (comp 1) |
| dictionary | **no DICTIONARY segments**: INT and VARCHAR both UNCOMPRESSED (comp 1) — force value accepted but not applied (dictionary deprecated in 2.0; §6) |
| fsst | **no FSST segments**: both VARCHAR UNCOMPRESSED (comp 1) — same caveat (§6) |
| *(no force)* | `chimp` → parser error `Attempted to force a deprecated compression type (Chimp)` — codec removed in 2.0.1 |
| *(default)* | VARCHAR is always **15 DICT_FSST** (fixture, no_deletes, deletes_ckpt, with_index, two_rowgroups, overflow_strings, wal_only); integers default UNCOMPRESSED; tiny columns go CONSTANT |

`overflow_strings` (50 rows × ~402 chars): single DICT_FSST segment, byte_size 2736 —
long strings live in the DICT_FSST overflow path, no separate `segment_state`.

### 3.6 WAL (PROBE — `wal_only2`, crash before checkpoint)

- DB file is **12 288 bytes = the three headers only**: both DB header copies
  `{iteration 0, meta_block −1, free_list −1, block_count 0, compat 69}`. A file-only
  reader has literally nothing to read; **WAL replay is mandatory** for any
  non-checkpointed database. Oracle replays it to `[(2,'deux'),(3,'tres')]`.
- `PATH.wal` (715 B) layout, all **PROBE**:
  - Header (37 bytes, not checksummed, plain serializer object): field 100 =
    98 (`WAL_VERSION`), 101 = 2 (plain; 3 = encrypted), **102 `db_identifier` = list of
    16 u8 values written as LEB128 varints** (values ≥ 0x80 take 2 bytes — verified byte
    for byte against the main header's 16-byte identifier), 103 `checkpoint_iteration` = 0.
  - Entries: `u64 size` + `u64 checksum` + payload; payload = object with field 100
    `WALType` varint then entry fields. Observed sequence for
    create/insert/delete/update/insert:
    `CREATE_TABLE(1) sz110 ✓ck, WAL_FLUSH(100) sz5 ✗ck, USE_TABLE(25) sz19 ✓ck,
    INSERT_TUPLE(26) sz72 ✓ck, FLUSH, USE_TABLE, DELETE_TUPLE(27) sz39 ✗ck, FLUSH,
    USE_TABLE, UPDATE_TUPLE(28) sz70 ✓ck, FLUSH, USE_TABLE, INSERT_TUPLE sz62 ✓ck, FLUSH`.
  - **Checksum anomalies**: every `WAL_FLUSH` entry stores the same checksum
    `0x5e3ded2f727dfee7` and the `DELETE_TUPLE` entry stores `0x7df2fd1fcf28309b`; neither
    equals `Checksum(payload)` computed with the §2.1 algorithm (all other entries
    verify). Cause unresolved (§6) — the WAL slice must not hard-fail on these until
    explained.
  - 2.0.1 writes an `WAL_FLUSH` (type 100) entry after every statement entry and a
    `USE_TABLE` (25) entry after each flush — a v2 reader/replayer must expect and skip
    both. `WALCheckpoint` (99) carries field 101 meta_block (SPEC); recovery compares it
    with the DB header's meta_block.

---

## 4. Read-only feasible vs writer/WAL-required

| Capability | Read-only (S1–S4) | Needs writer (S5) | Needs WAL/replay (S6) |
|---|---|---|---|
| Checkpointed DB: catalog + flat table data (Uncompressed/Constant/RLE/DICT_FSST-mode0 + validity) | yes — proven on fixture + probes | | |
| Committed deletes (checkpointed masks) | yes — deletes_ckpt / deletes_multi decode to oracle rows | | |
| Indexes | metadata only (entry + `IndexStorageInfo`; ART blocks opaque; index not usable for lookup, scan instead) | creating indexes | |
| Sequences (incl. `last_value`), views (name/sql/types/names; query AST opaque), enums, multiple schemas | yes | | |
| Multiple row groups / big tables / slot-crossing metadata | yes — two_rowgroups parses fully | | |
| ZSTD / BitPacking / ALP segments; DICT_FSST overflow strings | yes (ZSTD needs a segment_state skip/decode; ALP/BitPacking layouts from v1 spec) | | |
| Database **not** checkpointed (crashed or mid-session 2.0.1 file) | **no** — file has no blocks/catalog | | yes (proven: wal_only2) |
| Creating / modifying v2 files, `CHECKPOINT`, delete-mask writing | | yes | |
| Encryption (flags[0]&1, 40-byte block headers, WAL v3) | reject cleanly | reject | reject |
| VARIANT / GEOMETRY columns (PCD field 99 `extra_data`), nested LIST/STRUCT/ARRAY children (field 102) | reject with named error until P1 | | |

Practical consequence: any DuckDB 2.0.1 database that was closed cleanly is readable
read-only after S1–S4. WAL-only files need S6 even to be *read*.

---

## 5. Phased Blood implementation slices

Existing baseline: `storage/duckdb_format.blood` (618 LOC: primitives, slot chains,
catalog skeleton), `storage/duckdb_reader.blood` (1049 LOC: stats skip, row groups,
Uncompressed/Constant decode, `duckdb_list_tables` / `duckdb_table_schema` /
`read_duckdb`). Conventions to keep: `bd.types.DbError` (`.Conversion`, `.InvalidInput`,
`.NotImplemented`, `.Io`), `std.bytes` LE loaders, whole-file read via `std.sys.Fs`,
`dck_`-prefixed private fns. New v2 code goes into new `duckdb_v2_*.blood` files; the only
touch points in existing files are the version gate + dispatch in
`storage/duckdb_format.blood` (`dck_open`) and test registration in
`storage/duckdb_tests.blood`.

### S1 — v2 identity, checksums, header + slot reader
`storage/duckdb_v2_format.blood` — new, ~250–350 LOC (plus ~30 LOC gate patch in
`duckdb_format.blood`).

- Port `Checksum` (word xor-multiply + Murmur2 remainder) once, shared later by writer/WAL.
- `dck2_open`: accept main 999 + DB field 69; reject >69, 0, unknown, encrypted
  (flags[0]&1) with named errors; active header = higher iteration (tie → copy 2);
  `metadata_block_size = Align8((alloc−8)/64)`; alloc sanity: power of two in
  [16384, 262144], vector_size 2048.
- MetaBlockPointer / BlockPointer / slot-chain stream reader (logical stream materialized
  over slot links, offset handling `max(offset, 8)` for first slot).
- Dispatch: `dck_open` routes 999→v2 path, 64..68→existing v1 path, else error.
- **Gate (per-slice, all slices):** fixture header parses; all 5 checksums verify;
  v1 test suite stays green; malformed/truncated traps return clean `DbError` — bad magic,
  corrupt main/DB checksum, version >69, file shorter than 12288 + block_count·alloc,
  alloc not power-of-two/16 KiB, truncation mid-block.

### S2 — v2 catalog
`storage/duckdb_v2_catalog.blood` — new, ~450–650 LOC.

- Catalog root walk (field 100 list + per-entry fields 99/100/101–105).
- `CreateInfo` common fields 100,103–111 incl. `Value` (107), tags map (108),
  dependency list (109), `QualifiedName` (111); **error on legacy 101/102**.
- Subtypes: table (200/201 ColumnList with LogicalType+LogicalTypeInfo DECIMAL/ENUM),
  sequence (200..207 incl. optional 207), view (200/201/202/204, skip 203 opaque),
  type (200/201), index (200/201/203/204 ColumnRef-only/207/209; `IndexStorageInfo`
  100–103 with `FixedSizeAllocatorInfo`), schema (100/105/111).
- **Gate:** fixture + seq_view_enum + with_index probes: entry names/types/order,
  column (name,tid,width,scale) tuples, sequence options incl. `last_value=12`,
  enum values, index info (root, 9 allocators, options) all equal the recorded probe
  values; unknown catalog_type or unknown subtype field → `NotImplemented` naming the
  field id; entry truncated mid-object → clean error, no panic.

### S3 — table metadata, row groups, deletes
`storage/duckdb_v2_tabledata.blood` — new, ~500–700 LOC.

- TableStatistics skipper: ColumnStatistics → BaseStatistics (numeric min/max objects,
  **v2 string stats 204/205/206/207** with packed_field bit unpack, legacy 200..204
  fallback for pre-2.0 files), DistinctStatistics + HLL v1/v2, `table_sample`
  (BaseReservoirSampling + BlockingSample) skipped.
- Raw u64 `row_group_count` (straddles slots), RowGroup fields 100–107, per-column
  metadata-block resolution (bit63 marker; treat entries as `MetaBlockPointer`).
- PCD/DataPointer 100(skip)–106; `byte_size` recorded as hint only (fixture Constant
  validity uses 0 and 256 — §6).
- RowVersionManager delete streams: chunk list, ChunkInfoType 0/1/2, mask tags
  0 (bitmask, bit=deleted) / 1,2 (index lists; **tag 1 = deleted indices**), applied as
  row filter; multi-pointer streams parsed once via the chain.
- **Gate:** fixture rows == MANIFEST expected output; deletes_ckpt → rows 1,3,5,7,9;
  deletes_multi → 2852 rows min 2048 max 4899; two_rowgroups → 150000 rows with correct
  row_start reconstruction; delete mask claiming rows past tuple_count → clean error.

### S4 — segment codecs
`storage/duckdb_v2_codecs.blood` — new, ~500–900 LOC.

- RLE (3) — required by the fixture itself (`rle_count_offset` layout, u16 counts).
- DICT_FSST (15) mode 0 (DICTIONARY) first — required by every probe with VARCHAR;
  modes 1/2 need an FSST decoder: port decision required before S4 lands fully
  (bundle DuckDB's fsst decoder or reject modes 1/2 with `NotImplemented`).
- Validity: Empty (14), Constant (2), Uncompressed bitset (ignore bits past tuple_count);
  reject Roaring (13) by name.
- Uncompressed VARCHAR dictionary incl. overflow chains (reuse v1 `dck_read_overflow_string`).
- Follow-ups in the same file: BitPacking (6, group size 32), Dictionary (4), FSST (7),
  ZSTD (12 + segment_state skip), ALP/ALPRD, Chimp/Patas (2.0 writes Patas, not Chimp).
- **Gate:** every comp_* and overflow_strings probe decodes to the oracle rows
  (comp_rle min0/max100 n10000; comp_bitpacking min0/max999; comp_alp 0.0/14998.5;
  comp_zstd b∈{z0..z4}; overflow length 401–402 ×50); unsupported codec/type returns
  `NotImplemented` with the codec name — never a misparse.

### S5 — v2 writer
`storage/duckdb_v2_writer.blood` — new, ~800–1200 LOC.

- File creation: MainHeader (999, flags 0, random 16-byte db_identifier, zero
  encryption fields), both DB headers (iteration 0, meta/free −1, compat 69), checksums.
- Checkpoint writer: metadata slot allocator, catalog serializer (same shapes S2 parses;
  entries in GetCatalogEntries order), per-table TableStatistics (emit v2 string stats or
  omit distinct — verify DuckDB accepts absent HLL), RowGroup with per-column metadata
  blocks, PCD/DataPointers with `byte_size` set and no field 100, free-list stream,
  alternating DB-header writes with iteration++.
- First writer matrix: all fixed columns Uncompressed + validity Constant/Uncompressed,
  VARCHAR DICT_FSST mode 0 or Uncompressed dictionary, optional RLE; create/append only
  (update/delete = full rewrite or reject).
- **Gate:** DuckDB 2.0.1 opens Blood-written file `read_only=True`, lists table/view/
  sequence, returns expected rows and `pragma_storage_info`; Blood re-reads its own file;
  truncated/corrupted Blood file rejected by both Blood and the oracle.

### S6 — WAL read/replay
`storage/duckdb_v2_wal.blood` — new, ~400–700 LOC.

- Header parse (fields 100–103, varint db_identifier), entry framing (size+checksum),
  entry decode for: CREATE/DROP TABLE·SCHEMA·VIEW·SEQUENCE·TYPE, SEQUENCE_VALUE,
  INSERT_TUPLE / DELETE_TUPLE / UPDATE_TUPLE (DataChunk shapes — decode from probe
  fixtures, §6), ROW_GROUP_DATA, USE_TABLE (skip), WAL_FLUSH (skip),
  WAL_CHECKPOINT (compare meta_block with DB header), ALTER_INFO (reject initially).
- Replay into the S2/S3 in-memory structures; `.wal.checkpoint` swap semantics.
- **Gate:** wal_only2 (715 B WAL) replays to oracle rows `[(2,'deux'),(3,'tres')]`;
  generated crash fixtures for insert/delete/update sequences replay identically to the
  oracle; torn/short final entry → stop at last valid entry, clean error.

### Sizing summary
Reader S1–S4 ≈ 1700–2600 LOC (1.5–2 weeks); writer S5 ≈ 800–1200 LOC (1–1.5 weeks);
WAL S6 ≈ 400–700 LOC (3–5 days) plus a transaction/visibility layer only if uncommitted
MVCC state must be *reproduced* (not needed for read-only replay of committed WAL state).

---

## 6. Unverified / open items

1. **WAL checksum anomalies** — `WAL_FLUSH` and `DELETE_TUPLE` entries in the probe store
   checksums that `Checksum(payload)` does not reproduce (constant `0x5e3ded2f727dfee7`
   for all flush entries). Hypotheses (dirty buffer, padding, different checksum input)
   untested; source path `write_ahead_log.cpp` `ChecksumWriter::Flush` looks like it
   checksums exactly the payload — discrepancy unresolved. S6 must investigate before
   enforcing checksum validation.
2. **WAL DML payload shapes** — `INSERT/DELETE/UPDATE_TUPLE` `DataChunk` field layout
   (fields 100/101/102 observed, vector payload only partially decoded) and
   `ROW_GROUP_DATA` are source/probe-partial; more generated WAL fixtures needed before
   coding replay.
3. **`force_compression='dictionary'` / `'fsst'` produced UNCOMPRESSED segments** in the
   probes (2.0.1 accepted the setting; no DICTIONARY/FSST segment ids appeared). Whether
   these codecs are reachable at all in 2.0.1 (deprecated like Chimp?) is
   uncharacterized; the reader should still implement ids 4/7 defensively.
4. **Sequence persistence semantics** — `start_value` serialized as 14 (= start 10 +
   usage 2 · increment 2) with `last_value` 12; exact nextval reconstruction rule needs a
   source check (`SequenceCatalogEntry::Serialize`) before the reader exposes sequence
   state.
5. **View query AST (field 203)** — located and skipped as opaque in every fixture; the
   v2 `SelectStatement`/`ParsedExpression` encoding (new `Literal` field, `ExpressionType`
   at field 101, class ids: COLUMN_REF = 4 / type 331 observed inside index expressions)
   is only partially mapped. Round-tripping view SQL needs the P2 expression serializer.
6. **ZSTD `segment_state` (DataPointer field 105)** — present on ZSTD VARCHAR segments in
   the probe; contents not walked. Needed before ZSTD segments decode.
7. **ART index internals** — only the `IndexStorageInfo`/`FixedSizeAllocatorInfo`
   metadata is verified; the ART node blocks (root `0x0100000000000000`, block 2) were
   never decoded, and legacy field-101 `root_block_pointer` on INDEX entries is
   source-only.
8. **Non-default block sizes** — all probes use `BLOCK_SIZE 16384`
   (`metadata_block_size` 248). The default 256 KiB layout (mbs 4088) follows the same
   formula but is not physically probed.
9. **Encryption** — never exercised (unencrypted probes only); 40-byte block headers,
   canary/IV/tag layout and WAL version 3 framing are source-read only. Reader rejects
   `flags[0]&1`.
10. **`byte_size` semantics** — fixture Constant-validity segments carry 0 or 256 with no
    visible rule; treat as a hint, validate against `tuple_count`/stats (matches SPEC §8.8).
11. **Writer acceptance by DuckDB 2.0.1** — planned (S5) but not demonstrated; unknown
    oracle-side checks (per-column metadata uniqueness, free-list consistency,
    `VerifyBlocks`) may surface.
12. **Multi-use `usage_count`** — observed (block 1 ×4, block 76 ×3) but its effect on
    reader/writer block accounting is unexercised beyond free-list decoding.
13. **Nested types / VARIANT / GEOMETRY / constraints / comments / generated columns /
    non-`main` schema paths beyond the fixture's two-level qname** — no probe DBs
    generated; PCD fields 99/102 and CreateInfo 202/203/204/205/206 layouts are
    source-read only.
14. **Timestamp/Time sub-unit types (NS/MS/S/TZ), BIT, BIGNUM, UUID, HUGEINT stats
    varint pairs** in v2 segments — unprobed; part of the P1-dependent type matrix.
15. **`USE_TABLE` WAL entries** — purpose (schema tracking?) not confirmed; probed only
    as present-after-flush.
