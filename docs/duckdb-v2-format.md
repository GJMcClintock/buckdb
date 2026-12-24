# DuckDB 2.0.1 `.duckdb` v2 storage format — implementation spec for Blood (P5)

Scope: read/write the single-file `.duckdb` format written by **DuckDB 2.0.1**, i.e. the
v2.0.0 storage format (**storage version 69**, deprecated main-header marker **999**).
Sources: DuckDB source at tag **`v2.0.1`**, commit **`8d78114e90a53823803660bf821f6073ac87da8c`**
(identical to the fixture's source id `8d78114e90`).
Oracle: `/home/garrett/.venvs/duckdb-2.0/bin/python` (`duckdb.__version__ == '2.0.1'`).

Evidence classes used below:

- **SOURCE** — read directly in `duckdb` tag `v2.0.1` at the cited path.
- **PROBE** — derived by parsing `tests/fixtures/v20/duckdb2_v2.duckdb` with a scratch parser
  (`/tmp/v2_inspect.py`, not committed) and/or cross-checked against the 2.0.1 Python oracle.
- **UNVERIFIED** — source-only or assumed; no fixture/probe proof yet. Collected in §8.

References are relative to the DuckDB repository; append them to
`https://github.com/duckdb/duckdb/blob/v2.0.1/`.

Status in this repo: existing `storage/duckdb_format.blood` + `storage/duckdb_reader.blood`
implement the **v1** reader (header 64/67/68, serialization compatibility 1, see
`docs/duckdb-interop.md`). This document is the v2 target for P5; no code or fixture is
changed by it.

---

## 0. Version numbers and the v2 identity (SOURCE + PROBE)

`src/storage/storage_info.cpp`, `src/include/duckdb/storage/storage_info.hpp`:

- `VERSION_NUMBER = 69`, readable range `VERSION_NUMBER_LOWER = 64` ..
  `VERSION_NUMBER_UPPER = 69`.
- `enum class StorageVersion`: `V0_10_2 = 64`, `V1_4_0 = 67`, `V1_5_0 = 68`,
  `V2_0_0 = 69`, `V2_0_1 = 69`, `LATEST = 69`, `DEPRECATED = 999`.
  `DEFAULT_STORAGE_VERSION_INFO = V2_0_0`.
- `SerializationVersionDeprecated` (`V2_0_0 = 8`, `V2_0_1 = 8`) still exists but is
  **deprecated**: serialization gates compare `StorageVersion`, via
  `StorageCompatibility::Compare(v)` = `v <= storage_version`
  (`src/common/storage_compatibility.cpp`). Do not map 2.0 gates to the integer 8.
- `MainHeader::Write` (`src/storage/single_file_block_manager.cpp`): if `version_number >=
  StorageVersion::V2_0_0` (>= 69), it overwrites the value written at offset 12 with
  **999** (`StorageVersion::DEPRECATED`) "from v2.0.0 we write 999". So a v2 file does
  **not** carry 69 in the main header; it carries 999.
- `DatabaseHeader::Write`: for `storage_compatibility >= V2_0_0`, the 7th field (offset
  `base + 56`) is written as the raw **storage version** (`69`), not the old
  serialization number (`1..7`). For older versions it still writes the serialization
  integer (`1..7`).
- `DatabaseHeader::Read` / `SetStorageVersionInDatabaseHeader`: if the main-header
  version is 999 **or** the DB-header field is >= 69, the DB-header value is interpreted
  as a `StorageVersion`; the only accepted v2 value is 69 (switch case `V2_0_0`; `V2_0_1`
  shares enum value 69). Values > 69 or unknown throw. Older files map the DB-header
  field back to `V0_10_2`/`V1_2_0`/`V1_3_0`/`V1_4_0`/`V1_5_0` as in the v1 spec.
- Writing v2 therefore means: main header at `0x000c` = `0x00000000000003e7` (999); both
  DB headers' field 7 = `0x45` (69). Reading accepts main version `64..68` (v1 layout) or
  `999` with DB field `69`.

Fixture confirmation (PROBE): main header bytes at 12 are `e7 03 00 00 00 00 00 00` = 999;
both DB headers have field 7 = `45` = 69; main library string `v2.0.1`, source id
`8d78114e90`; default DB setting is `storage_compatibility_version = 'latest'`.

---

## 1. File header, blocks, allocator, metadata chain, free list

Sources: `src/include/duckdb/storage/storage_info.hpp`,
`src/storage/single_file_block_manager.cpp`, `src/include/duckdb/storage/block.hpp`,
`src/storage/magic_bytes.cpp`, `src/common/checksum.cpp`,
`src/storage/metadata/metadata_manager.cpp`,
`src/storage/metadata/metadata_writer.cpp`,
`src/storage/metadata/metadata_reader.cpp`.

### 1.1 File layout

Unchanged from v1:

```
0x0000  MainHeader page, 4096 bytes (Storage::FILE_HEADER_SIZE)
0x1000  DatabaseHeader copy 1, 4096 bytes (checksum at +0, fields at +8)
0x2000  DatabaseHeader copy 2, 4096 bytes
0x3000  Block 0; BLOCK_START = 3 * 4096 = 12288
        Block b at 12288 + b * block_alloc_size
```

File size in the fixture is `45056 = 12288 + 2 * 16384`; `block_count = 2`.

### 1.2 MainHeader fields (SOURCE + PROBE)

`sizeof(idx_t)=8`; flags are 4 × u64; `MAX_VERSION_SIZE=32`.

| offset | field | v2 value in fixture |
|---:|---|---|
| 0x0000 | checksum u64 of bytes `[8 .. 4096)` | `f6 15 8d 21 52 09 23 6d` |
| 0x0008 | magic `DUCK` (4 bytes) at `MAGIC_BYTE_OFFSET = 8` | `44 55 43 4b` |
| 0x000c | u64 version number (LE; v2 writes **999**) | `e7 03 00 00 00 00 00 00` |
| 0x0014 | u64 flags[4]; `flags[0] & 1` = encrypted database | all 0 |
| 0x0034 | char[32] library version string (`DuckDB::LibraryVersion`) | `v2.0.1` + zeros |
| 0x0054 | char[32] source id (`DuckDB::SourceID`) | `8d78114e90` + zeros |
| 0x0074 | u8[8] encryption metadata (zeros if unencrypted; cipher = byte[2], encryption version = byte[3]) | zeros |
| 0x007c | u8[16] database identifier (random, or encryption salt) | `9b8ddd4be6b1093d2e782199661f76bb` |
| 0x008c | u8[8] encrypted canary (plaintext `"DUCKKEY"`, encrypted if encrypted) | zeros |
| 0x0094 | u8[12] canary IV (GCM nonce) | zeros |
| 0x00a0 | u8[16] canary GCM tag | zeros |
| 0x00b0.. | zero padding to 4096 | zeros |

Notes:
- `MainHeader::Write` does not write a length/version for the encryption fields; all
  fields are always present and zeroed when unencrypted. (The v1 interop doc described
  zeros from `0x8c` onward; v2 source writes IV at `0x94` and tag at `0xa0` too. 1.5.5
  `MainHeader::Write` is the same.)
- The first 8 bytes of every header/block are the checksum; magic is at offset 8, not 0.
  `MainHeader::CheckMagicBytes` compares 4 bytes at offset 8.

### 1.3 DatabaseHeader (SOURCE + PROBE)

Two copies at `0x1000` and `0x2000`. Each page starts with an 8-byte checksum over
`[base+8, base+4096)`; fields start at `base+8`:

| offset from base | field | notes |
|---:|---|---|
| +0 | checksum u64 | over bytes `[base+8, base+4096)` |
| +8 | iteration u64 | incremented on every checkpoint/header write |
| +16 | meta_block idx_t | packed MetaBlockPointer.block_pointer of catalog root |
| +24 | free_list idx_t | packed MetaBlockPointer.block_pointer of free list, or -1 |
| +32 | block_count u64 | number of blocks (`max_block`); blocks at/after this are implicitly free |
| +40 | block_alloc_size u64 | 0 ⇒ default 262144; power of two in 16384..262144 |
| +48 | vector_size u64 | 0 ⇒ default 2048; must equal compiled `STANDARD_VECTOR_SIZE` (2048) |
| +56 | storage_compatibility idx_t | **v2: raw StorageVersion 69**; older: serialization number 1..7 |

- Active copy = copy with the higher `iteration` (`LoadExistingDatabase`: `h1.iteration >
  h2.iteration ? h1 : h2`, ties pick h2). `WriteHeader` writes to the *other* copy and
  increments iteration; it also updates `block_count`, `free_list`, `storage_compatibility`.
- `CreateNewDatabase` writes both copies at iteration 0 and sets `active_header=1` so the
  first checkpoint write lands at `0x1000` (copy 1). Fixture: copy 1 iteration=1,
  meta_block=0, free_list=`0x0700000000000000` (block 0 slot 7), block_count=2,
  block_alloc_size=16384, vector_size=2048, compat=69; copy 2 is stale (iteration 0,
  meta=-1, free=-1, block_count=0, block_alloc=16384, vector=2048, compat=69).
- Checksums in the fixture (all verified with the source algorithm): main header
  `0x6d230952218d15f6`, h1 `0x8fc3a601f2df5913`, h2 `0x412b6fb6d7f277d8`,
  block 0 `0x921edd9b5d51724b`, block 1 `0x4b7ab69f2e57eb69`.

### 1.4 Blocks and checksum

- `DEFAULT_BLOCK_ALLOC_SIZE = 262144`, `MIN_BLOCK_ALLOC_SIZE = 16384`,
  `MAX_BLOCK_ALLOC_SIZE = 262144`, `DEFAULT_BLOCK_HEADER_SIZE = 8` (unencrypted),
  `DEFAULT_ENCRYPTION_BLOCK_HEADER_SIZE = 40`, `FILE_HEADER_SIZE = 4096`,
  `BLOCK_START = 3 * FILE_HEADER_SIZE = 12288`.
- Block `b` occupies `[12288 + b*block_alloc_size, +block_alloc_size)`. The first
  `block_header_size` bytes are the block checksum (`8` for unencrypted; the payload is
  `block_alloc_size - 8` bytes). All `BlockPointer.offset` / `DataPointer` offsets are
  relative to the **payload start** (`block start + 8`). In the fixture block 1 payload
  starts at 28680.
- `Checksum(buf, n)` (`src/common/checksum.cpp`): seed `5381`; for each 8-byte little-endian
  word `w`, `result ^= w * 0xbf58476d1ce4e5b9` (mod 2^64); remaining 0..7 bytes use
  `ChecksumRemainder` (Murmur2-64, `M=0xc6a4a7935bd1e995`, `SEED=0xe17a1465`, `R=47`),
  then `result ^= remainder`. A Python reimplementation matched all five fixture checksums
  above (PROBE).

### 1.5 Metadata blocks, slots and MetaBlockPointer (SOURCE + PROBE)

- `metadata_block_size = AlignValueFloor((block_alloc_size - block_header_size) / 64)`
  with 8-byte alignment. For 16 KiB blocks: `16376/64 = 255 → 248`. Default 256 KiB file:
  `(262144-8)/64 = 4095 → 4088`.
- Each data block holds `METADATA_BLOCK_COUNT = 64` metadata slots. Slot `s` base =
  block payload start + `s * metadata_block_size`. Its first 8 bytes are a packed
  `next_slot` `u64` (`0xFFFF...FFFF` = end of chain); slot data begins at `slot_base + 8`
  and has `metadata_block_size - 8` bytes (240 for 16 KiB).
- `MetadataWriter` writes sequentially; when the slot is full it allocates a new slot
  (possibly another block) and stores the new packed slot pointer in the old slot's first
  8 bytes. `MetadataReader` starts at `slot_base + max(offset, 8)`, reads to slot end,
  then follows the slot link and continues at `+8`. All metadata fields are a single
  logical byte stream across the chain; raw non-varint writes (`Write<uint64_t>`) can
  straddle a slot boundary.
- `MetaBlockPointer` wire object (`serialize_storage.cpp`): field 100 `block_pointer`
  (u64 varint, default 0 omitted), field 101 `offset` (u32 varint, default 0 omitted),
  terminator `0xFFFF`. Packing: `block_pointer = block_id | (slot_index << 56)`; block_id
  = low 56 bits, slot index = bits 56..63. `GetDiskPointer` uses exactly this packing.
- Fixture layout (PROBE): block 0 has slots 0..7 used. Slot map (file base = 12296 +
  slot*248):

  | slot | file base | next slot | purpose |
  |---:|---:|---|---|
  | 0 | 12296 | 1 | catalog root entry start (`data` at 12304) |
  | 1 | 12544 | 6 | catalog continuation |
  | 2 | 12792 | 3 | column metadata starts (id@+8, name@+113, price@+237) |
  | 3 | 13040 | 4 | price metadata tail, table metadata starts at offset +110 (file 13150) |
  | 4 | 13288 | 5 | table metadata continuation (stats/row group) |
  | 5 | 13536 | end | table metadata tail + zero padding |
  | 6 | 13784 | end | catalog tail (view names + 3 terminators) |
  | 7 | 14032 | end | free list |

  Slot 0 data: `64 00 04 ...` at 12304 (catalog root). Slot 0/1/6 next pointers are
  `0x0100000000000000`, `0x0600000000000000`, `ff..`; slot 2→3→4→5 next pointers are
  `0x0300..`, `0x0400..`, `0x0500..`, `ff..`.

### 1.6 Free list (SOURCE + PROBE)

When `DatabaseHeader.free_list != -1`, it points to a metadata stream written by
`FreeListBlockWriter` (`SingleFileBlockManager::WriteHeader` / `LoadFreeList`):

```
u64      all_free_blocks_count
i64[]    block ids (raw 8-byte values)
u64      multi_use_blocks_count
repeat multi_use_blocks_count:
  i64    block_id
  u32    usage_count
MetadataManager::Write:
  u64    metadata_blocks_count
  repeat:
    i64  block_id
    u64  free_slot_bitmask   # bit i (0..63) set => slot i is free in this block
```

All scalar writes above are raw little-endian (`MetadataWriter::Write<T>`), not varints.
For the fixture (PROBE) slot 7 at 14040 decodes as: `all_free_blocks_count=0`;
`multi_use_blocks_count=1, block_id=1, usage_count=4` (block 1 is shared by the four
column segments); `metadata_blocks_count=1, block_id=0, free_slot_mask=
0xffffffffffffff00` (slots 8..63 free; slots 0..7 allocated). This matches
`pragma_database_size()` reporting 2 total blocks, 2 used, 0 free.

### 1.7 Encryption flags (SOURCE)

`MainHeader::IsEncrypted()` = `flags[0] & 1`. All encryption fields are present in the
header table above. Encrypted blocks use `block_header_size = 40` (source constant
`DEFAULT_ENCRYPTION_BLOCK_HEADER_SIZE`; `StorageManagerOptions.block_header_size`) and
encrypted WAL uses version 3 (§4.5). Non-encrypted readers should reject `flags[0] & 1`
as `NotImplemented`. The fixture is unencrypted (flags 0, encryption/canary/IV/tag zero,
`db_identifier` is random 16 bytes and present for storage >= v1.4.0).

---

## 2. Binary serialization and catalog metadata (v2 wire format)

Sources: `src/common/serializer/binary_serializer.cpp`,
`src/common/serializer/binary_deserializer.cpp`,
`src/include/duckdb/common/serializer/{serializer,deserializer}.hpp`,
`src/storage/checkpoint_manager.cpp`,
`src/storage/serialization/serialize_create_info.cpp`,
`serialize_dependency.cpp`, `serialize_types.cpp`, `serialize_constraint.cpp`,
`serialize_nodes.cpp`, `serialize_storage.cpp`, `serialize_wal.cpp`,
`src/parser/qualified_name.cpp`, `src/common/types.cpp`,
`src/common/types/value.cpp`, `src/common/types/validity_mask.cpp`.

### 2.1 Wire primitives (unchanged from v1)

- Field ids: raw little-endian u16; object end marker `0xFFFF`. `WriteObject` emits no
  begin marker, only the `0xFFFF` terminator; `WriteProperty` writes field id then value.
- Default values are omitted (`WritePropertyWithDefault`) unless
  `serialize_default_values`; readers peek the next u16 to detect presence. Optional
  pointer/optional write a single present byte (0/1) **after** the field id when present;
  `WritePropertyWithDefault<ptr>` omits the field entirely when null.
- Primitives: bool/char = 1 raw byte; float/double = raw little-endian 4/8 bytes; all
  integer widths and enums = LEB128 (unsigned or signed); string/Identifier = ULEB128
  length + UTF-8 bytes; data pointer = ULEB128 length + bytes; list = ULEB128 count +
  elements; maps = list of `{field 0 key, field 1 value, 0xFFFF}` objects; sets/vectors
  = list. `Serialize`-able values are wrapped in object begin/end (visible as one
  terminator).
- Raw `MetadataWriter::Write<T>` values (e.g. row-group count, delete chunk count) are
  fixed 8-byte LE, not varints.
- `Identifier` is a string on the wire. `QualifiedName::Serialize` (new in v2) is an
  object with field 100 `path: vector<Identifier>` (list count + strings), terminator.
  A fully qualified object is `[catalog, schema..., name]`; for a schema entry observed
  path is `["main", ""]` (PROBE — schema entry carries name + trailing empty identifier).

### 2.2 Catalog root and entry object (SOURCE + PROBE)

`SingleFileCheckpointWriter::CreateCheckpoint` → `BinarySerializer` root object:

```
root object:
  field 100 "catalog_entries": list: ULEB128 count, then entry objects
  terminator 0xFFFF
entry object:
  field 99  catalog_type (CatalogType enum varint)
  field 100 nullable present flag (u8 1) + CreateInfo-derived object
  -- table entries only, following the CreateInfo object:
  field 101 "table_pointer"     MetaBlockPointer object
  field 102 "total_rows"        u64 varint
  field 103 "index_pointers"    list<BlockPointer> (always written, empty)
  field 104 "index_storage_infos" list<IndexStorageInfo> (written, may be empty)
  field 105 "next_row_id"       u64 varint (v2.0.0+, allows row-id gaps)
  terminator 0xFFFF
```

- Catalog type values (`common/enums/catalog_type.hpp`): 1 TABLE, 2 SCHEMA, 3 VIEW,
  4 INDEX, 5 PREPARED_STATEMENT, 6 SEQUENCE, 7 COLLATION, 8 TYPE, 9 DATABASE,
  10 COORDINATE_SYSTEM, 11 TRIGGER, 25..32 functions/macros (30 MACRO, 31 TABLE_MACRO),
  51 DELETED, 52 RENAMED, 71..73 secrets, 100 DEPENDENCY.
- Entry order (`GetCatalogEntries`): for each schema: the schema entry, then
  TYPE_ENTRY, SEQUENCE_ENTRY, tables (reordered for FK), VIEW_ENTRYs, triggers, scalar
  macros, table macros, INDEX_ENTRYs. Fixture order: schema `main`, sequence `item_seq`,
  table `items`, view `items_v` (PROBE).
- Table entry field 101 also supports legacy index root pointers; field 104 holds the
  modern `IndexStorageInfo` list. v1 readers did not expect field 105 → new terminator
  mismatch; v2 readers must read it.

### 2.3 CreateInfo common fields — **v2 layout change**

`CreateInfo::Serialize` (SOURCE at v2.0.1):

| field | name | type | v2 behavior |
|---:|---|---|---|
| 100 | type | CatalogType enum | always |
| 101 | catalog | Identifier (old string) | **not written for >= V2_0_0** (removed) |
| 102 | schema | Identifier (old string) | **not written for >= V2_0_0** (removed) |
| 103 | temporary | bool | default false omitted |
| 104 | internal | bool | default false omitted |
| 105 | on_conflict | OnCreateConflict enum (0 error, 1 ignore, 2 replace, 3 alter) | always |
| 106 | sql | string | omitted if empty |
| 107 | comment | `Value` | omitted if default/null |
| 108 | tags | `InsertionOrderPreservingMap<string>` (list of `{0 key, 1 value}` objects) | omitted if empty |
| 109 | dependencies | `LogicalDependencyList` (object field 100 list of LogicalDependency) | written when non-empty; gate `>= V0_10_3` (32) is always true in v2 (v1 default compat 1 omitted it) |
| 110 | extension_name | Identifier string | default empty omitted |
| 111 | qualified_name | `QualifiedName` object | **always written for >= V2_0_0** (or when path length > 3) |

- In v1.5.5, fields 101/102 (`catalog`, `schema` as plain strings) existed and 110/111
  did not (confirmed from tag `v1.5.5` `serialize_create_info.cpp`). v2 therefore moves
  qualification into field 111 and adds extension name at 110. The old v1 reader code
  that parses field 101/102 into `catalog`/`schema` will misread a v2 catalog entry.
- Dependencies (SOURCE `serialize_dependency.cpp`, v2 form):
  - `LogicalDependencyList`: object field 100 `set` = list of LogicalDependency.
  - `LogicalDependency`: 100 `entry: CatalogEntryInfo` (object), 101 `catalog:
    Identifier` (omitted if empty), 102 `flags: DependencyDependentFlags` (object with
    field 100 value u8; default blocking omitted; bit 0 blocking, bit 1 owned-by, bit 2
    alter-blocking).
  - `CatalogEntryInfo`: 100 `type: CatalogType`, (101 `schema` legacy only < V2_0_0),
    102 `name: Identifier`, 103 `schema_path: vector<Identifier>` (v2+), 104 `table:
    Identifier` (v2+), terminator.
  - Fixture table entry has one dependency: `entry={type=2 (SCHEMA), name="main"}`
    `catalog="fx"` (PROBE); sequence/view have no non-empty dependencies.
- `Value` serialization (`common/types/value.cpp`): top level writes field 100
  `type: LogicalType`, 101 `is_null: bool`; if null stops; otherwise field 102 `value`
  (scalar by physical type, BLOB/GEOMETRY as hex text, or field 102 object with field 100
  `children` list for LIST/STRUCT/ARRAY). Comments/options/column comments use this.

### 2.4 Subtype CreateInfo fields (SOURCE; fixture subset PROBE)

All subtype properties follow the common fields in the same object and share its single
terminator.

**CreateSchemaInfo** (`CatalogType 2`): field 200 `options: map<string, ParsedExpression>`
(default empty omitted). Fixture schema has no 200; fields: 100 type=2, 105 on_conflict=0,
111 qualified_name `["main",""]` (PROBE).

**CreateTableInfo** (`CatalogType 1`):
- 200 `table`: Identifier string.
- 201 `columns`: `ColumnList` object — field 100 list of `ColumnDefinition`: 100 name
  string, 101 `LogicalType` object, 102 nullable generated expression (omitted),
  103 `category` TableColumnType (0 STANDARD, 1 GENERATED), 104 `compression_type`
  CompressionType (0 AUTO), 105 comment `Value` (omitted if null), 106 tags map
  (omitted), terminator.
- 202 `constraints`: list<Constraint> (omitted if empty). Constraint base field 100 type
  (0 INVALID, 1 NOT_NULL, 2 CHECK, 3 UNIQUE, 4 FOREIGN_KEY); CHECK adds 200 expression;
  FOREIGN_KEY adds 200 pk_columns, 201 fk_columns, 202 fk_type, 203 schema, 204 table,
  205 pk_keys, 206 fk_keys, 207 referenced_table (only if path > 3); NOT_NULL adds 200
  LogicalIndex; UNIQUE adds 200 is_primary_key, 201 index, 202 columns.
- 203 nullable `query: SelectStatement` (CTAS only; new v2 expression encoding).
- 204 `partition_keys`, 205 `sort_keys`, 206 `options` (all maps/lists, omitted if empty).
- Fixture `items`: 100 type=1, 105 on_conflict=0, 109 dependency on schema `main`, 111
  qualified_name `["fx","main","items"]`, 200 `"items"`, 201 columns:
  `id` INTEGER (id 13), `name` VARCHAR (id 25), `price` DECIMAL(10,2) (id 21,
  LogicalTypeInfo DECIMAL_TYPE_INFO width 10 scale 2); fields end at 12571 (PROBE).

**CreateSequenceInfo** (`CatalogType 6`): 200 name, 201 usage_count u64 (default 0),
202 increment i64 (default 1 omitted when 1; fixture 2), 203 min_value i64 (fixture 1),
204 max_value i64 (fixture 9223372036854775807 encoded signed LEB128), 205 start_value
i64 (fixture 10), 206 cycle bool (default false), **207 last_value optional<int64>**
(new in V2_0_0; omitted when unset). Fixture fields: 200@12372, 202@12383, 203@12386,
204@12389, 205@12401; 207 omitted (PROBE).

**CreateViewInfo** (`CatalogType 3`): 200 view_name, 201 aliases list<Identifier>,
202 types list<LogicalType>, 203 nullable query `SelectStatement`, 204 names
list<Identifier>, **205 column_comments list<Value> only < V1_5_0**, **206
column_comments_map identifier_map<Value> for >= V1_5_0**, **207 security_type
ViewSecurityType (0 REGULAR_VIEW, 1 SECURE_VIEW) for >= V2_0_0** (default omitted).
Fixture: 200 `"items_v"`, 202 `[INTEGER, VARCHAR]`, 203 query payload starting file
12733 (not decoded by probe), 204 names `["id","name"]` at file 13903; 206/207 omitted
because empty/default (PROBE).

**CreateTypeInfo** (`CatalogType 8`): 200 name, 201 `logical_type: LogicalType`.
**CreateIndexInfo** (`CatalogType 4`): 200 name, 201 table, 203 constraint_type,
204 parsed_expressions, 205 scan_types, 206 names, 207 column_ids, 208 options,
209 index_type_name. Index catalog entry read also accepts legacy 101
`root_block_pointer: BlockPointer`. **CreateMacroInfo** (30/31): 200 name, 201 function
`unique_ptr<MacroFunction>`, 202 extra_functions. **CreateTriggerInfo** (11): 200
trigger_name, 201 base_table, 204 timing, 205 event_type, 206 columns, 207 for_each,
208 trigger_action, 209 referencing_new_table, 210 referencing_old_table.

### 2.5 LogicalType and LogicalTypeInfo (v2 rename/refactor)

`LogicalType::Serialize` (`src/common/types.cpp`) writes:

```
LogicalType object:
  field 100 id: LogicalTypeId (u8 enum varint; see table)
  field 101 type_info: nullable pointer -> LogicalTypeInfo object (omitted if no info)
  terminator 0xFFFF
```

`LogicalTypeInfo` (`serialize_types.cpp`, `common/types.hpp`) replaces the old
`ExtraTypeInfo` name; wire fields are compatible for DECIMAL/STRING/list etc.:
field 100 `type: LogicalTypeInfoType`, 101 alias string (default omitted), [102 deleted
modifiers], 103 extension_info nullable pointer (object 100 modifiers list, 101 properties
map<string, Value>). `LogicalTypeInfoType` values: 0 INVALID, 1 GENERIC, 2 DECIMAL,
3 STRING, 4 LIST, 5 STRUCT, 6 ENUM, 7 UNBOUND, 8 LEGACY_AGGREGATE_STATE, 9 ARRAY,
10 ANY, 11 INTEGER_LITERAL, 12 TEMPLATE, 13 GEO.
Subtype fields: DECIMAL 200 width, 201 scale; LIST 200 child_type; ARRAY 200 child_type,
201 size; STRUCT 200 child_types (`child_list_t<LogicalType>` = list of pair objects
{0 Identifier, 1 LogicalType}); STRING 200 collation; ENUM 200 values_count + 201 values
list<string>; GEO 200 CRS; ANY 200 target_type, 201 cast_score; TEMPLATE 200 name;
INTEGER_LITERAL 200 constant_value Value.

Important v2 serialization gates on types (`common/types.cpp`): GEOMETRY uses native
representation with CRS for >= V1_5_0; UNBOUND default-binds for < V1_5_0; TUPLE writes
id 110 for >= V2_0_0 but as unnamed STRUCT for older storage.

`LogicalTypeId` values (`common/types.hpp`): BOOLEAN 10, TINYINT 11, SMALLINT 12,
INTEGER 13, BIGINT 14, DATE 15, TIME 16, TIMESTAMP_SEC 17, TIMESTAMP_MS 18, TIMESTAMP 19,
TIMESTAMP_NS 20, DECIMAL 21, FLOAT 22, DOUBLE 23, CHAR 24, VARCHAR 25, BLOB 26,
INTERVAL 27, UTINYINT 28, USMALLINT 29, UINTEGER 30, UBIGINT 31, TIMESTAMP_TZ 32,
TIMESTAMP_TZ_NS 33, TIME_TZ 34, TIME_NS 35, BIT 36, BIGNUM 39, UHUGEINT 49, HUGEINT 50,
VALIDITY 53, UUID 54, GEOMETRY 60, STRUCT 100, LIST 101, MAP 102, TABLE 103, ENUM 104,
UNION 107, ARRAY 108, VARIANT 109, TUPLE 110.

### 2.6 Index storage infos (SOURCE)

- `IndexStorageInfo` fields: 100 name, 101 root idx_t, 102 allocator_infos
  list<FixedSizeAllocatorInfo>, 103 options map<string, Value>.
- `FixedSizeAllocatorInfo`: 100 segment_size, 101 buffer_ids list<idx_t>, 102
  block_pointers list<BlockPointer>, 103 segment_counts list<idx_t>, 104
  allocation_sizes list<idx_t>, 105 buffers_with_free_space list<idx_t>.
- `BlockPointer` (data/index): field 100 block_id signed varint (-1 invalid), 101 offset
  u32 varint default 0, terminator. Fixture has no indexes: `index_pointers` and
  `index_storage_infos` both count 0 (PROBE).

---

## 3. Table metadata, row groups, column segments, statistics

Sources: `src/storage/checkpoint/table_data_writer.cpp`, `table_data_reader.cpp`,
`src/storage/table/row_group.cpp`, `row_group_collection.cpp`,
`src/storage/table/column_data.cpp`, `standard_column_data.cpp`, `column_segment.cpp`,
`column_checkpoint_state.cpp`, `src/storage/table/per_column_metadata_blocks.cpp`,
`src/storage/data_pointer.cpp`, `src/include/duckdb/storage/data_pointer.hpp`,
`src/storage/serialization/serialize_storage.cpp`,
`src/storage/table/table_statistics.cpp`, `src/storage/statistics/*.cpp`,
`src/include/duckdb/storage/statistics/string_stats.hpp`,
`src/include/duckdb/common/types/hyperloglog.hpp`,
`src/storage/compression/rle.cpp`, `src/storage/compression/dict_fsst/*`,
`src/include/duckdb/storage/compression/dict_fsst/common.hpp`,
`src/include/duckdb/common/bitpacking.hpp`.

### 3.1 Table metadata stream order (SOURCE + PROBE)

Opened at `TableEntry.table_pointer` (MetaBlockPointer). Same ordering as v1:

1. `TableStatistics` object (field 100 column_stats, optional field 101 table_sample).
2. raw `u64 row_group_count` (8 bytes LE, can straddle metadata slots).
3. `row_group_count` RowGroup objects, each a separate `BinarySerializer` unit
   (field 100..107, terminator).

Fixture: pointer = block 0 slot 3 offset 110 → file **13150**; stream spans slots 3→4→5
(618 bytes) and ends at file **13704**. Table stats occupy 13150..13594; raw
`row_group_count` at **13595** = 1; RowGroup at **13603..13705**.

### 3.2 TableStatistics and per-column statistics (v2 changes)

`TableStatistics::Serialize`: field 100 `column_stats` = list of
`shared_ptr<ColumnStatistics>`; each element writes nullable present byte (1) then
`ColumnStatistics` fields 100 `statistics: BaseStatistics` and optional 101 `distinct:
shared_ptr<DistinctStatistics>` (field id + present byte + object), terminator. Field 101
`table_sample` nullable BlockingSample (omitted if null).

`BaseStatistics` (SOURCE): 100 `has_null` bool, 101 `has_no_null` bool, 102
`distinct_count` u64 varint, 103 `type_stats` object, terminator. Numeric stats
(`NumericStats::Serialize`): `WriteObject(200, "min")` and `WriteObject(201, "max")`;
each object has 100 `has_value` bool and, if true, 101 `value` (bool u8; signed/unsigned
LEB128; FLOAT/DOUBLE raw 4/8; HUGEINT upper signed varint + lower unsigned varint;
INTERVAL only serialized >= V2_0_0 as interval struct fields). Field 200 is the
minimum, field 201 the maximum; the v1 interop doc's warning about swapped min/max
tags was historical and does not apply to v2 (`NumericStats::Serialize` writes
`numeric_stats.min` to 200 and `numeric_stats.max` to 201).

**v2 StringStats encoding changed** (`src/storage/statistics/string_stats.cpp`):
for >= V2_0_0, instead of legacy fields 200 min (8B) / 201 max (8B) / 202 has_unicode /
203 has_max_string_length / 204 max_string_length, v2 writes:

| field | wire | meaning |
|---:|---|---|
| 204 | varint | max_string_length, only if known (omitted otherwise; reader defaults UINT32_MAX) |
| 205 | data ptr (varint len=24 + 24 bytes) | `min_max`: 12-byte min slot followed by 12-byte max slot (both zero-padded) |
| 206 | varint u32 | `packed_field` |
| 207 | varint optional_idx | total_string_length, omitted when unknown/invalid |

`packed_field` bit layout (`StringStatsField`): bit0 `NO_UNICODE` (1 ⇒ has_unicode
false; default true); bit1 `MIN_EXACT_OR_EMPTY` (1 ⇒ exact when min_max present, empty
when absent; 0 ⇒ truncated/no stats); bit2 `MAX_EXACT_OR_EMPTY`; bits3..6 min length
(0..12); bits7..10 max length (0..12); bits11..31 `min_string_length` stored as
`actual+1` (0 reserved = unset). On disk min_max slots are 12 bytes each
(`CURRENT_MAX_STRING_MINMAX_SIZE = 12`); strings longer than 12 are truncated and the
type flags become truncated. Fixture name column (PROBE): `packed_field=10927 (0x2AAF)`
→ has_unicode=false, min/max exact, min_len=5, max_len=5, stored min length 5 → actual 4;
`max_string_length=5`, `total_string_length=14`, `min_max` bytes
`616c706861 00... (alpha) | 67616d6d61 00... (gamma)`. Legacy fields 200..204 are only
for files < V2_0_0; a reader can detect legacy by probing field 200/201.

`DistinctStatistics`: 100 sample_count varint, 101 total_count varint, 102 nullable
present flag + `HyperLogLog` object (100 type varint, 101 data ptr). v2 (and >= V1_2_0)
writes **HLL_V2**: `type = 2`, `data` length 64 bytes (HyperLogLog is `HyperLogLogP<6>`,
`M = 64` registers); older files used HLL_V1 (`type=1`, Redis HLL blob). Fixture all
three columns carry distinct stats with `sample_count=3,total_count=3,HLL type=2 len=64`
(PROBE).

`table_sample`: nullable BlockingSample (`serialize_nodes.cpp`): 100 base_reservoir_sample
(nullable pointer → 1 + BaseReservoirSampling object), 101 type (SampleType: 0
BLOCKING_SAMPLE, 1 RESERVOIR_SAMPLE, 2 RESERVOIR_PERCENTAGE_SAMPLE), 102 destroyed bool,
then subtype: RESERVOIR_SAMPLE 200 sample_count varint, 201 nullable reservoir_chunk;
RESERVOIR_PERCENTAGE_SAMPLE 200 sample_percentage raw double, 201 reservoir_sample_size
varint. `BaseReservoirSampling`: 100 next_index_to_sample varint, 101
min_weight_threshold raw double (8 bytes), 102 min_weighted_entry_index varint, 103
num_entries_to_skip_b4_next_sample varint, 104 num_entries_seen_total varint, 105
reservoir_weights list of pair objects {0 weight raw double, 1 index varint}. Fixture
(table_sample present at 13566): `base_reservoir_sample.min_weight_threshold=0.0`,
`type=1`, `sample_count=2048`; chunk null; ends 13592 (PROBE). A reader must parse/skip
this to reach `row_group_count`.

### 3.3 RowGroup and per-column metadata blocks (v2 canonical form)

`RowGroup::Serialize` (SOURCE):

| field | name | wire | notes |
|---:|---|---|---|
| 100 | row_start | u64 varint | absolute table row id |
| 101 | tuple_count | u64 varint | rows in this group (<= 122880 default) |
| 102 | data_pointers | list<MetaBlockPointer> | one per physical/logical column |
| 103 | delete_pointers | list<MetaBlockPointer> | empty if no deletes; see §4.1 |
| 104 | has_metadata_blocks | bool | always written when >= V1_4_0; for v2 per-column path this mirrors `has_per_column_metadata_blocks` |
| 105 | extra_metadata_blocks | list<idx_t> varints | legacy flattened packed block pointers; v2 flattens per-column entries here too |
| 106 | has_per_column_metadata_blocks | bool | V2_0_0 always sets true (`SupportsPerColumnWrites`) |
| 107 | per_column_metadata_blocks | list<idx_t> varints | packed `PerColumnMetadataBlock` entries |

- `SupportsPerColumnWrites()` returns true for storage version >= V2_0_0
  (`row_group_collection.cpp`), so all v2 checkpoints use fields 106/107; fields
  104/105 are still written as legacy compatibility mirrors.
- `PerColumnMetadataBlock` packing (`per_column_metadata_blocks.cpp`): bit63 =
  `is_column_index`; low 63 bits = index. Marker entry (`is_column_index=1`) gives the
  column index; following entries (`is_column_index=0`) hold the **packed metadata
  block pointer** (`block_id | slot<<56`) of extra metadata slots for that column
  (excluding the start pointer). In the fixture: `[0x8000000000000002` = marker column 2,
  `0x0300000000000000` = block 0 slot 3]`, and `extra_metadata_blocks=[0x0300000000000000]`
  (PROBE). These are slot addresses, not plain block ids — `GetExtraMetadataBlockPointers`
  treats them as `MetaBlockPointer(block_pointer, 0)`.
- Fixture RowGroup fields (PROBE): 100@13603=0, 101@13606=3, 102@13609 list 3
  `{block 0 slot2 off8, slot2 off113, slot2 off237}`, 103@13661 count 0,
  104@13664=true, 105@13667 count 1 `[slot3 ptr]`, 106@13679=true, 107@13682 count 2
  `[marker col2, slot3 ptr]`; terminator 13704.

### 3.4 PersistentColumnData and DataPointer (SOURCE + PROBE)

`PersistentColumnData::Serialize` (SOURCE) fields:
99 nullable `extra_data: ExtraPersistentColumnData` (VARIANT/GEOMETRY only; omitted for
flat columns), 100 list<DataPointer> `data_pointers` (default empty omitted),
101 `validity: PersistentColumnData` child (flat/standard columns always),
102 `child_column` (LIST/ARRAY) or `sub_columns` list (STRUCT), terminator.

`DataPointer::Serialize` — **v2 field set**:

| field | name | wire | notes |
|---:|---|---|---|
| 100 | row_start | (deleted) | not written since >= V1_5_0; reader calls `ReadDeletedProperty`; on load `ColumnData::InitializeColumn` recomputes `row_start` cumulatively from `tuple_count` |
| 101 | tuple_count | u64 varint | rows in segment |
| 102 | block_pointer | BlockPointer object {100 block_id signed varint, 101 offset varint} | block_id -1 for Constant/Empty validity |
| 103 | compression_type | CompressionType enum varint | always written |
| 104 | statistics | BaseStatistics object for the column type | per-segment min/max/has_null |
| 105 | segment_state | nullable object (`ColumnSegmentState`) | overflow string block ids / ZSTD state; omitted when null; type-specific deserialize keyed by compression_type + physical type |
| 106 | byte_size | optional<uint32_t>: present byte + varint | **new in V2_0_0**; 0/absent means legacy segment (`StandardColumnData::InitializeColumn` checks `!pointer.byte_size`) |

- Segment payload file offset when `block_id >= 0`: `12288 + block_id*block_alloc_size
  + block_header_size + DataPointer.block_pointer.offset`. For the fixture:
  `12288 + 1*16384 + 8 + offset = 28680 + offset`.
- Multiple DataPointers per column form the segment tree in order; `row_start` is the
  running sum of previous `tuple_count` values within the row group. Validity is the
  first child `PersistentColumnData` (field 101), itself holding DataPointers with their
  own compression/stats/byte_size.
- Fixture columns (PROBE):
  - `id` PCD file 12800: main DP compression 1 Uncompressed, block 1 offset 0,
    tuple_count 3, byte_size 12, stats min1/max3; validity child compression 2
    Constant, block -1, stats has_null=false, byte_size 256.
  - `name` PCD file 12905: main DP compression **15 DICT_FSST**, block1 offset16,
    byte_size 56, string stats; validity Constant block -1, byte_size 0.
  - `price` PCD file 13029 (starts slot2 off237, continues slot3): main DP compression
    **3 RLE**, block1 offset72, byte_size 28, stats min1234/max5678, has_null=true;
    validity Uncompressed block1 offset104, byte_size 256.

### 3.5 Compression enum and segment layouts (SOURCE; observed subset PROBE)

`CompressionType` (`common/enums/compression_type.hpp`, unchanged from 1.4/1.5):
`0 AUTO, 1 UNCOMPRESSED, 2 CONSTANT, 3 RLE, 4 DICTIONARY, 5 PFOR_DELTA,
6 BITPACKING, 7 FSST, 8 CHIMP, 9 PATAS, 10 ALP, 11 ALPRD, 12 ZSTD, 13 ROARING,
14 EMPTY (validity), 15 DICT_FSST`. Availability list is in `function/compression_config.cpp`;
v2 defaults (2.0.1 `force_compression` unset) produced **Uncompressed / Constant / RLE /
DICT_FSST** for this small fixture, with Constant chosen for all-valid or all-null
validity. A v2 writer must produce whichever of these a reader supports; real tables can
use BitPacking/Dictionary/FSST/ZSTD/ALP/etc.

Layouts needed for the fixture and likely first reader slice:

- **Uncompressed (1)**: fixed-width physical values little-endian, `tuple_count *
  sizeof(T)` bytes at payload+offset (BOOL 1 byte, INT16/32/64, FLOAT/DOUBLE; DECIMAL
  physical width per LogicalType width; DATE INT32 days; TIME/TIMESTAMP INT64 micros etc).
  VARCHAR uncompressed: `u32 dict_size; u32 dict_end; i32 offsets[tuple_count];
  dictionary bytes at [dict_end-dict_size, dict_end)`, negative offset = overflow marker
  `(i64 block_id, i32 offset)` to `u32 len + bytes` in another block (same as v1 spec).
  Validity/BIT physical: `ceil(tuple_count/64)` LE u64 words, bit=1 valid; reading must
  ignore bits past `tuple_count`.
- **Constant (2)**: no data block (`block_id=-1`); value = min in BaseStatistics
  (field 200); validity Constant: all valid if `!stats.has_null`, all null if
  `has_null && !has_no_null`.
- **RLE (3)** (`src/storage/compression/rle.cpp`): segment base = payload+offset;
  `u64 rle_count_offset` at +0; values array `T[]` starts at +8 with capacity
  `(rle_count_offset-8)/sizeof(T)`; `u16 counts[]` starts at `base+rle_count_offset`;
  each `(value, count)` run covers `count` rows including null rows (validity is
  separate); the writer compacts offsets to `Align8(8 + sizeof(T)*entry_count)`.
  Fixture price: `rle_count_offset=24`, values `[1234,5678]`, counts `[1,2]`, raw
  rows `[1234,5678,5678]`; validity masks row 2 to NULL. T is 8-byte INT64 for
  DECIMAL(10,2) with raw unscaled integers 1234=12.34, 5678=56.78.
- **DICT_FSST (15)** (`dict_fsst/common.hpp`, `compression.cpp`,
  `decompression.cpp`): header struct (16 bytes with C alignment):
  `u32 dict_size` @0, `u32 dict_count` @4, `u8 mode` @8 (0 DICTIONARY, 1 DICT_FSST,
  2 FSST_ONLY), `u8 string_lengths_width` @9, `u8 dictionary_indices_width` @10,
  4 bytes padding @11..14? — source struct places `u32 symbol_table_size` at offset 12
  (one pad byte after the three u8s; observed bytes at @12 = 0). Layout after header:
  dictionary bytes at `Align8(16)` length `dict_size`; symbol table at
  `Align8(dict_end)` length `symbol_table_size`; bitpacked `u32` string lengths for
  `dict_count` entries at next `Align8`, width `string_lengths_width`; bitpacked
  dictionary indices for `tuple_count` rows at next `Align8`, width
  `dictionary_indices_width`. Bitpacking group size is **32** values (also in 1.5.5),
  each group `32*width/8 = width*4` bytes packed LSB-first; group count =
  `ceil(count/32)`. Dictionary index 0 is reserved for NULL; dictionary entry `i`
  starts at the running sum of lengths of entries `1..i-1` (entry 0 has length 0);
  mode 0 stores raw dictionary bytes, modes 1/2 feed dictionary/whole strings through
  FSST (`duckdb_fsst_decoder_t`).
  Fixture name segment at payload+16 (base 28696): dict_size=14, dict_count=4,
  mode=0, string_lengths_width=3, dictionary_indices_width=2, symbol_table_size=0;
  dictionary at payload+32 `"alphabetagamma"` (+2 pad); lengths bitpacked at payload+48
  (12 bytes) = `[0,5,4,5]`; indices at payload+64 (8 bytes `39 00...`) = `[1,2,3]`;
  decoded `alpha,beta,gamma`; segment byte_size=56 (PROBE).
- **Empty Validity (14)** and **Constant validity (2)** are validation-only (no payload
  block for Empty/Constant). Other algorithms (Dictionary 4, BitPacking 6, FSST 7,
  Chimp/Patas/ALP/ALPRD, ZSTD 12, Roaring 13) use the same v1 layouts; see
  `docs/duckdb-interop.md` §5 for summaries and source paths; they are not exercised by
  the v2 fixture.

### 3.6 Statistics and validity composition

For each row group and column, decode main segments and validity child in order; gather
`tuple_count` rows. A row with validity bit 0 is NULL regardless of main payload bytes
(null rows may hold stale dictionary/RLE values). Per-segment BaseStatistics has
`has_null`/`has_no_null`/`distinct_count`/min-max; per-column table stats are independent
and may differ from segment stats. Column type mapping from LogicalTypeId is the same as
v1 (`docs/duckdb-interop.md` §3), with new v2 types (§2.5) unsupported by the current
Blood type mapping until P1 lands.

---

## 4. DuckDB 2.0 changes: deletes, MVCC, WAL, checkpoint, encryption

### 4.1 Deletion / row-version records (SOURCE; UNVERIFIED by fixture — fixture has none)

- Row-group `delete_pointers` (field 103) is a `vector<MetaBlockPointer>`. Empty means no
  deleted rows. Non-empty first pointer opens a `RowVersionManager` metadata stream
  (`RowVersionManager::Checkpoint` / `Deserialize`,
  `src/storage/table/row_version_manager.cpp`, `chunk_info.cpp`,
  `src/include/duckdb/storage/table/chunk_info.hpp`).
- Stream format (raw `MetadataWriter::Write<T>` fixed-width, not varints):

  ```
  u64  chunk_count
  repeat chunk_count:
    u64  vector_index          # STANDARD_VECTOR_SIZE (2048) row block within row group
    u8   ChunkInfoType         # 0 CONSTANT_INFO, 1 VECTOR_INFO, 2 EMPTY_INFO
    if CONSTANT_INFO:          # whole vector deleted
      u64 start                # first row index of vector (vector_index*2048)
    if VECTOR_INFO:            # partial delete
      u64 start
      ValidityMask mask.Write(writer, 2048):
        u8  serialization_tag  # 0 BITMASK, 1 VALID_VALUES, 2 INVALID_VALUES
        if BITMASK: 256 bytes  # 2048 bits, bit 1 = deleted (valid == deleted)
        else: u32 count + u16/ u32 indices (count < 65535 uses u16)
    if EMPTY_INFO: no payload
  ```

- v2 `ChunkVectorInfo::Write` (called with `rows_count` for this vector): only vectors
  with committed deletes are emitted; all-alive vectors are skipped by `Checkpoint`
  (never written). It writes EMPTY_INFO if nothing deleted, CONSTANT_INFO if all rows of
  a full vector deleted, else VECTOR_INFO. For partial final vectors it forces mask bits
  for rows >= row_count to 0 (alive) so future appends are not treated as deleted. On
  read, VECTOR_INFO rejects masks that are all-valid or all-invalid, and the mask
  orientation is **bit 1 = deleted**; v2 sets `delete_state = MASKED`, `mask_delete_id =
  0` (all on-disk deletes are committed and visible to every transaction).
- In v1.5.5 the same outer format existed (`ChunkInfoType` + start + `ValidityMask::Write`)
  and checkpointed deletes were also already transaction-id-free masks; v2 adds partial
  vector padding semantics, stricter validation, and removes the older in-memory per-row
  transaction-id path from serialization. No insert transaction ids are persisted in v2
  table data.
- MVCC/transaction metadata: v2 data files persist **only** committed rows plus these
  committed delete masks. Insert/delete transaction ids, undo buffers, and uncommitted
  state live in memory/WAL. `row_start` per DataPointer is implicit; row-id gaps are
  legal and persisted via table-entry `next_row_id` (field 105, §2.2), new in v2.
  Recovery/replay reconstructs uncommitted history from WAL; a reader opening a
  checkpointed DB ignores transactions and applies delete masks (`visible = !deleted`).
- Indexes: column index storage is via `IndexStorageInfo` (§2.6); index structures
  (ART) are not described here and not in the fixture.

### 4.2 WAL format (SOURCE; UNVERIFIED — no `.wal` in fixtures)

Sources: `src/storage/write_ahead_log.cpp`, `storage_manager.cpp`, `wal_replay.cpp`,
`src/include/duckdb/common/enums/wal_type.hpp`, `wal_entry.hpp`,
`src/storage/serialization/serialize_wal.cpp`.

- WAL is a sibling file `PATH.wal` (checkpoint secondary: `PATH.wal.checkpoint`; recovery:
  `PATH.wal.recovery`; `StorageManager::GetWALPath`).
- Header (plain serializer, **not checksummed/entry-framed**), written once when the WAL
  is empty: object fields 100 `wal_type = WALType::WAL_VERSION (98)`, 101 `version`
  (`2` plain, `3` encrypted), 102 `db_identifier` list of 16 bytes (if storage >=
  `V1_3_0`), 103 `checkpoint_iteration` u64, terminator. Written entries follow.
- Every WAL entry is serialized into a memory buffer and flushed as:
  `u64 entry_size` + `u64 checksum(Checksum(entry_bytes))` + `entry_bytes`; entry payload
  starts with field 100 `wal_type: WALType` (varint), followed by the entry-specific
  fields, terminator. Encrypted WAL (version 3) replaces framing with a u64 plaintext
  size, 12-byte GCM nonce, stored checksum, ciphertext, 16-byte tag.
- `WALType` values: 0 INVALID; 1 CREATE_TABLE, 2 DROP_TABLE, 3 CREATE_SCHEMA,
  4 DROP_SCHEMA, 5 CREATE_VIEW, 6 DROP_VIEW, 8 CREATE_SEQUENCE, 9 DROP_SEQUENCE,
  10 SEQUENCE_VALUE, 11 CREATE_MACRO, 12 DROP_MACRO, 13 CREATE_TYPE, 14 DROP_TYPE,
  20 ALTER_INFO, 21 CREATE_TABLE_MACRO, 22 DROP_TABLE_MACRO, 23 CREATE_INDEX,
  24 DROP_INDEX, 25 USE_TABLE, 26 INSERT_TUPLE, 27 DELETE_TUPLE, 28 UPDATE_TUPLE,
  29 ROW_GROUP_DATA, 30 CREATE_TRIGGER, 31 DROP_TRIGGER, 98 WAL_VERSION,
  99 CHECKPOINT, 100 WAL_FLUSH.
- v2 serialization changes in `serialize_wal.cpp` (all gated `ShouldSerialize(V2_0_0)`):
  schema/table/view/sequence/type/macro/trigger drops and sequence updates carry a
  `QualifiedName` object (field 103 or similar) instead of legacy `schema`+`name`
  strings; create entries for tables/views/sequences/types/macros/triggers use
  `WritePropertyWithDefault` (may be omitted/null); `WALSequenceValue` adds optional
  `last_value`; `WALCheckpoint` stores field 101 `MetaBlockPointer meta_block`;
  `WALAlterInfo`/alter payloads switch to v2 node serialization and expression encoding
  (e.g. `ConstantExpression` field 201 `Literal` replaces field 200 `Value`,
  `CommonTableExpressionInfo` field 105 `QueryNode` replaces 101 query).
- Checkpoint/WAL interaction (`StorageManager::WALStartCheckpoint`): before writing the
  new checkpoint, append a `WALType::CHECKPOINT` entry containing the planned catalog
  root `MetaBlockPointer`, flush it, close the main WAL, and create a fresh
  `.wal.checkpoint` WAL for concurrent commits. On successful checkpoint,
  `WALFinishCheckpoint` deletes the old `.wal` if the checkpoint WAL was never written,
  otherwise moves `.wal.checkpoint` over `.wal`. Recovery compares the WAL CHECKPOINT
  entry's root pointer with the DB header's meta_block to decide whether the checkpoint
  completed before replaying concurrent WAL entries.
- WAL entry payloads reference data blocks for INSERT/UPDATE/ROW_GROUP_DATA; their
  detailed payload layouts (`WALInsertTuple`, `WALDeleteTuple`, `WALUpdateTuple`,
  `WALRowGroupData`, `WALAlterInfo`) are generated from `serialize_wal.cpp` and not
  walked here (UNVERIFIED/source only; needed for P5 WAL slice).

### 4.3 Checkpoint / recovery flow (SOURCE + PROBE)

- `SingleFileCheckpointWriter::CreateCheckpoint`: snapshot catalog entries; open
  `metadata_writer` (catalog root) and `table_metadata_writer`; build schema-bound
  writes **before** updating header; write catalog root with `BinarySerializer`; flush
  metadata writers; `DatabaseHeader` gets `meta_block = root`, `block_alloc_size`,
  `vector_size`; `SingleFileBlockManager::WriteHeader` writes free list, sets
  `iteration = ++iteration_count`, sets `block_count = max_block`, sets
  `storage_compatibility = options.storage_version` (69), writes the alternate DB
  header copy and fsyncs; `Truncate()` drops blocks beyond `block_count`; WAL finish.
- A v2 checkpoint's table metadata can omit unchanged tables by reusing existing
  `table_pointer`/`total_rows`; `next_row_id` is stored per table so gaps survive
  checkpoints.
- Crash recovery: header copies have independent checksums; active = higher iteration;
  a torn new header leaves the previous copy active. The WAL checkpoint marker tells
  replay whether the root committed. (WAL replay state machine is in `wal_replay.cpp`.)

### 4.4 Encryption flags (SOURCE)

- Unencrypted fixture: `flags[0]=0`, `encryption_metadata=0`, `canary=0`, IV/tag zero;
  `db_identifier` is random 16 bytes (present since v1.4.0).
- Encrypted DB sets `flags[0] |= 1`; main header carries encryption metadata (8 bytes,
  cipher at byte 2 / version at byte 3), salt = `db_identifier` (16 bytes), encrypted
  canary = AES-GCM ciphertext of `"DUCKKEY"` with IV (12 bytes) and tag (16 bytes).
  Encrypted blocks use 40-byte block headers; WAL is version 3.
- Blood v2 reader/writer: reject encrypted files with a clear `NotImplemented` until an
  encryption module exists; always check the flag and validate header/db-header
  checksums when enabled.

---

## 5. Concrete walkthrough: `tests/fixtures/v20/duckdb2_v2.duckdb`

File: 45,056 bytes; generated by DuckDB 2.0.1 (`tests/gen_fixtures_v20.py`), statements
in `tests/fixtures/v20/MANIFEST.json`:
`ATTACH ... (BLOCK_SIZE 16384); USE fx; CREATE TABLE items(id INTEGER, name VARCHAR,
price DECIMAL(10,2)); INSERT 3 rows; CREATE VIEW items_v ...; CREATE SEQUENCE item_seq
START 10 INCREMENT 2; CHECKPOINT;`.

Oracle (`duckdb 2.0.1`, read-only) results:
- `duckdb_tables()`: `duckdb2_v2.main.items`, 3 columns, 0 indexes, SQL
  `CREATE TABLE items(id INTEGER, "name" VARCHAR, price DECIMAL(10,2));`.
- rows: `(1,'alpha',12.34), (2,'beta',56.78), (3,'gamma',NULL)`.
- view `items_v`: `SELECT id, name FROM items WHERE (id <= 2)` → `(1,'alpha'),(2,'beta')`.
- sequence `item_seq`: start 10, min 1, max 9223372036854775807, increment 2, cycle
  false, last_value NULL.
- `pragma_database_size()`: block_size 16384, total 2, used 2, free 0.
- `pragma_storage_info('items')`: id Uncompressed(block1 off0) + Constant validity;
  name DICT_FSST(block1 off16) + Constant validity; price RLE(block1 off72) + validity
  Uncompressed(block1 off104).

### 5.1 Header bytes (PROBE)

- Main header: checksum `f6 15 8d 21 52 09 23 6d`; magic `44 55 43 4b` at 0x08; version
  `e7 03 00 00 00 00 00 00` (=999) at 0x0c; flags all zeros; `v2.0.1` @0x34; `8d78114e90`
  @0x54; encryption metadata zeros; db_identifier `9b8ddd4be6b1093d2e782199661f76bb`
  @0x7c; canary/IV/tag zero.
- DB header copy 1 @0x1000: iteration=1, meta_block=0, free_list=`0x0700000000000000`
  (block 0 slot 7), block_count=2, block_alloc_size=16384, vector_size=2048,
  storage_compat=69. Copy 2 @0x2000: iteration=0, meta=-1, free=-1, block_count=0,
  block_alloc=16384, vector=2048, compat=69. Copy 1 active.
- Block checksums: block 0 @12288 `4b 72 51 5d 9b dd 1e 92`; block 1 @28672
  `69 eb 57 2e 9f b6 7a 4b`; all five checksums re-computed with source formula OK.

### 5.2 Catalog layout (logical stream starts file 12304, slot 0 -> 1 -> 6; 720 bytes)

| entry | type | start file | key fields (file offsets) |
|---:|---|---:|---|
| root | — | 12304 | field 100 count=4 (`64 00 04`) |
| 0 | 2 SCHEMA | 12307 | 99@12307=2; 100@12310 present; type=2@12313; on_conflict=0@12316; qname 111@12319 path `["main",""]`; CreateInfo term 12332; entry term 12334 |
| 1 | 6 SEQUENCE | 12336 | 99@12336=6; type=6@12342; on_conflict@12345; qname 111@12348 `["fx","main","item_seq"]`; 200 name@12372 `item_seq`; 202 increment@12383=2; 203 min@12386=1; 204 max@12389=9223372036854775807; 205 start@12401=10; CreateInfo term 12404; entry term 12406 |
| 2 | 1 TABLE | 12408 | 99@12408=1; type=1@12414; on_conflict@12417; 109 dependencies@12420 = list 1 `{entry:{type:2,name:"main"},catalog:"fx"}`; 111 qname@12448 `["fx","main","items"]`; 200 table@12469 `items`; 201 columns@12477: id INTEGER, name VARCHAR, price DECIMAL(10,2) (LogicalTypeInfo DECIMAL width10 scale2); CreateInfo term 12571; entry fields 101 table_pointer@12573 `{block_pointer 0x0300000000000000 (slot3), offset 110}`, 102 total_rows@12591=3, 103 index_pointers@12594 count0, 104 index_storage_infos@12597 count0, 105 next_row_id@12600=3; entry end 12603 |
| 3 | 3 VIEW | 12605 | 99@12605=3; type=3@12611; on_conflict@12614; 106 sql@12617 len64; 111 qname@12684 `["fx","main","items_v"]`; 200 view_name@12707 `items_v`; 202 types@12717 `[INTEGER,VARCHAR]`; 203 query starts@12730 (payload 12733, occupies logical 420..590 = files 12733..13902, **not decoded**); 204 names@13903 `["id","name"]` (bytes `cc 00 02 02 69 64 04 6e 61 6d 65`); terminators at 13914/13916/13918 (CreateViewInfo, entry, root); slot 6 zero padding after |

The catalog stream is 3 slots × 240 bytes: slot 0 (12304..12543), slot 1
(12552..12791), slot 6 (13792..14031); slots 2–5 hold column/table metadata and slot 7
the free list.

### 5.3 Table metadata and data (PROBE)

- Table metadata starts slot 3 offset 110 = file **13150**, chain slot3→4→5, 618 bytes,
  ends 13705 (padding to 13783). TableStatistics: field 100 at 13150 count 3; columns
  start 13153 (id), 13279 (name), 13430 (price); end 13566. Values:
  - id: has_null=false, has_no_null=true, distinct_count=3, numeric min=1 max=3;
    distinct {3,3,HLL_V2 64B}.
  - name: has_null=false, has_no_null=true, distinct_count=3, packed_field=10927
    (0x2AAF), min "alpha", max "gamma", min_len=5, max_len=5, max_string_length=5,
    min_string_length=4, total_string_length=14, has_unicode=false; min_max bytes
    `616c7068610000000000000067616d6d6100000000000000`; distinct {3,3,HLL_V2 64B}.
  - price: has_null=true, has_no_null=true, distinct_count=2, numeric min=1234
    max=5678 (DECIMAL(10,2) scale 2); distinct {3,3,HLL_V2 64B}.
  - field 101 table_sample at 13566: type=1 RESERVOIR_SAMPLE, sample_count=2048,
    base_reservoir_sample.min_weight_threshold=0.0; ends 13592.
  - raw `row_group_count` at **13595** = 1 (bytes `01 00 00 00 00 00 00 00`).
- RowGroup at 13603: row_start 0@13603, tuple_count 3@13606, data_pointers count3@13609
  → `[slot2 off8, slot2 off113, slot2 off237]`, delete_pointers count0@13661,
  has_metadata_blocks true@13664, extra_metadata_blocks `[0x0300000000000000]`@13667,
  has_per_column true@13679, per_column `[0x8000000000000002 marker col2,
  0x0300000000000000 slot3]`@13682, terminator 13704.
- Column metadata streams (slot 2/3):
  - id @file 12800: main {tuple_count3, block1 off0, comp1, stats min1/max3, byte_size12};
    validity child {tuple_count3, block -1, comp2 Constant, has_null=false,
    byte_size256}; PCD end 12903.
  - name @12905: main {tuple_count3, block1 off16, comp15 DICT_FSST, stats string,
    byte_size56}; validity Constant {byte_size0}; PCD end 13027.
  - price @13029: main {tuple_count3, block1 off72, comp3 RLE, stats min1234/max5678,
    byte_size28}; validity {block1 off104, comp1 Uncompressed, has_null=true,
    byte_size256}; PCD end 13148.
- Data block 1 payload starts **28680** (checksum at 28672):
  - `+0` id: `01 00 00 00 02 00 00 00 03 00 00 00`.
  - `+16` name DICT_FSST: header `0e 00 00 00` dict_size14, `04 00 00 00` dict_count4,
    `00` mode0, `03` string_lengths_width3, `02` indices_width2, pad, `00 00 00 00`
    symbol_table_size0; dict `alphabetagamma` at +32 (14B + pad to +48); lengths at
    +48 `28 0b 00 00 00 00 00 00 00 00 00 00` → `[0,5,4,5]`; align +64; indices at +64
    `39 00...` → `[1,2,3]`; segment 56 bytes ends +72.
  - `+72` price RLE: u64 rle_count_offset=24; int64 values 1234, 5678 at +80/+88; u16
    counts 1,2 at +96; segment 28 bytes ends +100.
  - `+104` price validity: `fb ff ff ff ff ff ff ff` (bits 0,1 valid, bit2 NULL; 8-byte
    word; segment allocated 256 bytes to block end/partial manager).
- Decoded raw rows: `[1,'alpha',1234]`, `[2,'beta',5678]`, `[3,'gamma',None]`; formatting
  DECIMAL(10,2) gives `12.34`, `56.78`, NULL — exactly matching the 2.0.1 oracle and
  MANIFEST `expected_output`. This proves catalog parse (table/columns/types), table
  stats parse (v2 string + HLL V2 + sampling), row-group/PCD/DataPointer parse, and
  Uncompressed/Constant/RLE/DICT_FSST decode for this fixture.

### 5.4 Free list (PROBE)

Slot 7 at 14032: next ptr `ff..`; data at 14040: free list count 0, multi-use count 1
(block 1, usage 4), metadata block count 1 (block 0, free mask 0xffffffffffffff00 =
slots 8..63 free). Matches header `free_list = slot 7` and 2 allocated blocks.

### 5.5 What is source-only vs probe-proven

| Area | Evidence |
|---|---|
| Header 999/69, block layout, metadata slots, free list, catalog schema/sequence/table, v2 CreateInfo qname/dependencies/next_row_id, v2 table/string stats, row groups, per-column metadata blocks, DataPointers, Uncompressed/Constant/RLE/DICT_FSST decode | PROBE + SOURCE |
| v1 vs v2 metadata diffs, LogicalTypeInfo, constraints/views/sequences/type/index/macro/trigger fields, deletion record format, WAL format/checks, checkpoint/WAL swap, encryption fields | SOURCE only unless noted |
| View SELECT AST payload (`field 203`), other codecs, non-empty delete_pointers, WAL file, encrypted file, indexes, nested types, constraints/comments/tags/generated cols, non-default block sizes, multiple row groups/tables/schemas | UNVERIFIED on fixtures (not present/not decoded) |

---

## 6. Phased Blood implementation plan (P5, reader first)

Existing v1 modules (read-only baseline): `storage/duckdb_format.blood` (header, cursor,
catalog), `storage/duckdb_reader.blood` (stats, row groups, uncompressed/constant
decode), entrypoints `duckdb_list_tables`, `duckdb_table_schema`, `read_duckdb`. The v2
work should extend these modules or add `storage/duckdb_v2_*.blood`; wire public API
through `storage/storage.blood` later. Blood uses `bd.types.DbError` (`.Conversion`,
`.InvalidInput`, `.NotImplemented`, `.Io`), `std.bytes` little-endian loaders, whole-file
or ranged reads via `std.sys.Fs`.

### Phase R1 — v2 header + catalog + flat table metadata (reader slice) — ~1.5–2 days, ~500–700 LOC

1. Header/version gate: accept main version 999 with DB header field7=69 as v2; keep
   version 64..68 v1 path; reject >69 / 0 / unknown with clear error; validate checksums
   (optional `debug` flag) using ported `Checksum` (write once, shared with writer).
2. Metadata cursor: unchanged slot chain; explicitly track logical positions and slot
   boundaries (raw `u64` reads like `row_group_count` straddle slots). Read catalog root
   up to 4 entries; parse v2 `CreateInfo`:
   - fields 100,105,106,107(Value),108 tags,109 dependencies (new),110,111 QualifiedName;
   - table 200/201 columns, sequence 200..207, view 200/202/204 (skip 203 query as opaque
     for R1; keep offsets), schema 200 options skip.
   Parse table entry fields 101..105 incl. `next_row_id`; store `table_pointer`.
3. Table metadata: parse v2 `TableStatistics`/`BaseStatistics` (numeric + string v2
   fields 204/205/206/207 unpacked; legacy 200..204 fallback; HLL_V2/v1), table_sample
   skip, raw row_group_count, RowGroups fields 100..107; reconstruct `row_start` from
   cumulative `tuple_count`; resolve per-column metadata block pointers (bit63 marker +
   packed block/slot) if a column metadata stream crosses slots.
4. PCD/DataPointer: field 99 skip (error on VARIANT/GEOMETRY), 100 segment list, 101
   validity child, 102 unsupported nested; DataPointer 101..106 (ignore deleted 100 when
   reading old files; parse byte_size). Row-group deletes: reject non-empty
   `delete_pointers` in R1 (or R3).
5. Decode Uncompressed fixed (BOOL/i8..u64/f32/f64/DATE/TIME/TIMESTAMP/DECIMAL ≤18), RLE
   (new: needed by v2 fixture!), Constant, Uncompressed VARCHAR dict, Constant/Empty
   validity, raw validity bitset. Format values through existing `dck_map_type` /
   `format_value` (add scale formatting for DECIMAL raw ints if not already).
6. Verification: parse `tests/fixtures/v20/duckdb2_v2.duckdb` to rows equal to MANIFEST
   expected output; test header version 999 rejected by old path and accepted by new;
   add unit checks for header offsets 999/69, string packed field 10927, HLL V2 len 64.
   Exit gate: `read_duckdb`/list/schema returns items rows and types for v2 fixture; v1
   fixtures still pass existing suite.

### Phase R2 — remaining compression/validity codecs + flat types — ~4–7 days, ~1200–1800 LOC

- DICT_FSST (15) full modes: DICTIONARY, DICT_FSST + FSST_ONLY require embedding/porting
  FSST decoder (`fsst.h`/`duckdb_fsst_import`/`decompress`; license/port decision needed
  — bundle a small C-free FSST decoder or pull via std? check existing Blood deps).
- Dictionary (4), BitPacking (6) with group size 32, FSST (7), ZSTD (12, likely via
  `std.compress.zstd` if present), Chimp/Patas/ALP/ALPRD for floats, Roaring validity
  (defer/reject), Empty Validity handling.
- Flat type matrix from `LogicalTypeId` incl. DECIMAL widths up to 38 (needs P1 i128),
  TIMESTAMP_NS/S/MS/TZ, TIME_NS/TZ, BIT, BLOB, UUID, INTERVAL; nested LIST/ARRAY/STRUCT/
  MAP decoders for PCD child fields 102 / extra_data; VARIANT/GEOMETRY after P1.
- Deletion masks: read `delete_pointers`, parse RowVersionManager stream + ChunkInfoType/
  ValidityMask (section 4.1), filter rows. Reject deletes if R1 gate not yet ready.
- Fixtures: generate v2 files with each forced codec, deletes, multiple row groups
  (>122880 rows or small row-group config), nested types, comments/constraints/views
  with real queries, indexes. Oracle-compare every fixture.
- Exit gate: reader handles every v2 fixture whose types are supported; unsupported
  compression/types return named `NotImplemented` (never misparse).

### Phase W1 — v2 writer through DuckDB 2.0.1 cross-read — ~5–8 days, ~1000–1500 LOC

1. File creation: write MainHeader (version 999, flags 0, library/source strings maybe
   `"blood"/...`, random db_identifier 16B, zeros encryption), both DB headers
   (iteration 0, meta/free=-1, block_count 0, block_alloc_size configurable default
   262144 or 16384 for small tests, vector_size 2048, storage_compat 69); checksum each
   header.
2. Checkpoint writer: allocate metadata slots/blocks, write catalog root (v2 CreateInfo
   with field 109 deps, 111 QName, 105 next_row_id; emit schema/table/sequence/view
   entries in GetCatalogEntries order), write per-table TableStatistics (v2 string
   packing, HLL V2 or omit distinct if semantics allow; table_sample must be emitted or
   omitted as null — verify DuckDB accepts absent sample), RowGroup fields 104-107 with
   per-column metadata blocks, PCD/DataPointer with field 103 compression + 106 byte_size
   (set nonzero), valid stats, and segment payload blocks with block checksum. Easiest
   first writer: all fixed columns **Uncompressed** + validity Constant/Uncompressed,
   VARCHAR Uncompressed dictionary or DICT_FSST DICTIONARY mode; set `byte_size`
   correctly. Write free list stream (counts/multi-use/metadata masks) and alternate
   DB headers with iteration++.
3. Verify with oracle: DuckDB 2.0.1 `read_only=True` opens Blood-written file, lists
   table/view/sequence, returns expected rows/types/pragma_storage_info; round-trip
   Blood→DuckDB→Blood. Explicit test for DICT_FSST mode 0 and RLE encoding produced by
   writer (DuckDB accepts).
4. Writer must avoid `row_start` (deleted field 100) and write `next_row_id=total_rows`
   unless gaps introduced. On update/delete, either reject or rewrite table row groups
   (first writer can be create-only/append via full rewrite).
- Exit gate: DuckDB 2.0.1 reads Blood-written database with table/view/sequence; no
  state loss; checksums valid; `pragma_storage_info` shows expected compressions.

### Phase T1 — WAL/MVCC/checkpoint/recovery + indexes — ~8–15 days, ~2000–3000 LOC

- WAL append/read (header 98/101 version2, entry framing size+checksum, `serialize_wal`
  v2 entries, replay catalog + DML + ROW_GROUP_DATA; `.wal.checkpoint` swap and checkpoint
  marker; crash recovery header copy selection).
- Transaction layer (begin/commit/rollback, visibility, delete masks/VersionManager,
  undo for uncommitted updates) + checkpoint integration.
- ART index storage (`IndexStorageInfo` + FixedSizeAllocatorInfo; index checkpoint
  segments) and SQL `ATTACH/DETACH/USE`, temp/spill hooks. Deletion masks writer for
  committed deletes. `CHECKPOINT` / `FORCE CHECKPOINT`.
- Exit gate: P5 parity tests: DuckDB 2.0.1 ↔ Blood read/write for supported matrix,
  crash/recovery tests, concurrent-writer tests, index create/drop/reopen.

Sizing summary: reader R1+R2 ≈ 1700–2500 LOC (1–2 weeks); writer W1 ≈ 1000–1500 LOC
(1–1.5 weeks); WAL/MVCC/indexes T1 ≈ 2000–3000 LOC (2–3 weeks). These match the P5 XL
estimate only for a supported matrix; full 2.0 catalog/extensions/nested/encryption
remain extra lanes.

### Blockers and risks

- **FSST codec/ABI**: DICT_FSST modes 1/2 need a FSST decoder; decide whether to port
  DuckDB's `fsst` (C source in third_party) into Blood or implement/rely on a library.
  Fixture only exercises DICT_FSST mode 0 (dictionary), so R1 can ship without FSST.
- **128-bit DECIMAL/UHUGEINT/VARIANT/TUPLE**: P1 type-system work required before full
  v2 type matrix (`LogicalType` values; DECIMAL widths >18 physical INT128; stats
  `hugeint_t` varints; VARIANT `extra_data` PCD). R1 restricted to ≤18 digits.
- **View/query AST serialization**: v2 `SelectStatement` uses new `Literal` encoding
  (parser/expression serializer changes at V2_0_0) and generic `LogicalTypeInfo`; reading
  stage 204/203 to round-trip views requires implementing the P2 AST serializer, not just
  catalog CreateInfo. Current probe treats query as opaque. This blocks full view SQL
  preservation until P2 serializer shapes are fixed.
- **WAL/DML payloads**: source-only until WAL fixtures exist; `serialize_wal` changes are
  broad (qualified names, optional create infos, sequence last_value, alter payloads).
  Need generated WAL fixtures (crash/copy) before coding replay.
- **Writer compatibility with DuckDB 2.0.1**: must match v2 checks (e.g. VECTOR_INFO
  mask all-valid/all-invalid rejection, string stats packed bit widths, HLL v2 validity,
  byte_size nonzero, per-column metadata block pointers encoded as packed slot pointers
  not plain block ids, row-group stats table_sample expectations). Build a small
  oracle-driven write/read harness first; fail early on any mismatch.
- **Encryption**: out of scope; ensure flag rejects cleanly; block header 40 and WAL v3
  framing documented but unexercised.
- **Existing v1 reader**: `dck_open` does not validate version (audit §4.1); a v2 file
  currently fails deep in catalog parse. Gate patch must keep v1 tests green and avoid
  silently treating version 999 as v1.
- **Determinism**: fixture notes header bytes are randomized (db_identifier); tests must
  compare semantic output/checksums, not byte-identical files (except fixed fields).

---

## 7. Source files and URLs

Tag: `v2.0.1`, commit `8d78114e90a53823803660bf821f6073ac87da8c`
(`https://github.com/duckdb/duckdb/tree/v2.0.1`). Key paths (all under
`https://github.com/duckdb/duckdb/blob/v2.0.1/`):

