"""Generate functions/w7_types_data.blood from DuckDB 2.0.1 test_all_types().

Run with the 2.0.1 oracle interpreter: ~/.venvs/duckdb-2.0/bin/python tests/gen_w7_types_data.py
"""
import duckdb, math, datetime
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'functions', 'w7_types_data.blood')

c = duckdb.connect()
rel = c.sql("SELECT * FROM test_all_types()")
colnames = [d[0] for d in rel.description]
coltypes = [str(d[1]) for d in rel.description]
rows = rel.fetchall()

def days_from_civil(y, m, d):
    y -= 1 if m <= 2 else 0
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468

def dt_micros(dt):
    return (days_from_civil(dt.year, dt.month, dt.day) * 86400 + dt.hour * 3600 + dt.minute * 60 + dt.second) * 1000000 + dt.microsecond

# ---------------- type string parser
def split_top(s):
    out = []
    depth = 0
    cur = ""
    inq = None
    for ch in s:
        if inq:
            cur += ch
            if ch == inq:
                inq = None
        elif ch == "'" or ch == '"':
            inq = ch
            cur += ch
        elif ch == '(' or ch == '[':
            depth += 1
            cur += ch
        elif ch == ')' or ch == ']':
            depth -= 1
            cur += ch
        elif ch == ',' and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    out.append(cur.strip())
    return out

def parse_type(s):
    s = s.strip()
    if s.endswith(']'):
        idx = s.rfind('[')
        inner = s[:idx]
        dim = s[idx+1:-1]
        base = parse_type(inner)
        if dim == '':
            return ('list', base)
        return ('array', base, int(dim))
    if s == 'STRUCT':
        return ('struct', [])
    if s.startswith('STRUCT(') and s.endswith(')'):
        fields = []
        for part in split_top(s[7:-1]):
            fields.append(parse_field(part))
        return ('struct', fields)
    if s.startswith('MAP(') and s.endswith(')'):
        ps = split_top(s[4:-1])
        return ('map', parse_type(ps[0]), parse_type(ps[1]))
    if s.startswith('TUPLE(') and s.endswith(')'):
        return ('tuple', [parse_type(x) for x in split_top(s[6:-1])])
    if s.startswith('UNION(') and s.endswith(')'):
        fields = [parse_field(p) for p in split_top(s[6:-1])]
        return ('union', fields)
    if s.startswith('ENUM(') and s.endswith(')'):
        labels = []
        for p in split_top(s[5:-1]):
            p = p.strip()
            assert p[0] == "'" and p[-1] == "'"
            labels.append(p[1:-1].replace("''", "'"))
        return ('enum', labels)
    if s.startswith('DECIMAL(') and s.endswith(')'):
        w, sc = s[8:-1].split(',')
        return ('decimal', int(w), int(sc))
    simple = {
        'BOOLEAN': ('boolean',), 'TINYINT': ('tinyint',), 'SMALLINT': ('smallint',),
        'INTEGER': ('int',), 'BIGINT': ('bigint',), 'HUGEINT': ('hugeint',),
        'UHUGEINT': ('uhugeint',), 'UTINYINT': ('utinyint',), 'USMALLINT': ('usmallint',),
        'UINTEGER': ('uint',), 'UBIGINT': ('ubigint',), 'BIGNUM': ('bignum',),
        'DATE': ('date',), 'TIME': ('time',), 'TIME_NS': ('time_ns',),
        'TIME WITH TIME ZONE': ('time_tz',), 'TIMESTAMP': ('timestamp',),
        'TIMESTAMP_S': ('timestamp_s',), 'TIMESTAMP_MS': ('timestamp_ms',),
        'TIMESTAMP_NS': ('timestamp_ns',), 'TIMESTAMP WITH TIME ZONE': ('timestamp_tz',),
        'TIMESTAMPTZ_NS': ('timestamp_tz_ns',), 'FLOAT': ('float',), 'DOUBLE': ('double',),
        'UUID': ('uuid',), 'INTERVAL': ('interval',), 'VARCHAR': ('varchar',),
        'BLOB': ('blob',), 'BIT': ('bit',), 'GEOMETRY': ('geometry',),
    }
    if s in simple:
        return simple[s]
    raise Exception('unknown type: ' + repr(s))

