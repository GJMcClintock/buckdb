# DuckDB `.duckdb` storage format — implementation spec for bloodduck (v0.2 item 9)

Scope: read real DuckDB single-file databases. Targets DuckDB **v1.4.x** and **v1.5.x**
(checked against source tags `v1.4.0` = `b8a06e4a2267` and `v1.5.5` = `d8cdaa33fd`).
References below are relative to the DuckDB repo (`src/...`, `src/include/duckdb/...`).

Status in this repo:

- **Verified working**: stdlib-only prototype `tests/duckdb_proto/reader.py` parses the
  header, active DB header, metadata chain, catalog stream (tables, column names, DuckDB
  logical types), table stats/row-group/column metadata, and decodes rows for
  `Uncompressed` and `Constant` segments (fixed width, VARCHAR dictionary+overflow,
  validity bitsets). `probe.py` checks every fixture against duckdb-python: **8/8 PASS**
  (1.4.0 and 1.5.5).
- Validation output (`/usr/bin/python3 tests/duckdb_proto/probe.py`):

  ```
  PASS basic_140.duckdb (duckdb-python .venv-gt)      PASS basic_155.duckdb (duckdb-python .venv)
  PASS constant_140.duckdb (duckdb-python .venv-gt)   PASS constant_155.duckdb (duckdb-python .venv)
  PASS types_140.duckdb (duckdb-python .venv-gt)      PASS types_155.duckdb (duckdb-python .venv)
  PASS uncompressed_140.duckdb (duckdb-python .venv-gt) PASS uncompressed_155.duckdb (duckdb-python .venv)
  8/8 fixtures passed
  ```

  `reader.py fixtures/basic_140.duckdb --rows` and `basic_155.duckdb --rows` both print
  `table t (3 rows): a INTEGER, b VARCHAR, c DOUBLE` and rows
  `(1, 'one', 1.5)`, `(2, None, -2.25)`, `(3, 'three', 3.125)`.
- **Specced only**: all other compression algorithms, deletes/MVCC, indexes, nested types
  (LIST/STRUCT/MAP/ARRAY), constraints/views/other catalog entries, serialization
  compatibility > 1 extras (mostly routed to clear errors).
- Fixtures used (all generated with `gen_fixtures.py`, default
  `storage_compatibility_version = v0.10.2`, `BLOCK_SIZE 16384`, under 50 KiB each):

| fixture | bytes | file version @12 | serialization compat | source id | contents |
|---|---:|---:|---:|---|---|
| `fixtures/basic_140.duckdb` | 45056 | 64 | 1 | `b8a06e4a22` | `t(a INTEGER, b VARCHAR, c DOUBLE)`, 3 rows incl. NULL |
| `fixtures/basic_155.duckdb` | 45056 | 64 | 1 | `d8cdaa33fd` | same, duckdb 1.5.5 |
| `fixtures/uncompressed_140.duckdb` | 45056 | 64 | 1 | `b8a06e4a22` | same with `SET force_compression='uncompressed'` |
| `fixtures/uncompressed_155.duckdb` | 45056 | 64 | 1 | `d8cdaa33fd` | same |
| `fixtures/constant_140.duckdb` | 28672 | 64 | 1 | `b8a06e4a22` | `k(a INTEGER, b INTEGER)` all rows `(7,42)` → Constant segments |
| `fixtures/constant_155.duckdb` | 28672 | 64 | 1 | `d8cdaa33fd` | same |
| `fixtures/types_140.duckdb` | 45056 | 64 | 1 | `b8a06e4a22` | `ty(bo BOOLEAN, si SMALLINT, dt DATE, ts TIMESTAMP, dec DECIMAL(10,2))`, row + all-NULL row, uncompressed |
| `fixtures/types_155.duckdb` | 45056 | 64 | 1 | `d8cdaa33fd` | same |

Regenerate with
`/home/garrett/workspace/goose/.venv-gt/bin/python tests/duckdb_proto/gen_fixtures.py && /home/garrett/workspace/cfbdlt/.venv/bin/python tests/duckdb_proto/gen_fixtures.py`.

## 0. Storage versions and versions observed

`src/storage/storage_info.cpp`:

- `VERSION_NUMBER = 64`; `v1.4.0`: readable range 64..67; `v1.5.5`: readable range 64..68.
- Mapping `storage_version_info[]`: v0.9.x–v1.1.x → 64; v1.2.x → 65; v1.3.x → 66;
  v1.4.x → 67; v1.5.x → 68. v1.4.0 `VERSION_NUMBER_UPPER=67`, v1.5.5 `=68`.
- `serialization_version_info[]`: default compat is **`v0.10.2` → serialization version 1**
  on both 1.4.0 and 1.5.5; `v1.4.0 → 6` (latest in 1.4), `v1.5.0+ → 7` (latest in 1.5).
- A freshly created database with default settings from **either** 1.4.0 or 1.5.5 writes
  file header `version = 64` and `DatabaseHeader.serialization_compatibility = 1`.
  Our fixtures therefore have **64** at offset 12.
- `SET storage_compatibility_version='latest'` before `ATTACH`/creation produces:
  1.4.0 → header version **67**, serialization compat 6; 1.5.5 → header version **68**,
  serialization compat 7. Verified in scratch: both still parse catalog/row groups with the
  prototype, but VARCHAR is then compressed with `DICT_FSST` (15) and row groups include
  the new fields 104/105 (`has_metadata_blocks`, `extra_metadata_blocks`). This explains the
  goose note of seeing storage versions 64 and 68: 64 is default compat, 68 is the 1.5.x
  latest-format version.

## 1. File header and blocks

Source: `src/storage/single_file_block_manager.cpp` (`MainHeader`, `DatabaseHeader`,
`SingleFileBlockManager`), `src/include/duckdb/storage/storage_info.hpp`,
`src/storage/magic_bytes.cpp`, `src/common/checksum.cpp`.

### 1.1 Layout