- `src/storage/storage_info.cpp`, `src/include/duckdb/storage/storage_info.hpp`
- `src/common/storage_compatibility.cpp`, `src/include/duckdb/common/storage_compatibility.hpp`
- `src/storage/single_file_block_manager.cpp`, `src/include/duckdb/storage/single_file_block_manager.hpp`
- `src/storage/magic_bytes.cpp`, `src/storage/block.cpp`, `src/include/duckdb/storage/block.hpp`
- `src/common/checksum.cpp`, `src/include/duckdb/common/checksum.hpp`
- `src/storage/metadata/metadata_manager.cpp`, `metadata_writer.cpp`, `metadata_reader.cpp`,
  `src/include/duckdb/storage/metadata/metadata_manager.hpp`
- `src/common/serializer/binary_serializer.cpp`, `binary_deserializer.cpp`,
  `src/include/duckdb/common/serializer/{serializer,deserializer}.hpp`
- `src/storage/checkpoint_manager.cpp`, `src/include/duckdb/storage/checkpoint_manager.hpp`
- `src/storage/checkpoint/table_data_writer.cpp`, `table_data_reader.cpp`
- `src/storage/serialization/{serialize_create_info,serialize_dependency,serialize_types,serialize_constraint,serialize_storage,serialize_wal,serialize_nodes,serialize_parse_info,serialize_parsed_expression,serialize_query_node,serialize_tableref,serialize_statement}.cpp`
- `src/storage/table/{row_group,row_group_collection,column_data,standard_column_data,column_segment,column_checkpoint_state,table_statistics,chunk_info,row_version_manager,per_column_metadata_blocks}.cpp`
- `src/storage/statistics/{string_stats,numeric_stats,base_statistics,column_statistics}.cpp`,
  `src/include/duckdb/storage/statistics/string_stats.hpp`