def parse_field(part):
    part = part.strip()
    if part[0] == '"':
        j = 1
        while j < len(part):
            if part[j] == '"' and (j == 0 or part[j-1] != '\\'):
                break
            j += 1
        name = part[1:j].replace('\\"', '"')
        ty = parse_type(part[j+1:].strip())
    else:
        sp = part.find(' ')
        name = part[:sp]
        ty = parse_type(part[sp+1:].strip())
    return (name, ty)

# ---------------- blood emission helpers
def bstr(s):
    out = '"'
    for ch in s:
        o = ord(ch)
        if ch == '\\':
            out += '\\\\'
        elif ch == '"':
            out += '\\"'
        elif ch == '\n':
            out += '\\n'
        elif ch == '\r':
            out += '\\r'
        elif ch == '\t':
            out += '\\t'
        elif o < 32 or o == 127:
            out += '\\u{%x}' % o
        else:
            out += ch
    return out + '"'

def ty_expr(t):
    k = t[0]
    simple = {
        'boolean': '.Boolean', 'tinyint': '.TinyInt', 'smallint': '.SmallInt', 'int': '.Integer',
        'bigint': '.BigInt', 'hugeint': '.HugeInt', 'uhugeint': '.UHugeInt',
        'utinyint': '.UTinyInt', 'usmallint': '.USmallInt', 'uint': '.UInteger',
        'ubigint': '.UBigInt', 'bignum': '.Bignum', 'date': '.Date', 'time': '.Time',
        'time_ns': '.TimeNs', 'time_tz': '.TimeTz', 'timestamp': '.Timestamp',
        'timestamp_s': '.TimestampS', 'timestamp_ms': '.TimestampMs',
        'timestamp_ns': '.TimestampNs', 'timestamp_tz': '.TimestampTz',
        'timestamp_tz_ns': '.TimestampTzNs', 'float': '.Float', 'double': '.Double',
        'uuid': '.Uuid', 'interval': '.Interval', 'varchar': '.Varchar',
        'blob': '.Blob', 'bit': '.Bit', 'geometry': '.Geometry',
    }
    if k in simple:
        return simple[k]
    if k == 'decimal':
        return '.Decimal { width: %du8, scale: %du8 }' % (t[1], t[2])
    if k == 'list':
        return '.List(Box.new(%s))' % ty_expr(t[1])
    if k == 'array':
        return '.Array(Box.new(%s), %du64)' % (ty_expr(t[1]), t[2])
    if k == 'map':
        return '.Map(Box.new(%s), Box.new(%s))' % (ty_expr(t[1]), ty_expr(t[2]))
    if k == 'struct':
        return '.Struct([%s])' % ', '.join('bd.types.Field.new(%s, %s)' % (bstr(n), ty_expr(tp)) for n, tp in t[1])
    if k == 'tuple':
        return '.Tuple([%s])' % ', '.join(ty_expr(x) for x in t[1])
    if k == 'union':
        return '.Union([%s])' % ', '.join('bd.types.Field.new(%s, %s)' % (bstr(n), ty_expr(tp)) for n, tp in t[1])
    if k == 'enum':
        return None  # handled specially
    raise Exception('no ty expr ' + repr(t))

# fixed raw values for top-level temporal scalars (oracle test_all_types constants)
time_tz_pack0 = 11115167744028801
time_tz_pack1 = 63962873856143999