```
0x0000  MainHeader page, 4096 bytes (FILE_HEADER_SIZE)
          0x0000 u64   checksum of bytes [8 .. 4096)
          0x0008 "DUCK" (4 bytes magic)
          0x000c u64   storage/version number (64 default, 67=1.4 latest, 68=1.5 latest)
          0x0014 u64[4] flags (flags[0] bit 0 = encrypted database)
          0x0034 char[32] library git description ("v1.4.0" etc., zero padded)
          0x0054 char[32] source id (git hash, zero padded)
          0x0074 u8[8]  encryption metadata (zeros when unencrypted)
          0x007c u8[16] database identifier (zeroed until version >= 67 or encrypted)
          0x008c u8[8]  encrypted canary (zeros when unencrypted)
          rest zeros
0x1000  DatabaseHeader copy 1, 4096 bytes
0x2000  DatabaseHeader copy 2, 4096 bytes
0x3000  Block 0, block_alloc_size bytes (BLOCK_START = 3 * 4096 = 12288)
        ...
        Block b at BLOCK_START + b * block_alloc_size
```

Magic check used by DuckDB: compare 4 bytes at file offset 8 to `"DUCK"`
(`MainHeader::MAGIC_BYTE_OFFSET = 8`). Encrypted files set `flags[0] & 1`; unsupported here.

Each DatabaseHeader copy starts with its own 8-byte checksum, then at `base + 8`:

| offset in header (from base) | field | notes |
|---:|---|---|
| +8 | `iteration` u64 | increments per checkpoint; active header = larger iteration |
| +16 | `meta_block` u64 | packed MetaBlockPointer.block_pointer of catalog root |
| +24 | `free_list` u64 | packed MetaBlockPointer.block_pointer of free list (or -1) |
| +32 | `block_count` u64 | number of allocated blocks |
| +40 | `block_alloc_size` u64 | 0 ⇒ default 262144; otherwise power of two 16384..262144 |
| +48 | `vector_size` u64 | 0 ⇒ 2048 (`STANDARD_VECTOR_SIZE`); must equal build value |
| +56 | `serialization_compatibility` u64 | written always; if file version == 64 readers use 1 |

Observed for `uncompressed_140.duckdb`: `iteration=1, meta_block=0,
free_list=0x2b00000000000000 (= block 0, metadata slot 43), block_count=2,
block_alloc_size=16384, vector_size=2048, serialization_compatibility=1`; copy 2 is the
stale prior header (`iteration=0, meta_block=-1, free_list=-1, block_count=0`).
Use the copy with the higher `iteration` (DuckDB alternates the two on each header write).

Constants (`storage_info.hpp`): `DEFAULT_BLOCK_ALLOC_SIZE = 262144` (256 KiB),
`DEFAULT_BLOCK_HEADER_SIZE = 8`, `DEFAULT_BLOCK_SIZE = 262136`,
`DEFAULT_ROW_GROUP_SIZE = 122880`, `DEFAULT_VECTOR_SIZE = 2048`,
`MIN_BLOCK_ALLOC_SIZE = 16384`, `MAX_BLOCK_ALLOC_SIZE = 262144`,
`FILE_HEADER_SIZE = 4096`, `BLOCK_START = 3 * FILE_HEADER_SIZE = 12288`.

### 1.2 Blocks and checksum

Block `b` occupies `[BLOCK_START + b*block_alloc_size, +block_alloc_size)`. Its first 8 bytes
are the block checksum; the **payload** starts at `+8` and has `block_size =
block_alloc_size - 8` bytes. All data/metadata offsets (`BlockPointer.offset`,
`DataPointer.block_pointer.offset`, metadata slot bases) are relative to the payload start
(file offset `BLOCK_START + b*block_alloc_size + 8`).

`Checksum(uint8_t *buf, size_t n)` in `src/common/checksum.cpp`: seed 5381; XOR
`x * 0xbf58476d1ce4e5b9` (mod 2^64) for each little-endian u64 word; remainder < 8 bytes
uses `ChecksumRemainder` (Murmur2-64 with M=0xc6a4a7935bd1e995, SEED=0xe17a1465).
Verified in Python against fixture blocks 0 and 1. A reader can skip verification (v1) but
the formula is simple enough to check header/blocks in debug mode.

## 2. Metadata blocks and MetaBlockPointer

Sources: `src/storage/metadata/metadata_manager.cpp`, `metadata_writer.cpp`,
`metadata_reader.cpp`, `src/include/duckdb/storage/metadata/metadata_manager.hpp`,
`src/include/duckdb/storage/block.hpp`.

- `metadata_block_size = AlignValueFloor((block_alloc_size - 8) / 64)` where
  `AlignValueFloor<T,8>(n) = (n / 8) * 8`. Default 256 KiB file → 4088 bytes; our 16 KiB
  fixtures → `(16376 / 64) = 255 → 248` bytes.
- Each data block holds `METADATA_BLOCK_COUNT = 64` metadata slots of
  `metadata_block_size` bytes (`slot_base = payload + slot * metadata_block_size`).
- Slot layout: first 8 bytes = packed **next slot pointer** `u64` (`0xFFFF...` if none),
  then metadata bytes. Usable payload per slot = `metadata_block_size - 8` (240 bytes for
  16 KiB blocks, 4080 for 256 KiB blocks). `MetadataWriter` starts at offset 8 of the slot
  and writes continuously; when the slot fills it allocates another slot (possibly another
  block) and stores the new slot's packed pointer in the old slot's first 8 bytes.
- `MetaBlockPointer` wire object: field 100 `block_pointer` (u64 varint, default 0 omitted),
  field 101 `offset` (u32 varint, default 0 omitted), terminator `0xFFFF`.
  Packed `block_pointer = block_id | (slot_index << 56)`; `block_id = block_pointer &
  0x00FFFFFFFFFFFFFF`, `slot_index = block_pointer >> 56`.
- Stream start rule (`MetadataReader`): for pointer `(block_pointer, offset)`, pin slot
  `(block_id, slot_index)`; the next-slot link is at `slot_base`; data begins at
  `slot_base + max(offset, 8)`. When reading past slot end, follow the link and continue at
  offset 8 of the next slot. The root catalog pointer is `(DatabaseHeader.meta_block, 0)` so
  root data starts at slot 0 offset 8 (file offset 12304 in our fixtures).
- Raw non-varint writes (`WriteStream::Write<uint64_t>`) can straddle a slot boundary; e.g.
  `row_group_count` in `uncompressed_140.duckdb` starts at file offset 22708 (4 bytes left
  in slot 41, then 8-byte slot-42 next pointer at 22712, then the remaining 4 bytes at
  22720). A reader must treat the slot chain as one logical byte stream.