- `src/storage/data_pointer.cpp`, `src/include/duckdb/storage/data_pointer.hpp`
- `src/common/types.cpp`, `src/common/logical_type_info.cpp`, `src/common/types/value.cpp`,
  `src/common/types/validity_mask.cpp`, `src/common/types/hyperloglog.cpp`,
  `src/include/duckdb/common/types.hpp`, `src/parser/qualified_name.cpp`
- `src/storage/write_ahead_log.cpp`, `src/storage/wal_replay.cpp`, `src/storage/storage_manager.cpp`,
  `src/include/duckdb/storage/wal_entry.hpp`, `src/include/duckdb/common/enums/wal_type.hpp`
- `src/storage/compression/rle.cpp`, `src/storage/compression/dict_fsst/{compression,decompression}.cpp`,
  `src/include/duckdb/storage/compression/dict_fsst/common.hpp`,
  `src/include/duckdb/common/bitpacking.hpp`, `src/function/compression_config.cpp`,
  `src/include/duckdb/common/enums/compression_type.hpp`
- Enums: `src/include/duckdb/common/enums/catalog_type.hpp`,
  `src/include/duckdb/parser/constraint.hpp`,
  `src/include/duckdb/parser/column_definition.hpp`,
  `src/include/duckdb/common/enums/on_create_conflict.hpp`,
  `src/include/duckdb/common/enums/view_security_type.hpp`,
  `src/include/duckdb/execution/reservoir_sample.hpp`

