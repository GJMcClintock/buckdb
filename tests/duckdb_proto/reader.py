#!/usr/bin/env python3
"""Minimal stdlib-only reader for DuckDB single-file databases (.duckdb).

Implements the spec in docs/duckdb-interop.md for DuckDB storage format v1.4/1.5
(storage version 64, serialization compatibility 1):
  * file header + active database header
  * metadata-block chain / MetaBlockPointer addressing
  * catalog entry stream (CreateTableInfo: table, columns, logical types)
  * row group / persistent column data / DataPointer / segment decoding for
    COMPRESSION_UNCOMPRESSED and COMPRESSION_CONSTANT (validity included)

Usage:
  python3 reader.py FILE.duckdb            # list tables + column types
  python3 reader.py FILE.duckdb --rows     # also read rows (uncompressed/constant)
  python3 reader.py FILE.duckdb --rows --json
"""
import argparse
import datetime
import json
import struct
import sys
from decimal import Decimal

BLOCK_START = 3 * 4096            # FILE_HEADER_SIZE=4096, three header areas
FILE_HEADER_SIZE = 4096
BLOCK_HEADER_SIZE = 8             # checksum u64 at start of each header/block
META_BLOCK_COUNT = 64
MAGIC = b"DUCK"

# CatalogType
CAT_TABLE_ENTRY = 1
CAT_SCHEMA_ENTRY = 2

# LogicalTypeId (src/include/duckdb/common/types.hpp)
LOGICAL_TYPES = {
    10: "BOOLEAN", 11: "TINYINT", 12: "SMALLINT", 13: "INTEGER", 14: "BIGINT",
    15: "DATE", 16: "TIME", 17: "TIMESTAMP_SEC", 18: "TIMESTAMP_MS", 19: "TIMESTAMP",
    20: "TIMESTAMP_NS", 21: "DECIMAL", 22: "FLOAT", 23: "DOUBLE", 24: "CHAR",
    25: "VARCHAR", 26: "BLOB", 27: "INTERVAL", 28: "UTINYINT", 29: "USMALLINT",
    30: "UINTEGER", 31: "UBIGINT", 32: "TIMESTAMP_TZ", 34: "TIME_TZ",
    35: "TIME_NS", 36: "BIT", 39: "BIGNUM", 49: "UHUGEINT", 50: "HUGEINT",
    54: "UUID", 100: "STRUCT", 101: "LIST", 102: "MAP", 103: "TABLE",
    104: "ENUM", 107: "UNION", 108: "ARRAY",
}

# CompressionType (src/include/duckdb/common/enums/compression_type.hpp)
COMPRESSION = {
    0: "Auto", 1: "Uncompressed", 2: "Constant", 3: "RLE", 4: "Dictionary",
    5: "PFOR", 6: "BitPacking", 7: "FSST", 8: "Chimp", 9: "Patas", 10: "ALP",
    11: "ALPRD", 12: "ZSTD", 13: "Roaring", 14: "Empty Validity", 15: "DICT_FSST",
}


class DuckDBError(Exception):
    pass