- `BlockPointer` wire object (points at data block payload): field 100 `block_id` (signed
  varint; -1 = invalid/no block), field 101 `offset` (varint default 0), terminator.
- Free list: when non-empty `DatabaseHeader.free_list` points to a metadata stream written
  by `FreeListBlockWriter` (`count u64, block ids..., multi-use map, MetadataManager block
  info`); not needed to read live tables. Observed in fixture = slot 43 of block 0.
- Checkpoint iteration: header copy with max `iteration` is active; ignore the other.

## 3. Binary serialization and catalog stream

Sources: `src/common/serializer/binary_serializer.cpp`, `binary_deserializer.cpp`,
`src/include/duckdb/common/serializer/{serializer,deserializer,encoding_util}.hpp`,
`src/storage/checkpoint_manager.cpp`, `src/storage/serialization/serialize_create_info.cpp`,
`serialize_nodes.cpp` (`ColumnDefinition`, `ColumnList`, `LogicalType`),
`serialize_types.cpp` (`ExtraTypeInfo`, `DecimalTypeInfo`),
`src/include/duckdb/common/types.hpp` (`LogicalTypeId`), `common/enums/catalog_type.hpp`.

### 3.1 Wire primitives

- **Field id**: raw little-endian `u16` (`field_id_t`). Object ends with `0xFFFF`
  (`MESSAGE_TERMINATOR_FIELD_ID`). Object begin writes no bytes.
- **Optional/default property**: omitted entirely if default (unless serialization option
  `serialize_default_values`); readers peek the next field id to detect presence.
- **Bool**: one raw byte (0/1). **char/float/double**: raw little-endian 1/4/8 bytes.
- **Integers (all widths) and enums**: LEB128; unsigned for unsigned types/enums, **signed
  LEB128** for signed integers (e.g. `block_id_t`, int32/int64 stats values). Enums are
  serialized as their underlying integer (`serialize_enum_as_string=false`).
- **String**: ULEB128 length + UTF-8 bytes. **Data pointer** (`WriteDataPtr`): ULEB128
  length + raw bytes.
- **List**: ULEB128 count + elements (no end marker). `vector<bool>` also count + bytes.
- **Nullable/shared/unique pointer**: one byte present flag, then object/value if present.
  Objects with `Serialize` are wrapped in object-begin/end only when written through
  `WriteValue`; `WriteProperty` writes field id first.
- **Raw stream writes** (e.g. `WriteStream::Write<uint64_t>` in `FinalizeTable`) are fixed
  8-byte little-endian, not varints.

Serialization compatibility gates (`SerializationOptions(AttachedDatabase&)`):

- `ShouldSerialize(2)`: dependencies in `CreateInfo` (field 109); absent at default compat 1.
- `ShouldSerialize(3)`: HyperLogLog V2; compat 1 writes legacy HLLV1 blob ("HYLL" magic).
- `ShouldSerialize(6)`: RowGroup fields 104/105 (`has_metadata_blocks`,
  `extra_metadata_blocks`); absent at compat 1, present at latest 1.4/1.5.

### 3.2 Catalog root

`SingleFileCheckpointWriter::CreateCheckpoint` / `CheckpointReader::LoadCheckpoint`:

```
root object:
  field 100 "catalog_entries"  list: ULEB128 count, then count entry objects
  terminator 0xFFFF
entry object:
  field 99  catalog_type (enum: 1=TABLE_ENTRY, 2=SCHEMA_ENTRY, 3=VIEW_ENTRY,
                          4=INDEX_ENTRY, 6=SEQUENCE_ENTRY, 8=TYPE_ENTRY,
                          25..31 functions/macros, ...)
  field 100 nullable flag (u8 1) + CreateInfo object (schema or table etc.)
  -- tables only, written after the table object:
  field 101 "table_pointer"    MetaBlockPointer object
  field 102 "total_rows"       u64 varint
  field 103 "index_pointers"   list<BlockPointer> (empty)
  field 104 "index_storage_infos" list<IndexStorageInfo>
          (1.4 omits when empty; 1.5.5 writes field 104 + count 0)
  terminator 0xFFFF
```

Catalog `CreateInfo` common fields (`serialize_create_info.cpp`), in order:

| field | name | type |
|---:|---|---|
| 100 | type | `CatalogType` enum (varint) |
| 101 | catalog | string (optional; "fx" for our attached DB, empty for in-memory/default) |
| 102 | schema | string (e.g. "main") |
| 103 | temporary | bool (optional) |
| 104 | internal | bool (optional) |
| 105 | on_conflict | enum varint (always written) |
| 106 | sql | string (optional) |
| 107 | comment | `Value` (optional; unsupported in prototype if present) |
| 108 | tags | map<string,string> list (optional; each item object fields 0 key, 1 value) |
| 109 | dependencies | `LogicalDependencyList` (optional; serialization >= 2) |
| — | subtype fields follow | |

`CreateSchemaInfo`: no extra fields (`schema` name came from common field 102;
`CreateSchemaInfo::Serialize` only serializes `CreateInfo`).

`CreateTableInfo`:

| field | name | type |
|---:|---|---|
| 200 | table | string (resolved logical column names follow separately) |
| 201 | columns | `ColumnList` object: field 100 = list of `ColumnDefinition` objects |
| 202 | constraints | list<Constraint> (optional; not supported in prototype if present) |
| 203 | query | `SelectStatement` nullable (optional; only CTAS-like) |

`ColumnDefinition` (`serialize_nodes.cpp`):

| field | name | type |
|---:|---|---|
| 100 | name | string |
| 101 | type | `LogicalType` object |
| 102 | expression | nullable ParsedExpression (optional; generated columns) |
| 103 | category | `TableColumnType` enum (0=STANDARD, 1=GENERATED) |
| 104 | compression_type | `CompressionType` enum (0=AUTO default; user column option) |
| 105 | comment | Value (optional) |
| 106 | tags | map (optional) |

`LogicalType`:

```
LogicalType object:
  field 100 id (LogicalTypeId enum varint)
  field 101 nullable ExtraTypeInfo object (optional; absent for simple types)
  terminator 0xFFFF
ExtraTypeInfo object:
  field 100 type (ExtraTypeInfoType: 1 GNERIC, 2 DECIMAL_TYPE_INFO, 3 STRING_TYPE_INFO,
                 4 LIST_TYPE_INFO, 5 STRUCT_TYPE_INFO, 6 ENUM_TYPE_INFO, ...)
  field 101 alias string (optional)
  field 103 extension_info (optional; unsupported)
  -- DECIMAL_TYPE_INFO (type 2):
  field 200 width (u8 varint), field 201 scale (u8 varint)
  terminator 0xFFFF
```

`LogicalTypeId` values and storage mapping (`src/include/duckdb/common/types.hpp`):

| id | type | physical (bytes) | bd.types |
|---:|---|---|---|
| 10 | BOOLEAN | BOOL / 1 | `.Boolean` |
| 11/12/13/14 | TINYINT/SMALLINT/INTEGER/BIGINT | INT8/16/32/64 | `.TinyInt/.SmallInt/.Integer/.BigInt` |
| 50 | HUGEINT | INT128 (16) | `.HugeInt` (Value lacks i128; v1 skip/limit) |
| 28/29/30/31 | UTINYINT/USMALLINT/UINTEGER/UBIGINT | UINT8/16/32/64 | corresponding unsigned variants |
| 22/23 | FLOAT/DOUBLE | 4/8 | `.Float/.Double` |
| 21 | DECIMAL(p,s) | p≤4 INT16, p≤9 INT32, p≤18 INT64, else INT128 | `.Decimal { width, scale }` |
| 25/24/26 | VARCHAR/CHAR/BLOB | VARCHAR | `.Varchar/.Blob` |
| 15/16/19 | DATE/TIME/TIMESTAMP | INT32 days / INT64 micros / INT64 micros | `.Date/.Time/.Timestamp` |
| 27 | INTERVAL | INTERVAL (16 bytes: i32 months, i32 days, i64 micros) | `.Interval` |
| 54 | UUID | INT128 | `.Uuid` |
| 17/18/20/32/34/35 | TIMESTAMP_SEC/MS/NS/TZ, TIME_TZ/NS | various | not in bd.types v1 |
| 100/101/102/103/104/107/108/109 | STRUCT/LIST/MAP/TABLE/ENUM/UNION/ARRAY/VARIANT | nested | skip v1 |

Notes: catalog names are stored as UTF-8 strings exactly as written (DuckDB folds
unquoted identifiers to lowercase at parse time; quoted identifiers keep case). Column
names/types are inside CreateTableInfo → columns; table name is property 200. Table entries
also carry `table_pointer` and `total_rows` outside the CreateTableInfo object.

1.5.x diff observed: field 104 (empty `index_storage_infos` list) is always written;
otherwise the catalog stream for flat tables is identical. Our prototype handles empty 104;
non-empty index storage infos are not supported.

## 4. Table data metadata: row groups and column segments

Sources: `src/storage/checkpoint/table_data_writer.cpp`, `table_data_reader.cpp`,
`src/storage/table/row_group.cpp`, `column_data.cpp`, `column_segment.cpp`,
`src/storage/serialization/serialize_storage.cpp` (`DataPointer`, `MetaBlockPointer`,
`BlockPointer`, `IndexStorageInfo`), `src/storage/statistics/*.cpp`,
`src/include/duckdb/storage/data_pointer.hpp`.

### 4.1 Table metadata stream (from catalog `table_pointer`)

Order written by `SingleFileTableDataWriter::FinalizeTable` and `RowGroup::Checkpoint`:

1. **TableStatistics** object: field 100 `column_stats` = list (one per logical non-generated
   column, same order as catalog). Each element is `shared_ptr<ColumnStatistics>`:
   nullable flag (1) + object `{field 100 statistics BaseStatistics, optional field 101
   distinct shared_ptr<DistinctStatistics>, terminator}`.
   - `BaseStatistics`: field 100 `has_null` bool, 101 `has_no_null` bool, 102
     `distinct_count` varint, 103 `type_stats` object; terminator.
     - `type_stats` for numeric physical types: field 200 object (carries **min** value; tag
       name is "max" in source), field 201 object (carries **max**; tag "min"). Each value
       object = field 100 `has_value` bool, optional field 101 `value` (types: bool=u8,
       signed/unsigned ints=LEB128, float/double raw, HUGEINT = signed hi varint + lo
       unsigned varint). BIT/VALIDITY uses BASE_STATS → empty type_stats object.
     - For VARCHAR: field 200 min (data ptr: varint count=8 + 8 bytes), field 201 max (same),
       202 `has_unicode` bool, 203 `has_max_string_length` bool, 204 `max_string_length`
       varint.
   - `DistinctStatistics`: field 100 `sample_count` varint, 101 `total_count` varint, 102
     optional `unique_ptr<HyperLogLog>` (nullable flag + object fields 100 `type` enum, 101
     `data` data-ptr; HLLV1 blob starts with "HYLL"). Present even for 3-row fixtures
     (~3 KB per column) — this is why metadata spans dozens of 248-byte slots.
   - TableStatistics may have field 101 `table_sample` (`BlockingSample`: field 100
     BaseReservoirSampling `{100 varint next_index_to_sample, 101 raw double
     min_weight_threshold, 102/103 varint}`, 101 SampleType enum, 102 destroyed bool,
     200 sample_count/sample_percentage, 201 optional ReservoirChunk); observed as present
     with `sample_count=2048` and null chunk; tables can be skipped/parsing needed to reach
     the next bytes.
2. **row_group_count**: raw `u64` little-endian (8 bytes, `WriteStream::Write<uint64_t>`).
   This can straddle metadata slots.
3. `row_group_count` **RowGroup** objects:

```
RowGroup object:
  field 100 row_start   u64 varint
  field 101 tuple_count u64 varint
  field 102 data_pointers list<MetaBlockPointer>  -- one per logical column
  field 103 delete_pointers list<MetaBlockPointer>
  field 104 has_metadata_blocks bool        (serialization >= 6 only)
  field 105 extra_metadata_blocks list<u64> (serialization >= 6 only)
  terminator 0xFFFF
```

Row group order = ascending `row_start`. Deletes: non-empty `delete_pointers` means row
version/delete data exists (`RowVersionManager::Checkpoint`); v1 reader should reject
tables with non-empty deletes or apply delete masks later.

### 4.2 Column metadata (`PersistentColumnData`)