Comparison files fetched from tag `v1.5.5` for delta notes:
`src/storage/serialization/serialize_create_info.cpp`, `serialize_storage.cpp`,
`src/storage/table/{row_group,row_version_manager,chunk_info}.cpp`,
`src/storage/statistics/string_stats.cpp`, `src/storage/single_file_block_manager.cpp`,
`src/include/duckdb/common/bitpacking.hpp`.

Scratch artifacts used for evidence (not repo files): `/tmp/v2_inspect.py`,
`/tmp/checksum_check.py`, `/tmp/freelist.py`, `/tmp/slotmap.py`, `/tmp/oracle_probe.py`,
`/tmp/v2_out2.txt`, `/tmp/catalog_dump.txt`.

---

## 8. Unverified / open items

1. **View query AST (field 203)**: fixture span located (file 12733..13902) but not
   decoded; v2 `SelectStatement`/`ParsedExpression` encoding (new `Literal` field 201,
   `LogicalTypeInfo`, CTE/tableref changes) is source-read only. View SQL/types verified
   by oracle, not by probe wire parse.
2. **Deletion/row-version metadata**: exact format from `chunk_info.cpp` /
   `row_version_manager.cpp`; no fixture with `delete_pointers` was parsed. In particular
   `ValidityMask::Write` index-array vs bitmask branch and `ChunkInfoType` 0/1/2 were not
   exercised.