def _meta_block_size(block_alloc_size):
    """MetadataManager::GetMetadataBlockSize = AlignValueFloor((alloc-8)/64)."""
    block_size = block_alloc_size - BLOCK_HEADER_SIZE
    return ((block_size // META_BLOCK_COUNT) // 8) * 8


class BinReader:
    """LEB128/field-id reader over a byte source with a 2-byte pushback."""

    def __init__(self, src):
        self.src = src
        self.buf = b""

    def read(self, n):
        parts = []
        if self.buf:
            take = min(n, len(self.buf))
            parts.append(self.buf[:take])
            self.buf = self.buf[take:]
            n -= take
        if n:
            parts.append(self.src.read(n))
        return b"".join(parts)

    def unread(self, data):
        self.buf = data + self.buf

    def u8(self):
        return self.read(1)[0]

    def u16(self):
        return struct.unpack("<H", self.read(2))[0]

    def u32(self):
        return struct.unpack("<I", self.read(4))[0]

    def u64(self):
        return struct.unpack("<Q", self.read(8))[0]

    def varint(self):
        """Unsigned LEB128."""
        result = 0
        shift = 0
        while True:
            b = self.u8()
            result |= (b & 0x7F) << shift
            if not (b & 0x80):
                return result
            shift += 7

    def svarint(self):
        """Signed LEB128 (EncodingUtil::DecodeSignedLEB128)."""
        result = 0
        shift = 0
        while True:
            b = self.u8()
            result |= (b & 0x7F) << shift
            shift += 7
            if not (b & 0x80):
                if b & 0x40:
                    result -= 1 << shift
                return result

    def bool(self):
        return self.u8() != 0

    def string(self):
        n = self.varint()
        return self.read(n).decode("utf-8") if n else ""

    def field(self):
        return self.u16()

    def peek_field(self):
        f = self.u16()
        self.unread(struct.pack("<H", f))
        return f


class MetaCursor:
    """Byte stream over a metadata-block chain (MetadataReader)."""

    def __init__(self, db, block_pointer, offset=0):
        self.db = db
        self.block_id = block_pointer & 0x00FFFFFFFFFFFFFF
        self.slot = (block_pointer >> 56) & 0xFF
        self.offset = offset if offset >= BLOCK_HEADER_SIZE else BLOCK_HEADER_SIZE

    def _base(self):
        return (BLOCK_START + self.block_id * self.db.block_alloc_size
                + BLOCK_HEADER_SIZE + self.slot * self.db.meta_block_size)

    def read(self, n):
        out = []
        while n > 0:
            if self.offset >= self.db.meta_block_size:
                base = self._base()
                nxt = struct.unpack_from("<Q", self.db.data, base)[0]
                if nxt == 0xFFFFFFFFFFFFFFFF:
                    raise DuckDBError("metadata chain runs past end of stream")
                self.block_id = nxt & 0x00FFFFFFFFFFFFFF
                self.slot = (nxt >> 56) & 0xFF
                self.offset = BLOCK_HEADER_SIZE
            take = min(n, self.db.meta_block_size - self.offset)
            start = self._base() + self.offset
            out.append(self.db.data[start:start + take])
            self.offset += take
            n -= take
        return b"".join(out)


def parse_mbp(r):
    """MetaBlockPointer object: field 100 block_pointer (varint), 101 offset (varint)."""
    block_pointer, offset = 0, 0
    while True:
        f = r.field()
        if f == 0xFFFF:
            return block_pointer, offset
        if f == 100:
            block_pointer = r.varint()
        elif f == 101:
            offset = r.varint()
        else:
            raise DuckDBError(f"MetaBlockPointer: unexpected field {f}")


def parse_block_pointer(r):
    """BlockPointer object: 100 block_id (signed varint), 101 offset (varint)."""
    block_id, offset = -1, 0
    while True:
        f = r.field()
        if f == 0xFFFF:
            return block_id, offset
        if f == 100:
            block_id = r.svarint()
        elif f == 101:
            offset = r.varint()
        else:
            raise DuckDBError(f"BlockPointer: unexpected field {f}")


def parse_extra_type_info(r):
    info = {}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return info
        if f == 100:
            info["info_type"] = r.varint()
        elif f == 101:
            info["alias"] = r.string()
        elif f == 103:
            raise DuckDBError("extra_type_info.extension_info is not supported")
        elif f == 200:
            info["width" if "width" not in info else "child"] = r.varint()
        elif f == 201:
            info["scale"] = r.varint()
        else:
            raise DuckDBError(f"ExtraTypeInfo: unexpected field {f}")


def parse_logical_type(r):
    lt = {"id": None, "info": None}
    while True:
        f = r.field()
        if f == 0xFFFF:
            break
        if f == 100:
            lt["id"] = r.varint()
        elif f == 101:
            present = r.bool()
            if present:
                lt["info"] = parse_extra_type_info(r)
        else:
            raise DuckDBError(f"LogicalType: unexpected field {f}")
    lt["name"] = logical_type_name(lt)
    return lt


def logical_type_name(lt):
    name = LOGICAL_TYPES.get(lt["id"], f"TYPE_{lt['id']}")
    if lt["id"] == 21 and lt.get("info"):
        w = lt["info"].get("width", 0)
        s = lt["info"].get("scale", 0)
        return f"DECIMAL({w},{s})"
    return name


def parse_column_definition(r):
    col = {"name": "", "type": None, "category": 0}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return col
        if f == 100:
            col["name"] = r.string()
        elif f == 101:
            col["type"] = parse_logical_type(r)
        elif f == 102:
            raise DuckDBError("ColumnDefinition.expression not supported")
        elif f == 103:
            col["category"] = r.varint()
        elif f == 104:
            col["compression_type"] = r.varint()
        elif f == 105:
            raise DuckDBError("ColumnDefinition.comment not supported")
        elif f == 106:
            raise DuckDBError("ColumnDefinition.tags not supported")
        else:
            raise DuckDBError(f"ColumnDefinition: unexpected field {f}")


def parse_column_list(r):
    cols = []
    while True:
        f = r.field()
        if f == 0xFFFF:
            return cols
        if f == 100:
            n = r.varint()
            for _ in range(n):
                cols.append(parse_column_definition(r))
        else:
            raise DuckDBError(f"ColumnList: unexpected field {f}")


def parse_table_info(r):
    info = {"type": None, "catalog": "", "schema": "", "table": "", "columns": []}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return info
        if f == 100:
            info["type"] = r.varint()
        elif f == 101:
            info["catalog"] = r.string()
        elif f == 102:
            info["schema"] = r.string()
        elif f == 103:
            info["temporary"] = r.bool()
        elif f == 104:
            info["internal"] = r.bool()
        elif f == 105:
            info["on_conflict"] = r.varint()
        elif f == 106:
            info["sql"] = r.string()
        elif f == 107:
            raise DuckDBError("CreateInfo.comment not supported")
        elif f == 108:
            # InsertionOrderPreservingMap<string>: list of {0: key, 1: value} objects
            n = r.varint()
            for _ in range(n):
                while r.field() != 0xFFFF:
                    pass  # not needed for fixtures
        elif f == 109:
            raise DuckDBError("CreateInfo.dependencies not supported")
        elif f == 200:
            info["table"] = r.string()
        elif f == 201:
            info["columns"] = parse_column_list(r)
        elif f == 202:
            raise DuckDBError("CreateTableInfo.constraints not supported")
        elif f == 203:
            raise DuckDBError("CreateTableInfo.query not supported")
        else:
            raise DuckDBError(f"CreateTableInfo: unexpected field {f}")


def parse_schema_info(r):
    info = {"type": None, "schema": ""}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return info
        if f == 100:
            info["type"] = r.varint()
        elif f == 102:
            info["schema"] = r.string()
        elif f in (101, 106):
            r.string()
        elif f in (103, 104):
            r.bool()
        elif f == 105:
            r.varint()
        elif f == 107:
            raise DuckDBError("CreateSchemaInfo.comment not supported")
        elif f == 108:
            n = r.varint()
            for _ in range(n):
                while r.field() != 0xFFFF:
                    pass
        else:
            raise DuckDBError(f"CreateSchemaInfo: unexpected field {f}")


def parse_entry(r):
    f = r.field()
    if f != 99:
        raise DuckDBError(f"catalog entry: expected field 99, got {f}")
    entry_type = r.varint()
    f = r.field()
    if f != 100:
        raise DuckDBError(f"catalog entry: expected field 100, got {f}")
    if entry_type == CAT_SCHEMA_ENTRY:
        if not r.bool():
            raise DuckDBError("schema entry is null")
        info = parse_schema_info(r)
        entry = {"kind": "schema", "info": info}
    elif entry_type == CAT_TABLE_ENTRY:
        if not r.bool():
            raise DuckDBError("table entry is null")
        info = parse_table_info(r)
        entry = {"kind": "table", "info": info}
        # Table data properties written by SingleFileTableDataWriter::FinalizeTable
        while True:
            f = r.field()
            if f == 0xFFFF:
                return entry  # loop consumed the entry terminator
            if f == 101:
                entry["table_pointer"] = parse_mbp(r)
            elif f == 102:
                entry["total_rows"] = r.varint()
            elif f == 103:
                n = r.varint()
                entry["index_pointers"] = [parse_block_pointer(r) for _ in range(n)]
            elif f == 104:
                # vector<IndexStorageInfo>: 1.5.x writes this property even when empty
                n = r.varint()
                if n:
                    raise DuckDBError("index_storage_infos non-empty not supported")
            else:
                raise DuckDBError(f"table entry: unexpected field {f}")
    else:
        raise DuckDBError(f"unsupported catalog entry type {entry_type}")
    # entry object terminator
    f = r.field()
    if f != 0xFFFF:
        raise DuckDBError(f"catalog entry: expected terminator, got field {f}")
    return entry


class DuckDBFile:
    def __init__(self, path):
        with open(path, "rb") as fh:
            self.data = fh.read()
        self._parse_headers()

    def _parse_headers(self):
        if len(self.data) < FILE_HEADER_SIZE or self.data[8:12] != MAGIC:
            raise DuckDBError("not a DuckDB database file")
        self.version = struct.unpack_from("<Q", self.data, 12)[0]
        self.flags = struct.unpack_from("<4Q", self.data, 20)
        self.version_string = self.data[52:84].split(b"\0")[0].decode("ascii", "replace")
        self.source_id = self.data[84:116].split(b"\0")[0].decode("ascii", "replace")
        self.encrypted = bool(self.flags[0] & 1)
        if self.encrypted:
            raise DuckDBError("encrypted databases are not supported")
        headers = []
        for idx in (1, 2):
            off = FILE_HEADER_SIZE * idx + BLOCK_HEADER_SIZE
            vals = struct.unpack_from("<QQQQQQQ", self.data, off)
            headers.append({
                "iteration": vals[0], "meta_block": vals[1], "free_list": vals[2],
                "block_count": vals[3], "block_alloc_size": vals[4] or 262144,
                "vector_size": vals[5] or 2048, "serialization_compat": vals[6],
                "header_index": idx,
            })
        self.db_header = max(headers, key=lambda h: h["iteration"])
        self.block_alloc_size = self.db_header["block_alloc_size"]
        self.block_size = self.block_alloc_size - BLOCK_HEADER_SIZE
        self.vector_size = self.db_header["vector_size"]
        self.meta_block_size = _meta_block_size(self.block_alloc_size)

    def meta_reader(self, mbp):
        return BinReader(MetaCursor(self, mbp[0], mbp[1]))

    def parse_catalog(self):
        # Root meta block pointer from DatabaseHeader: block_pointer, offset starts at
        # the slot's offset 8 (slot header is the chained-next pointer).
        r = self.meta_reader((self.db_header["meta_block"], 0))
        f = r.field()
        if f != 100:
            raise DuckDBError(f"catalog root: expected field 100, got {f}")
        n = r.varint()
        entries = [parse_entry(r) for _ in range(n)]
        f = r.field()
        if f != 0xFFFF:
            raise DuckDBError(f"catalog root: expected terminator, got {f}")
        return entries


# ---------------------------------------------------------------------------
# Statistics deserialization (BaseStatistics / TableStatistics)
# ---------------------------------------------------------------------------

def physical_type(lt):
    tid = lt["id"]
    if tid == 10:
        return "BOOL"
    if tid == 11 or tid == 28:
        return "INT8" if tid == 11 else "UINT8"
    if tid == 12 or tid == 29:
        return "INT16" if tid == 12 else "UINT16"
    if tid == 13 or tid == 30:
        return "INT32" if tid == 13 else "UINT32"
    if tid == 14 or tid == 31 or tid in (16, 17, 18, 19, 20, 32, 34, 35):
        return "INT64"
    if tid == 15:
        return "INT32"
    if tid == 21:
        w = (lt.get("info") or {}).get("width", 18)
        if w <= 4:
            return "INT16"
        if w <= 9:
            return "INT32"
        if w <= 18:
            return "INT64"
        return "INT128"
    if tid == 22:
        return "FLOAT"
    if tid == 23:
        return "DOUBLE"
    if tid in (25, 24, 26):
        return "VARCHAR"
    if tid in (50, 54):
        return "INT128"
    if tid == 49:
        return "UINT128"
    if tid == 27:
        return "INTERVAL"
    if tid == 36:
        return "BIT"
    return f"UNKNOWN_{tid}"


def read_numeric_value(r, phys):
    if phys == "BOOL":
        return r.u8() != 0
    if phys == "INT8":
        return r.svarint()
    if phys == "INT16":
        return r.svarint()
    if phys == "INT32":
        return r.svarint()
    if phys == "INT64":
        return r.svarint()
    if phys == "UINT8":
        return r.varint()
    if phys == "UINT16":
        return r.varint()
    if phys == "UINT32":
        return r.varint()
    if phys == "UINT64":
        return r.varint()
    if phys == "FLOAT":
        return struct.unpack("<f", r.read(4))[0]
    if phys == "DOUBLE":
        return struct.unpack("<d", r.read(8))[0]
    if phys == "INT128":
        upper = r.svarint()
        lower = r.varint()
        return (upper << 64) + lower
    raise DuckDBError(f"numeric stats: unsupported physical type {phys}")


def parse_numeric_stats_value(r, phys):
    has_value = False
    value = None
    while True:
        f = r.field()
        if f == 0xFFFF:
            return has_value, value
        if f == 100:
            has_value = r.bool()
        elif f == 101:
            value = read_numeric_value(r, phys)
        else:
            raise DuckDBError(f"NumericStatsValue: unexpected field {f}")


def parse_type_stats(r, lt):
    phys = physical_type(lt)
    stats_type = "NUMERIC" if phys in (
        "BOOL", "INT8", "INT16", "INT32", "INT64", "UINT8", "UINT16",
        "UINT32", "UINT64", "INT128", "UINT128", "FLOAT", "DOUBLE") else (
        "STRING" if phys == "VARCHAR" else "BASE")
    out = {"kind": stats_type}
    if stats_type == "BASE":
        # empty object: still terminated
        while True:
            f = r.field()
            if f == 0xFFFF:
                return out
            raise DuckDBError(f"type_stats base: unexpected field {f}")
    while True:
        f = r.field()
        if f == 0xFFFF:
            return out
        if stats_type == "NUMERIC":
            if f == 200:
                has, val = parse_numeric_stats_value(r, phys)
                out["min"] = val if has else None
            elif f == 201:
                has, val = parse_numeric_stats_value(r, phys)
                out["max"] = val if has else None
            else:
                raise DuckDBError(f"numeric type_stats: unexpected field {f}")
        elif stats_type == "STRING":
            if f in (200, 201):
                n = r.varint()
                data = r.read(n)
                out["min" if f == 200 else "max"] = data
            elif f == 202:
                out["has_unicode"] = r.bool()
            elif f == 203:
                out["has_max_string_length"] = r.bool()
            elif f == 204:
                out["max_string_length"] = r.varint()
            else:
                raise DuckDBError(f"string type_stats: unexpected field {f}")


def parse_base_stats(r, lt):
    out = {"has_null": False, "has_no_null": False, "distinct_count": 0}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return out
        if f == 100:
            out["has_null"] = r.bool()
        elif f == 101:
            out["has_no_null"] = r.bool()
        elif f == 102:
            out["distinct_count"] = r.varint()
        elif f == 103:
            out.update(parse_type_stats(r, lt))
        else:
            raise DuckDBError(f"BaseStatistics: unexpected field {f}")


# ---------------------------------------------------------------------------
# Table data metadata: table stats, row groups, persistent column data
# ---------------------------------------------------------------------------

VALIDITY_TYPE = {"id": 53, "name": "VALIDITY", "info": None}


def parse_hyperloglog(r):
    while True:
        f = r.field()
        if f == 0xFFFF:
            return
        if f == 100:
            r.varint()  # HLLStorageType
        elif f == 101:
            n = r.varint()
            r.read(n)
        else:
            raise DuckDBError(f"HyperLogLog: unexpected field {f}")


def parse_base_reservoir_sampling(r):
    while True:
        f = r.field()
        if f == 0xFFFF:
            return
        if f == 100:
            r.varint()
        elif f == 101:
            r.read(8)  # double min_weight_threshold (raw, not varint)
        elif f in (102, 103):
            r.varint()
        else:
            raise DuckDBError(f"BaseReservoirSampling: unexpected field {f}")


def parse_blocking_sample(r):
    sample_type = 0
    while True:
        f = r.field()
        if f == 0xFFFF:
            return
        if f == 100:
            if r.bool():
                parse_base_reservoir_sampling(r)
        elif f == 101:
            sample_type = r.varint()
        elif f == 102:
            r.bool()
        elif f == 200:
            if sample_type == 1:  # RESERVOIR_SAMPLE: idx_t sample_count
                r.varint()
            else:  # RESERVOIR_PERCENTAGE_SAMPLE: double sample_percentage
                r.read(8)
        elif f == 201:
            if r.bool():
                raise DuckDBError("ReservoirChunk not supported")
        else:
            raise DuckDBError(f"BlockingSample: unexpected field {f}")


def parse_distinct_stats(r):
    while True:
        f = r.field()
        if f == 0xFFFF:
            return
        if f in (100, 101):
            r.varint()
        elif f == 102:
            if r.bool():
                parse_hyperloglog(r)
        else:
            raise DuckDBError(f"DistinctStatistics: unexpected field {f}")


def parse_table_statistics(r, columns):
    f = r.field()
    if f != 100:
        raise DuckDBError(f"TableStatistics: expected field 100, got {f}")
    n = r.varint()
    if n != len(columns):
        raise DuckDBError(f"table stats column count {n} != catalog columns {len(columns)}")
    stats = []
    for col in columns:
        present = r.bool()
        if not present:
            raise DuckDBError("null column statistics not supported")
        f = r.field()
        if f != 100:
            raise DuckDBError(f"ColumnStatistics: expected field 100, got {f}")
        col_stats = parse_base_stats(r, col["type"])
        # optional field 101 distinct stats (shared_ptr<DistinctStatistics>)
        if r.peek_field() == 101:
            r.field()
            if r.bool():
                parse_distinct_stats(r)
        term = r.field()
        if term != 0xFFFF:
            raise DuckDBError(f"ColumnStatistics: expected terminator, got {term}")
        stats.append(col_stats)
    # optional field 101 table_sample
    if r.peek_field() == 101:
        r.field()
        if r.bool():
            parse_blocking_sample(r)
    term = r.field()
    if term != 0xFFFF:
        raise DuckDBError(f"TableStatistics: expected terminator, got {term}")
    return stats


def parse_persistent_column_data(r):
    pcd = {"pointers": [], "children": []}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return pcd
        if f == 100:
            n = r.varint()
            for _ in range(n):
                pcd["pointers"].append(parse_data_pointer(r))
        elif f == 101:
            pcd["children"].append(parse_persistent_column_data(r))
        elif f == 102:
            n = r.varint()
            for _ in range(n):
                pcd["children"].append(parse_persistent_column_data(r))
        else:
            raise DuckDBError(f"PersistentColumnData: unexpected field {f}")


def parse_data_pointer(r):
    dp = {"row_start": 0, "tuple_count": 0, "block_id": -1, "offset": 0,
          "compression": None, "stats": None, "segment_state": None}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return dp
        if f == 100:
            dp["row_start"] = r.varint()
        elif f == 101:
            dp["tuple_count"] = r.varint()
        elif f == 102:
            dp["block_id"], dp["offset"] = parse_block_pointer(r)
        elif f == 103:
            dp["compression"] = r.varint()
        elif f == 104:
            dp["stats"] = parse_base_stats(r, r.current_type)
        elif f == 105:
            raise DuckDBError("segment_state (overflow/ZSTD) not supported")
        else:
            raise DuckDBError(f"DataPointer: unexpected field {f}")


# Stats need the column's LogicalType in scope; patch DataPointer parsing to carry it.
def parse_persistent_column_data_typed(r, lt):
    pcd = {"type": lt, "pointers": [], "children": []}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return pcd
        if f == 100:
            n = r.varint()
            for _ in range(n):
                pcd["pointers"].append(parse_data_pointer_typed(r, lt))
        elif f == 101:
            pcd["children"].append(parse_persistent_column_data_typed(r, VALIDITY_TYPE))
        elif f == 102:
            raise DuckDBError("nested child_column (LIST/STRUCT) not supported")
        else:
            raise DuckDBError(f"PersistentColumnData: unexpected field {f}")


def parse_data_pointer_typed(r, lt):
    dp = {"row_start": 0, "tuple_count": 0, "block_id": -1, "offset": 0,
          "compression": None, "stats": None}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return dp
        if f == 100:
            dp["row_start"] = r.varint()
        elif f == 101:
            dp["tuple_count"] = r.varint()
        elif f == 102:
            dp["block_id"], dp["offset"] = parse_block_pointer(r)
        elif f == 103:
            dp["compression"] = r.varint()
        elif f == 104:
            dp["stats"] = parse_base_stats(r, lt)
        elif f == 105:
            raise DuckDBError("segment_state (overflow/ZSTD) not supported")
        else:
            raise DuckDBError(f"DataPointer: unexpected field {f}")


def parse_row_group(r):
    rg = {"row_start": 0, "tuple_count": 0, "data_pointers": [],
          "deletes_pointers": [], "has_metadata_blocks": False,
          "extra_metadata_blocks": []}
    while True:
        f = r.field()
        if f == 0xFFFF:
            return rg
        if f == 100:
            rg["row_start"] = r.varint()
        elif f == 101:
            rg["tuple_count"] = r.varint()
        elif f == 102:
            n = r.varint()
            rg["data_pointers"] = [parse_mbp(r) for _ in range(n)]
        elif f == 103:
            n = r.varint()
            rg["deletes_pointers"] = [parse_mbp(r) for _ in range(n)]
        elif f == 104:
            rg["has_metadata_blocks"] = r.bool()
        elif f == 105:
            n = r.varint()
            rg["extra_metadata_blocks"] = [r.varint() for _ in range(n)]
        else:
            raise DuckDBError(f"RowGroup: unexpected field {f}")


# ---------------------------------------------------------------------------
# Segment decoding for UNCOMPRESSED / CONSTANT
# ---------------------------------------------------------------------------

class BlockStore:
    def __init__(self, db):
        self.db = db

    def payload(self, block_id):
        if block_id < 0:
            raise DuckDBError("attempt to read invalid block")
        start = BLOCK_START + block_id * self.db.block_alloc_size + BLOCK_HEADER_SIZE
        return self.db.data[start:start + self.db.block_size]


def decode_fixed_values(store, dp, lt):
    phys = physical_type(lt)
    count = dp["tuple_count"]
    if dp["compression"] == 2:  # CONSTANT
        stats = dp["stats"]
        val = stats.get("min")
        return [val] * count
    if dp["compression"] != 1:
        raise DuckDBError(f"compression {COMPRESSION.get(dp['compression'])} not supported")
    payload = store.payload(dp["block_id"])[dp["offset"]:]
    out = []
    if phys == "BOOL":
        out = [bool(b) for b in payload[:count]]
    elif phys == "INT8":
        out = list(struct.unpack_from(f"<{count}b", payload, 0))
    elif phys == "INT16":
        out = list(struct.unpack_from(f"<{count}h", payload, 0))
    elif phys == "INT32":
        out = list(struct.unpack_from(f"<{count}i", payload, 0))
    elif phys == "INT64":
        out = list(struct.unpack_from(f"<{count}q", payload, 0))
    elif phys == "UINT8":
        out = list(struct.unpack_from(f"<{count}B", payload, 0))
    elif phys == "UINT16":
        out = list(struct.unpack_from(f"<{count}H", payload, 0))
    elif phys == "UINT32":
        out = list(struct.unpack_from(f"<{count}I", payload, 0))
    elif phys == "UINT64":
        out = list(struct.unpack_from(f"<{count}Q", payload, 0))
    elif phys == "FLOAT":
        out = list(struct.unpack_from(f"<{count}f", payload, 0))
    elif phys == "DOUBLE":
        out = list(struct.unpack_from(f"<{count}d", payload, 0))
    elif phys == "INT128":
        for i in range(count):
            lo, hi = struct.unpack_from("<Qq", payload, i * 16)
            out.append((hi << 64) + lo)
    else:
        raise DuckDBError(f"fixed decode: unsupported physical type {phys}")
    return out


def decode_varchar_values(store, dp):
    phys = physical_type({"id": 25})
    count = dp["tuple_count"]
    if dp["compression"] == 2:
        raise DuckDBError("CONSTANT VARCHAR unsupported")
    if dp["compression"] != 1:
        raise DuckDBError(f"varchar compression {COMPRESSION.get(dp['compression'])} not supported")
    payload = store.payload(dp["block_id"])
    base = dp["offset"]
    dict_size, dict_end = struct.unpack_from("<II", payload, base)
    offsets = struct.unpack_from(f"<{count}i", payload, base + 8)
    out = []
    prev_abs = 0
    for off in offsets:
        length = abs(off) - prev_abs
        prev_abs = abs(off)
        if off >= 0:
            start = base + dict_end - off
            out.append(payload[start:start + length].decode("utf-8"))
        else:
            marker = base + dict_end + off  # off negative
            block_id, str_off = struct.unpack_from("<qi", payload, marker)
            opayload = store.payload(block_id)
            slen = struct.unpack_from("<I", opayload, str_off)[0]
            out.append(opayload[str_off + 4:str_off + 4 + slen].decode("utf-8"))
    return out


def decode_validity(store, pcd, count):
    """Return list[bool] of validity bits for the column."""
    valid = []
    for dp in pcd["pointers"]:
        n = dp["tuple_count"]
        if dp["compression"] == 2:  # Constant validity
            st = dp["stats"]
            all_valid = not st.get("has_null", False)
            valid.extend([all_valid] * n)
        elif dp["compression"] == 1:
            payload = store.payload(dp["block_id"])
            base = dp["offset"]
            words = (n + 63) // 64
            bits = struct.unpack_from(f"<{words}Q", payload, base)
            for i in range(n):
                valid.append(bool((bits[i // 64] >> (i % 64)) & 1))
        elif dp["compression"] == 14:  # Empty Validity
            st = dp["stats"]
            all_valid = not st.get("has_null", False)
            valid.extend([all_valid] * n)
        else:
            raise DuckDBError(f"validity compression {COMPRESSION.get(dp['compression'])} not supported")
    if len(valid) < count:
        valid.extend([True] * (count - len(valid)))
    return valid


def decode_column(store, pcd, rg):
    lt = pcd["type"]
    main_values = []
    if pcd["pointers"]:
        if physical_type(lt) == "VARCHAR":
            for dp in pcd["pointers"]:
                main_values.extend(decode_varchar_values(store, dp))
        else:
            for dp in pcd["pointers"]:
                main_values.extend(decode_fixed_values(store, dp, lt))
    else:
        # empty segment / no pointers: all NULL
        main_values = [None] * rg["tuple_count"]
    validity = [True] * len(main_values)
    if pcd["children"]:
        validity = decode_validity(store, pcd["children"][0], len(main_values))
    for i, ok in enumerate(validity):
        if not ok and i < len(main_values):
            main_values[i] = None
    return main_values


def parse_table_metadata(db, entry):
    columns = entry["info"]["columns"]
    ptr = entry["table_pointer"]
    r = db.meta_reader(ptr)
    table_stats = parse_table_statistics(r, columns)
    rg_count = r.u64()  # raw uint64 written by WriteStream::Write
    row_groups = []
    for _ in range(rg_count):
        rg = parse_row_group(r)
        row_groups.append(rg)
    return table_stats, row_groups


def read_table_rows(db, entry):
    columns = entry["info"]["columns"]
    _, row_groups = parse_table_metadata(db, entry)
    store = BlockStore(db)
    rows = []
    for rg in row_groups:
        if rg["deletes_pointers"]:
            raise DuckDBError("row group has delete pointers (uncommitted deletes) unsupported")
        col_values = []
        for c, pcd_ptr in enumerate(rg["data_pointers"]):
            cr = db.meta_reader(pcd_ptr)
            pcd = parse_persistent_column_data_typed(cr, columns[c]["type"])
            col_values.append(decode_column(store, pcd, rg))
        for i in range(rg["tuple_count"]):
            row = []
            for c in range(len(columns)):
                row.append(format_value(col_values[c][i], columns[c]["type"]))
            rows.append(row)
    return rows


def format_value(value, lt):
    if value is None:
        return None
    tid = lt["id"]
    if tid == 15:  # DATE, days since 1970-01-01
        return (datetime.date(1970, 1, 1) + datetime.timedelta(days=value)).isoformat()
    if tid == 19:  # TIMESTAMP, microseconds since epoch
        dt = datetime.datetime(1970, 1, 1) + datetime.timedelta(microseconds=value)
        return dt.isoformat(sep=" ")
    if tid == 21:  # DECIMAL
        scale = (lt.get("info") or {}).get("scale", 0)
        return str(Decimal(value).scaleb(-scale))
    return value


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--rows", action="store_true", help="decode table rows")
    ap.add_argument("--table")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    db = DuckDBFile(args.file)
    entries = db.parse_catalog()
    tables = [e for e in entries if e["kind"] == "table"]
    out = {
        "header": {
            "storage_version": db.version,
            "duckdb_version": db.version_string,
            "source_id": db.source_id,
            "block_alloc_size": db.block_alloc_size,
            "vector_size": db.vector_size,
            "block_count": db.db_header["block_count"],
            "meta_block": db.db_header["meta_block"],
            "serialization_compat": db.db_header["serialization_compat"],
            "meta_block_size": db.meta_block_size,
            "active_header": db.db_header["header_index"],
            "iteration": db.db_header["iteration"],
        },
        "tables": [],
    }
    for e in tables:
        info = e["info"]
        t = {
            "name": info["table"],
            "schema": info["schema"],
            "total_rows": e.get("total_rows"),
            "table_pointer": e.get("table_pointer"),
            "columns": [
                {"name": c["name"], "type": c["type"]["name"],
                 "logical_type_id": c["type"]["id"],
                 "physical_type": physical_type(c["type"])}
                for c in info["columns"]
            ],
        }
        if args.table and info["table"] != args.table:
            continue
        if args.rows:
            t["rows"] = read_table_rows(db, e)
        out["tables"].append(t)
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        h = out["header"]
        print(f"file: {args.file}")
        print(f"storage_version={h['storage_version']} duckdb={h['duckdb_version']} "
              f"source_id={h['source_id']}")
        print(f"block_alloc_size={h['block_alloc_size']} block_count={h['block_count']} "
              f"vector_size={h['vector_size']} meta_block={h['meta_block']} "
              f"meta_block_size={h['meta_block_size']} "
              f"serialization_compat={h['serialization_compat']} "
              f"active_header=h{h['active_header']} iteration={h['iteration']}")
        for t in out["tables"]:
            cols = ", ".join(f"{c['name']} {c['type']}" for c in t["columns"])
            n = len(t.get("rows", [])) if "rows" in t else t.get("total_rows")
            print(f"table {t['name']} ({n} rows): {cols}")
            if "rows" in t:
                for row in t["rows"]:
                    print("  " + repr(tuple(row)))
    return out


if __name__ == "__main__":
    try:
        main()
    except DuckDBError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)