For column `c`, open metadata stream at `RowGroup.data_pointers[c]`:

```
PersistentColumnData:
  field 100 data_pointers list<DataPointer>  (main column segments; omitted if empty)
  field 101 validity: PersistentColumnData   (physical BIT child; always written for
                                               regular columns; itself has field 100 list)
  field 102 child_column/list<sub_columns>   (LIST/ARRAY child or STRUCT children; unsupported)
  terminator 0xFFFF
```

`DataPointer`:

| field | name | wire |
|---:|---|---|
| 100 | row_start | u64 varint (optional default 0) |
| 101 | tuple_count | u64 varint (optional default 0) |
| 102 | block_pointer | BlockPointer object: 100 block_id signed varint, 101 offset varint |
| 103 | compression_type | CompressionType enum varint (always written) |
| 104 | statistics | BaseStatistics object for the column type (for validity: BIT/VALIDITY stats) |
| 105 | segment_state | optional nullable object (only for algorithms with state: uncompressed string overflow block list, ZSTD); field 1 blocks list in `SerializedStringSegmentState`, else struct-specific (`DataPointer::Deserialize` sets CompressionType context) |

`BlockPointer.block_id = -1` (invalid) is used by Constant segments (no payload block).
Segment payload location when `block_id >= 0`:
`file_offset = 12288 + block_id * block_alloc_size + 8 + data_pointer.block_pointer.offset`.

`ColumnData::Serialize` emits one `DataPointer` per segment in the segment tree. Multiple
segments per column can exist when the row group exceeds one block or for strings; each
carries `row_start` (absolute table row) and `tuple_count`. Segment offsets are 8-byte
aligned and packed by `PartialBlockManager` (`src/storage/partial_block_manager.cpp`,
max partial block size 80% of block size; segments get arbitrary aligned offsets, gaps are
normal). Segment bytes must be read only within `tuple_count` rows; padding can contain
0xFF/zeros (e.g. validity region in fixture).

### 4.3 Reading rows

For each row group: for each column `c`, decode main `data_pointers` and validity child
`children[0].data_pointers`; concatenate segments in order; row `i` valid iff validity bit
`i == 1` (if no validity child / empty pointer list treat as all valid or all null per
stats; in practice validity always present). Values at invalid rows are NULL regardless of
payload (payload under nulls may be stale/dictionary placeholder). Then `format` per
logical type for display (DuckDB display: DATE days→YYYY-MM-DD, TIMESTAMP micros→
YYYY-MM-DD HH:MM:SS.ffffff, DECIMAL int with scale).

## 5. Compression: detection and layouts

Source: `src/include/duckdb/common/enums/compression_type.hpp`,
`src/function/compression_config.cpp`, `src/storage/compression/*`,
`src/storage/table/column_data_checkpointer.cpp`, `column_checkpoint_state.cpp`.

### 5.1 How compression is detected

There is **no compression header or bit-packed function descriptor in the block header**:
the 8-byte block prefix is only the checksum. Scheme/version lives in the file header
(`version` + `DatabaseHeader.serialization_compatibility`), and compression is per column
**segment**, selected by `DataPointer.compression_type` (field 103, enum above) in the
column metadata stream. Optional per-segment state is `DataPointer.segment_state` (field
105). Inside a segment payload, each algorithm has its own header (table below); modes and
symbol-table offsets live inside those headers, e.g.:

- FSST: `fsst_symbol_table_offset` in its 16-byte header points at the optional symbol
  table (or zeroed table if absent).
- DictFSST: `mode` byte (DICTIONARY=0, DICT_FSST=1, FSST_ONLY=2) and
  `symbol_table_size` in its 16-byte header.
- Bitpacking: per-group metadata entries are 4 bytes: low 24 bits offset, top byte mode
  (AUTO/CONSTANT/CONSTANT_DELTA/DELTA_FOR/FOR); segment header is u64 metadata offset.
- Dictionary/FSST/ALP/ALPRD/Chimp/Patas/ZSTD have block-relative offsets in headers.

Compression choice at checkpoint is `ColumnDataCheckpointer::DetectBestCompressionMethod`:
analyzes every available function per physical type, picks lowest estimated size; Constant
is implicit when segment stats are constant. `SET force_compression='uncompressed'`
(lowercase value accepted; `SET force_compression='constant'` rejected by PRAGMA parser in
1.4/1.5) forces Uncompressed except Constant still wins for constant statistics.

Compression enum values (identical in 1.4.0 and 1.5.5):

`0 Auto, 1 Uncompressed, 2 Constant, 3 RLE, 4 Dictionary, 5 PFOR_DELTA, 6 BitPacking,
7 FSST, 8 Chimp, 9 Patas, 10 ALP, 11 ALPRD, 12 ZSTD, 13 Roaring, 14 Empty Validity,
15 DICT_FSST`.

Availability: 1.4/1.5 default compat (serialization/version 64) did not choose DICT_FSST
for our 3-row table; with latest storage version 67/68 DICT_FSST was chosen for VARCHAR
by default. ALP/ALPRD/Chimp/Patas only for FLOAT/DOUBLE, ZSTD/FSST/Dictionary/DictFSST/
Uncompressed for VARCHAR, Roaring/Empty Validity for BIT/validity.

### 5.2 Algorithm layouts (summary; "payload" = block payload + DataPointer.offset)