def val_expr(v, t, colname=''):
    k = t[0]
    if v is None:
        return '.Null'
    if colname == 'date':
        return '.Int(%di64)' % (-2147483646 if v is not None and val_expr.row == 0 else 2147483646)
    if colname == 'time':
        return '.Int(%di64)' % (0 if val_expr.row == 0 else 86400000000)
    if colname == 'time_ns':
        return '.Int(%di64)' % (0 if val_expr.row == 0 else 86400000000000)
    if colname == 'time_tz':
        return '.Int(%di64)' % (time_tz_pack0 if val_expr.row == 0 else time_tz_pack1)
    if colname == 'timestamp' or colname == 'timestamp_tz':
        return '.Int(%di64)' % (-9223372022400000000 if val_expr.row == 0 else 9223372036854775806)
    if colname == 'timestamp_s':
        return '.Int(%di64)' % (-9223372022400 if val_expr.row == 0 else 9223372036854)
    if colname == 'timestamp_ms':
        return '.Int(%di64)' % (-9223372022400000 if val_expr.row == 0 else 9223372036854775)
    if colname == 'timestamp_ns' or colname == 'timestamp_tz_ns':
        return '.Int(%di64)' % (-9223286400000000000 if val_expr.row == 0 else 9223372036854775806)
    if colname == 'interval':
        if val_expr.row == 0:
            return '.Interval { months: 0, days: 0, micros: 0 }'
        return '.Interval { months: 999, days: 999, micros: 999999999 }'
    if k == 'boolean':
        return '.Bool(%s)' % ('true' if v else 'false')
    if k in ('tinyint', 'smallint', 'int', 'bigint'):
        return '.Int(%di64)' % int(v)
    if k in ('utinyint', 'usmallint', 'uint', 'ubigint'):
        return '.UInt(%du64)' % int(v)
    if k == 'hugeint':
        return 'w7t_huge(%s)' % bstr(str(v))
    if k == 'uhugeint':
        return '.UHugeInt((bd.types.U128.parse(%s) ?? bd.types.U128.ZERO))' % bstr(str(v))
    if k == 'bignum':
        return '.BigNum((bd.types.Bignum.parse(%s) ?? bd.types.Bignum { negative: false, limbs: Vec.new() }))' % bstr(str(v))
    if k == 'decimal':
        w, sc = t[1], t[2]
        return '.Decimal((bd.types.Decimal128.parse(%s, %du8, %du8) ?? bd.types.Decimal128 { value: bd.types.I128.ZERO, width: %du8, scale: %du8 }))' % (bstr(str(v)), w, sc, w, sc)
    if k in ('float', 'double'):
        if math.isnan(v):
            s = 'nan'
        elif math.isinf(v):
            s = 'inf' if v > 0 else '-inf'
        else:
            s = repr(float(v))
        return '.Double(w7t_f64(%s))' % bstr(s)
    if k == 'varchar' or k == 'uuid' or k == 'bit':
        return '.Text(%s)' % bstr(str(v))
    if k == 'blob' or k == 'geometry':
        b = bytes(v)
        return '.Blob(w7t_hex(%s))' % bstr(b.hex())
    if k == 'date':
        if v.year == 9999 and v.month == 12 and v.day == 31:
            return '.Int(2147483647i64)'
        if v.year == 1 and v.month == 1 and v.day == 1:
            return '.Int(-2147483647i64)'
        return '.Int(%di64)' % days_from_civil(v.year, v.month, v.day)
    if k == 'timestamp' or k == 'timestamp_tz':
        if v.year == 9999 and v.month == 12 and v.day == 31 and v.hour == 23 and v.minute == 59 and v.second == 59 and v.microsecond == 999999:
            return '.Int(9223372036854775807i64)'
        if v.year == 1 and v.month == 1 and v.day == 1 and v.hour == 0 and v.minute == 0 and v.second == 0 and v.microsecond == 0:
            return '.Int(-9223372036854775807i64)'
        return '.Int(%di64)' % dt_micros(v)
    if k == 'time':
        return '.Int(%di64)' % ((v.hour * 3600 + v.minute * 60 + v.second) * 1000000 + v.microsecond)
    if k == 'list' or k == 'array':
        items = [val_expr(x, t[1]) for x in v]
        return '.List([%s])' % ', '.join(items)
    if k == 'struct':
        items = [val_expr(v[n], tp) for n, tp in t[1]]
        return '.Struct([%s])' % ', '.join(items)
    if k == 'map':
        ps = []
        for kk, vv in v.items():
            ps.append('(%s, %s)' % (val_expr(kk, t[1]), val_expr(vv, t[2])))
        return '.Map([%s])' % ', '.join(ps)
    if k == 'tuple':
        items = [val_expr(v[i], t[1][i]) for i in range(len(t[1]))]
        return '.Tuple([%s])' % ', '.join(items)
    if k == 'union':
        tag = None
        for i, (n, tp) in enumerate(t[1]):
            if tp[0] == 'varchar' and isinstance(v, str):
                tag = i
                break
            if tp[0] in ('tinyint', 'smallint', 'int', 'bigint') and isinstance(v, int) and not isinstance(v, bool):
                tag = i
                break
        assert tag is not None, (v, t)
        inner = val_expr(v, t[1][tag][1])
        return '.Union { tag: %du32, value: Box.new(%s) }' % (tag, inner)
    if k == 'enum':
        labels = t[1]
        idx = labels.index(str(v)) if len(labels) < 70000 else None
        if colname == 'large_enum':
            # handled by caller with large flag expression
            return None
        return '.Int(%di64)' % idx
    raise Exception('no val expr for ' + repr(t) + ' ' + repr(v))