3. **WAL**: no `.wal`/`.wal.checkpoint` fixture; header fields and entry framing from
   source only. WAL replay state machine and DML entry payloads not decoded.
4. **Encryption**: unencrypted fixture only; block header 40, canary/IV/tag layout and
   WAL v3 framing source-only; not implemented/rejected in probes.
5. **Indexes/ART**: empty index lists only; `IndexStorageInfo`/FixedSizeAllocatorInfo
   source-only; `root_block_pointer` legacy path not exercised.
6. **Non-default layouts**: only `BLOCK_SIZE 16384`, one row group, one schema/table,
   unencrypted, no deletes, no indexes, no comments/tags/constraints/generated columns,
   no nested types/VARIANT/GEOMETRY/TUPLE/ENUM/ARRAY, no sequences with non-null
   last_value, no view column comments/security_type, no non-default compression
   (`Dictionary`, `FSST`, `BitPacking`, `ZSTD`, float codecs, `Roaring`, `Empty
   Validity`). Default 256 KiB block layout (`metadata_block_size=4088`) not physically
   probed (same formula).
7. **String stats truncation/edge cases**: fixture strings are short (len 4/5 < 12) and
   exact; truncated min/max flags, `min_string_length` sentinel, and no-min/max cases
   were not probed. Legacy string stats (files < V2_0_0) were not read with the v2 parser.
8. **`byte_size` semantics**: observed values include `0` and `256` for Constant validity
   segments (id validity 256, name validity 0, price validity 256); source sets
   `segment_size` and treats `!byte_size` as legacy, but why the fixture's Constant
   segments differ is not explained by probing. Use `byte_size` only as an optimization
   hint; validate against `tuple_count`/stats.
9. **Fixtures' view/table sample**: `table_sample.sample_count=2048` with
   `base_reservoir_sample.min_weight_threshold=0.0` was parsed and skipped; reservoir
   weights/chunk payload path unverified.
10. **Cross-version write compatibility**: v2.0.1 accepting a Blood-written file is
    planned (W1) but not yet demonstrated; DuckDB checks beyond those documented (e.g.
    per-column metadata uniqueness, free list consistency, `VerifyBlocks`) may surface
    during writer tests.