| id / name | physical types | payload layout / header | status |
|---|---|---|---|
| 1 **Uncompressed** | all | fixed: raw little-endian values, `tuple_count * sizeof(T)` bytes from offset. VARCHAR: see below. BIT validity: bitset 1 bit/row, little-endian 64-bit words, bit=1 valid. | **implemented** |
| 2 **Constant** | numeric/bool + BIT validity | no block (`block_id=-1`); value = statistics min (wire field 200); for BIT validity all-valid iff `has_null=false`, all-null iff `has_null=true && has_no_null=false`. | **implemented** |
| 3 **RLE** | ints/decimals?/date/time etc (numeric) | 8-byte header `u64 rle_count_offset` at payload+0; values array `T[]` starts at +8; counts `u16[]` start at `rle_count_offset` (aligned up); each run `(value,count)`, total counts = tuple_count; validity separate. | spec only (`rle.cpp`) |
| 4 **Dictionary** | VARCHAR | 20-byte header `dictionary_compression_header_t {u32 dict_size; u32 dict_end; u32 index_buffer_offset; u32 index_buffer_count; u32 bitpacking_width}`; then bitpacked selection buffer at offset 20 (`index=0` reserved for NULL); u32 offset index buffer at `index_buffer_offset`; dictionary bytes end at `dict_end` growing backwards; string length = abs(offset) - abs(prev offset). | spec only (`dictionary/compression.cpp`, `common.hpp`) |
| 5 **PFOR_DELTA** | legacy | deprecated/not generated by 1.4+; skip | unsupported |
| 6 **BitPacking** | ints/date/time/decimals | header `u64 metadata_offset` at payload+0 (stores metadata_offset+metadata_size); bitpacked values from +8 in groups of 1024 (`BitpackingPrimitives::PackBuffer`, width bits each); metadata entries at end: u32 encoded `offset | (mode<<24)`; modes AUTO/CONSTANT/CONSTANT_DELTA/DELTA_FOR/FOR. | spec only (`bitpacking.cpp`, `bitpacking.hpp`) |
| 7 **FSST** | VARCHAR | 16-byte header `{u32 dict_size; u32 dict_end; u32 bitpacking_width; u32 fsst_symbol_table_offset}`; bitpacked index buffer at +16; FSST symbol table (`duckdb_fsst_decoder_t`) at symbol_table_offset; offsets/dictionary; needs FSST decoder. | spec only (`fsst.cpp`) |
| 8 **Chimp** | FLOAT/DOUBLE | header u32 (metadata pointer offset) at +0; groups of 1024 values; flag/leading-zero buffers and metadata at segment end; lossless XOR compression. | spec only (`chimp/*`) |
| 9 **Patas** | FLOAT/DOUBLE | header u32 at +0; groups of 1024; bytecount/index bitfields (3/7 bits); metadata at end. | spec only (`patas/*`) |
| 10 **ALP** | FLOAT/DOUBLE | header u32 metadata pointer at +0 (ALP `HEADER_SIZE=4`); vector size 1024, sampled/exponent/factor metadata at block end; per-vector metadata and exceptions; requires ALP decode. | spec only (`alp/alp_constants.hpp`, `alp.cpp`) |
| 11 **ALPRD** | DOUBLE | header fields: u32 metadata pointer, u8 right_bit_width, u8 left_bit_width, u8 n_dictionary_elements (constants sum 7 bytes); 8-entry u16 dictionary; exceptions; metadata at end. | spec only (`alprd_constants.hpp`) |
| 12 **ZSTD** | VARCHAR | multi-block: per-segment vector metadata arrays (int64 page_id, u32 page_offset, u64 uncompressed_size, u64 compressed_size per 2048-value chunk) then vector data (`u32 lengths[]` + zstd frames); extra pages referenced via `segment_state` `SerializedStringSegmentState.blocks`; needs zstd. | spec only (`zstd.cpp`) |
| 13 **Roaring** | BIT (validity) | roaring bitmap containers per vector; complex metadata/containers; skip v1. | unsupported |
| 14 **Empty Validity** | BIT | no payload block; validity is all-valid or all-null (stats has_null set if any null); block absent. Observed for VARCHAR validity in newer-compat files. | trivial; treat like Constant validity (spec only) |
| 15 **DICT_FSST** | VARCHAR | 16-byte header `{u32 dict_size; u32 dict_count; u8 mode; u8 string_lengths_width; u8 dictionary_indices_width; u32 symbol_table_size}` (mode 0 DICTIONARY, 1 DICT_FSST, 2 FSST_ONLY); aligned dictionary, optional FSST symbol table, bitpacked string lengths, bitpacked dictionary indices. Default for VARCHAR in latest storage version 67/68. | spec only (`dict_fsst/*`) |

### 5.3 Uncompressed VARCHAR detail (implemented)

At segment payload (`base = block payload + DataPointer.offset`):

```
u32 dict_size      # total bytes in dictionary
u32 dict_end       # byte offset (from base) of dictionary end
i32 offsets[tuple_count]  # starts at base+8
dictionary bytes   # occupy [base+dict_end-dict_size, base+dict_end)
```

String `i`: `off = offsets[i]`, `len = abs(off) - (i>0 ? abs(offsets[i-1]) : 0)`.
If `off >= 0`: bytes at `base + dict_end - off` length `len`. (Null row's offset repeats
the previous offset; validity says NULL and length is 0.)
If `off < 0`: overflow marker at `base + dict_end - abs(off)`: `i64 block_id` +
`i32 offset`; at block `block_id` payload offset `offset`: `u32 len` then `len` bytes.
`segment_state` (field 105) optionally lists overflow block ids for cleanup, not needed
to decode because markers carry the block id.

### 5.4 Uncompressed validity bitset (implemented)

Payload at `block payload + offset`: array of `ceil(tuple_count/64)` little-endian u64
words; row `i` valid iff `(word[i>>6] >> (i & 63)) & 1`. Example 3 rows `1, NULL, 1`
= bits `101b` = bytes `fd ff ff ff ff ff ff ff` (byte0 0xFD = 11111101, bit0 valid,
bit1 null, bit2 valid). Constant validity (`compression=2`) has no block and uses
`has_null`/`has_no_null` from its BaseStatistics.

## 6. Hex-dump walkthrough — `uncompressed_140.duckdb` (45,056 bytes)

Concrete offsets to check a Blood implementation.

### 6.1 Header

- `0x0000`: `19 e2 33 ca 8c 99 15 ae` = checksum of bytes `[8..4096)`.
- `0x0008`: `44 55 43 4b` = "DUCK"; `0x000c`: `40 00 00 00 00 00 00 00` = version **64**.
- `0x0014..0x0034`: flags 0 (not encrypted). `0x0034`: `v1.4.0`; `0x0054`: `b8a06e4a22`.
- `0x1000` (4096): checksum `77 56 8a 27 04 a1 50 be`, then at `0x1008`:
  `01 00..` iteration=1; `+16` meta_block=0; `+24` free_list=`0x2b00000000000000`
  (block 0, slot 43); `+32` block_count=2; `+40` block_alloc_size=`0x4000` (16384);
  `+48` vector_size=`0x0800` (2048); `+56` serialization=1.