out = []
out.append('/// Generated from DuckDB 2.0.1 oracle test_all_types(); do not hand-edit.')
out.append('namespace bd.functions')
out.append('')
out.append('priv fn w7t_f64(s: str) -> f64 {')
out.append('    if s == "nan" { return std.f64.NAN }')
out.append('    if s == "inf" { return std.f64.INFINITY }')
out.append('    if s == "-inf" { return std.f64.NEG_INFINITY }')
out.append('    bd.types.parse_f64_text(s.clone()) ?? 0.0')
out.append('}')
out.append('pub fn w7t_hex(s: str) -> Vec<u8> {')
out.append('    let v: Vec<u8> = try { bd.crypto.hex_decode(s.clone())? } catch { _ => Vec.new<u8>() }')
out.append('    v')
out.append('}')
out.append('pub fn w7t_huge(s: str) -> bd.types.Value {')
out.append('    let x = bd.types.I128.parse(s.clone()) ?? bd.types.I128.ZERO')
out.append('    .HugeInt { hi: bd.types.I128.high_i64(x.clone()), lo: bd.types.I128.low_u64(x) }')
out.append('}')
out.append('priv fn w7t_enum_labels(prefix: str, n: u64) -> Vec<str> {')
out.append('    let out: Vec<str> = Vec.with_capacity(n)')
out.append('    for i in 0..n { out.push("${prefix}${i}") }')
out.append('    out')
out.append('}')
out.append('priv fn w7t_large_enum_ty(large: bool) -> bd.types.LogicalType {')
out.append('    let labels: Vec<str> = if large { w7t_enum_labels("enum_".clone(), 70000u64) } else { ["enum_0".clone(), "enum_69999".clone()].clone() }')
out.append('    .Enum { name: "large_enum".clone(), labels: labels }')
out.append('}')
out.append('')
out.append('pub fn w7t_schema(large_enum: bool) -> bd.types.Schema {')
out.append('    let fields: Vec<bd.types.Field> = Vec.with_capacity(59)')
for cn, ct in zip(colnames, coltypes):
    t = parse_type(ct)
    if cn == 'large_enum':
        te = 'w7t_large_enum_ty(large_enum)'
    elif cn == 'medium_enum':
        te = '.Enum { name: "medium_enum".clone(), labels: w7t_enum_labels("enum_".clone(), 300u64) }'
    elif t[0] == 'enum':
        te = '.Enum { name: %s, labels: [%s] }' % (bstr(cn), ', '.join(bstr(x) for x in t[1]))
    else:
        te = ty_expr(t)
    out.append('    fields.push(bd.types.Field.new(%s, %s))' % (bstr(cn), te))
out.append('    bd.types.Schema { fields: fields }')
out.append('}')
out.append('')
out.append('pub fn w7t_rows(large_enum: bool, large_bignum: bool) -> Vec<Vec<bd.types.Value>> {')
out.append('    let _ = large_bignum')
out.append('    let rows: Vec<Vec<bd.types.Value>> = Vec.with_capacity(3)')
for ri in range(len(rows)):
    out.append('    rows.push([')
    for ci, (cn, ct) in enumerate(zip(colnames, coltypes)):
        t = parse_type(ct)
        v = rows[ri][ci]
        val_expr.row = ri
        if cn == 'large_enum':
            if v is None:
                e = '.Null'
            else:
                base = 0 if str(v) == 'enum_0' else 1
                e = '.Int(if large_enum { %di64 } else { %di64 })' % (69999 if str(v) == 'enum_69999' else 0, base)
        else:
            e = val_expr(v, t, cn)
        out.append('        %s,' % e)
    out.append('    ])')
out.append('    rows')
out.append('}')
open(OUT, 'w').write('\n'.join(out) + '\n')
print('wrote functions/w7_types_data.blood lines', len(out))