- `0x2000` (8192): stale header iteration=0, meta_block/free_list=`-1`, block_count=0.
  Active header = h1 (inside 4096..8192).

Derived: `block_size = 16376`; metadata block size = 248; metadata slots:
slot `s` payload base = `12288 + 8 + s*248`. Slot 0 = 12296, slot 1 = 12544, slot 2 = 12792,
slot 41 = 22464, slot 42 = 22712.

### 6.2 Catalog at block 0 slot 0

Block 0 checksum at 12288 = `3b 42 fc 46 e3 29 c8 16` (matches checksum of bytes
12296..28671). Slot 0 header at 12296 = `ff ff ff ff ff ff ff ff` (no next slot).
Root data begins at **12304**:

```
12304: 64 00        field 100 (catalog_entries)
12306: 02           list count 2
-- entry 0: schema "main"
12307: 63 00 02     field 99, CatalogType 2 = SCHEMA_ENTRY
12310: 64 00 01     field 100, nullable present=1
12313: 64 00 02     CreateInfo field 100 type=2
12316: 66 00 04 6d 61 69 6e   field 102 schema="main"
12323: 69 00 00     field 105 on_conflict=0
12326: ff ff        CreateSchemaInfo terminator
12328: ff ff        entry terminator
-- entry 1: table "t" (starts at 12330)
12330: 63 00 01        field 99, CatalogType 1 = TABLE_ENTRY
12333: 64 00 01        field 100 nullable present=1
12336: 64 00 01        CreateInfo.type=1
12339: 65 00 02 66 78  field 101 catalog="fx"
12344: 66 00 04 6d 61 69 6e  field 102 schema="main"
12354: c8 00 01 74     field 200 table="t"
12358: c9 00           field 201 columns (ColumnList object)
12360: 64 00 03        ColumnList field 100 list count 3
column a (starts 12363):
  64 00 01 61       ColumnDefinition 100 name="a"
  65 00             field 101 type
  64 00 0d ff ff    LogicalType: field 100 id=13 INTEGER, terminator
  67 00 00          field 103 category=0
  68 00 00          field 104 compression_type=0
  ff ff             ColumnDefinition terminator
column b (starts 12382): name="b", LogicalType id=25 VARCHAR (0x19) ...
column c (starts 12401): name="c", LogicalType id=23 DOUBLE (0x17) ...
12418: ff ff            end column c / 12420: ff ff ColumnList
12422: ff ff            CreateTableInfo terminator
```

Then at 12424 field 101 table_pointer → MetaBlockPointer object (`100 block_pointer =
0x0200000000000000` = block 0 slot 2, `101 offset = 91`), field 102 total_rows=3,
field 103 index_pointers count 0, entry terminator, root terminator. So table metadata
starts at file offset `12296 + 2*248 + 91 = 12883`.

### 6.3 Table metadata (starts 12883, spans slots 2..42)

First byte `64 00` = TableStatistics field 100, count `03` (3 logical columns). Each
ColumnStatistics includes a BaseStatistics (min/max numbers; string min/max padded) and a
~3 KB HLL distinct blob, which is why the stream runs through slot ~42. Raw
`row_group_count = 1` starts at file offset **22708** (last 4 bytes at end of slot 41;
complete qword is `01 00 00 00 00 00 00 00`; bytes 22712..22719 are slot 42's next pointer
= `ff..`; remaining 4 bytes at 22720). RowGroup object begins at 22724:

```
22724: 64 00 00                  field 100 row_start=0
22727: 65 00 03                  field 101 tuple_count=3
22730: 66 00 03                  field 102 data_pointers list count 3
   ptr0: 64 00 80 80 80 80 80 80 80 80 01  -> block_pointer=0x0100000000000000 (block 0 slot 1)
         65 00 08 ff ff                    -> offset=8
   ptr1: ... same block_pointer, offset=104
   ptr2: ... same block_pointer, offset=217
227??: 67 00 00                  field 103 delete_pointers count 0
       ff ff                     RowGroup terminator
```

Column PersistentColumnData lives in block-0 slot 1:
base = 12544; ptr0@8=12552, ptr1@104=12648, ptr2@217=12761.

Decoded metadata for each column (DataPointer fields):

```
col a (INTEGER):  main Uncompressed(1) block 1 offset 0,  tuple_count 3
                  validity Constant(2) block -1, stats has_null=false (all valid)
col b (VARCHAR):  main Uncompressed(1) block 1 offset 16, stats string min/max
                  validity Uncompressed(1) block 1 offset 48, has_null=true
col c (DOUBLE):   main Uncompressed(1) block 1 offset 304
                  validity Constant(2) block -1, has_null=false
```

### 6.4 Data block 1 (file offset 28672, payload at 28680)

Checksum at 28672 = `d3 7c c9 0e c8 c4 f7 e0` (matches). Payload:

```
+0   (a):    01 00 00 00  02 00 00 00  03 00 00 00          INT32 1,2,3
+12         00 00 00 00 (padding)
+16  (b):    08 00 00 00  1c 00 00 00                         dict_size=8, dict_end=28
             03 00 00 00  03 00 00 00  08 00 00 00            offsets 3,3,8 (row1 NULL repeats 3)
             "three" (at +36..+40)  "one" (at +41..+43)       dictionary 8 bytes ends +44
+48  (b validity): fd ff ff ff ff ff ff ff  (bits: valid,null,valid)
+304 (c):    00 00 00 00 00 00 f8 3f   1.5
             00 00 00 00 00 00 02 c0  -2.25
             00 00 00 00 00 00 09 40   3.125
```

Check: b base = 28680+16 = 28696; dict_end=28 → dict_end abs = 28724; row0 off=3 →
28724-3=28721 reads "one"; row2 off=8 → 28716 reads "three"; row1 off=3 length 0 and
validity bit 1 = 0 → NULL. c offset 304 from payload → file 28984. Bytes +56..+303 are
0xFF/zero gap (partial-block allocation padding), not data.

## 7. Default compression of a trivial 3-row table

From `PRAGMA storage_info('t')` and prototype metadata (same for 1.4.0 and 1.5.5 default
compat 64):

- `a INTEGER`: main **Uncompressed**; validity **Constant** (no block, all-valid).
- `b VARCHAR`: main **Uncompressed**; validity **Uncompressed** (one NULL).
- `c DOUBLE`: main **Uncompressed**; validity **Constant**.
- All-constant table (`constant_*.duckdb`): main **Constant**, validity **Constant**
  (`block_id=-1`, values taken from DataPointer statistics).
- With `SET storage_compatibility_version='latest'` (file version 67/68), the same VARCHAR
  column is stored as **DICT_FSST (15)** instead of Uncompressed (nearly free in 1.5.5),
  and validity may be **Empty Validity (14)**. Main INTEGER/DOUBLE stayed Uncompressed.

Minimum a Blood reader must decode for tiny default files: Uncompressed fixed-width,
Uncompressed VARCHAR dictionary, validity Uncompressed bitset + Constant validity (+
Empty Validity for latest files). RLE/BitPacking/Dictionary/DICT_FSST/FSST/ZSTD appear as
soon as data is larger/repetitive or the DB is created with latest storage version.

## 8. Blood reader plan

Owned files would be new modules in `storage/` (do not break existing `read_parquet` /
`read_csv`; wire new public functions into `storage/storage.blood` later):

- `storage/duckdb_file.blood` — constants, `MainHeader`/`DatabaseHeader` parse, checksum
  (optional), `BlockStore`, `MetaCursor` (slot chain reader), `BinReader` (LEB128 signed/
  unsigned, u8/u16/u64, string, list, object field loop with peek). Maps file errors to
  `bd.types.DbError` `.Io`/`.InvalidInput`/`.NotImplemented`.
- `storage/duckdb_catalog.blood` — catalog entry stream: schemas, `CreateTableInfo`,
  `ColumnDefinition`, `LogicalType`, `DecimalTypeInfo`; returns `Vec<DuckTable>` with
  `name`, `schema`, `columns: Vec<DuckColumn { name, ty }>`, `table_pointer`, `total_rows`.
- `storage/duckdb_table.blood` — table metadata stream: TableStatistics skip/parse,
  row_group_count, RowGroup, PersistentColumnData, DataPointer, BaseStatistics. Builds
  `bd.types.Batch`/`Column` per row group and appends into `bd.types.Table`.
- `storage/duckdb_decode.blood` — segment decoders + validity composition:
  Uncompressed fixed (i8/u8/i16/u16/i32/u32/i64/u64/f32/f64/bool/date/time/timestamp/
  decimal), Constant (from stats), Uncompressed VARCHAR (dict + overflow), validity
  Uncompressed/Constant/Empty. Stubs return `DbError.new(.NotImplemented, ...)` for other
  CompressionType ids.
- `storage/duckdb_reader.blood` — public entry points: `duckdb_tables(path)` /
  `duckdb_schema(path, table)` / `read_duckdb(path) -> bd.types.Table`; later add to
  `storage.blood`/CLI dot command `.tables`.

Type mapping (`types/types.blood`): `LogicalTypeId` → `bd.types.LogicalType` as table in §3:
BOOLEAN→`.Boolean`, TINYINT/SMALLINT/INTEGER/BIGINT→corresponding, unsigned→`.UTinyInt`...,
FLOAT/DOUBLE→`.Float/.Double`, DECIMAL(p,s)→`.Decimal { width, scale }` (fits Value i64 for
p≤18; larger widths skip/NotImplemented in v1), VARCHAR/CHAR→`.Varchar`, BLOB→`.Blob`,
DATE→`.Date`, TIME→`.Time`, TIMESTAMP→`.Timestamp`, INTERVAL→`.Interval`, UUID→`.Uuid`.
HUGEINT/UHUGEINT: `Value` has no i128 → reject or truncate? reject in v1. LIST/STRUCT/MAP/
ARRAY/ENUM/UNION/VARIANT → `NotImplemented` (v0.2 type system v2 later). Push raw ints into
`Column` via `push_int` / `push_double` / `push_text` / `push_null` with column type;
dates/timestamps stored as i64 (`Value.Int`) with schema type; decimal as
`Value.Decimal { value, scale }`.

Algorithm checklist:

1. **MVP slice** (catalog lists tables + reads one uncompressed INTEGER column): file
   header/db header, metadata chain cursor, binary reader, catalog `CreateTableInfo`/
   `LogicalType`, table stats skip (must parse variable-length stats/HLL to find row_group
   count), RowGroup/PersistentColumnData/DataPointer, fixed Uncompressed + validity
   Constant/Uncompressed. ~500–700 LOC Blood; 1 lane-day. This is exactly what
   `reader.py` does (≈900 lines Python incl. extras).
2. **Flat table read** (all scalar types + VARCHAR + Constant + Empty Validity + multi row
   group): +200–300 LOC; 0.5–1 day.
3. **Real-world default files**: add RLE, BitPacking, Dictionary, FSST, DICT_FSST (needed
   for latest storage version VARCHAR), ZSTD for large strings; +600–1200 LOC + fixtures;
   ALP/ALPRD/Chimp/Patas for compressed floats; Roaring validity optional (reject with
   clear error). Deletes/MVCC, indexes, nested types, constraints/views are separate
   v0.2+ items.
4. **Full file-format read** estimate: 2000–3000 LOC + compression test fixtures; budget
   multiple lanes. Priority order by parity value: metadata/catalog + scalar uncompressed
   first (unblocks `.tables`/schema/select), then RLE/BitPacking/Dictionary/FSST/DictFSST
   (covers default compression of most integer/varchar data), then ZSTD/float codecs.

## 9. Caveats / limits of the prototype

- Only `COMPRESSION_UNCOMPRESSED` and `COMPRESSION_CONSTANT` decoded; any other scheme
  raises a clear error naming the CompressionType. `Empty Validity` trivially handled in
  validity decoder (like Constant) but not tested on our default fixtures.
- Nested types, constraints, views/macros/sequences, non-empty indexes, segment_state
  (uncompressed string overflow blocks list field 105, ZSTD), `comment`/`tags`/query in
  catalog, and non-empty `index_storage_infos` are unsupported (clear error).
- Version 64/default serialization 1 verified; latest-format 67/68 files parse catalog/row
  groups but fail decoding DICT_FSST (and might hit new row-group metadata fields, which
  parser already reads as optional 104/105). Serialization-specific fields beyond compat 1
  (dependencies, HLL V2, etc.) are not implemented.
- Checksum not verified by reader by default (formula verified separately); encryption not
  supported (flag checked).
