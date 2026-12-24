import os, struct, zoneinfo, sys, datetime, time

BASE = '/usr/share/zoneinfo'
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'types', 'tzdata.blood')
LO = -2208988800  # 1900-01-01 UTC
HI = 4102444800   # 2100-01-01 UTC
FUTURE = 7258118400  # 2200-01-01 UTC

def zinfo_off(zi, ts):
    return int(datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).astimezone(zi).utcoffset().total_seconds())

def future_transitions(z, start_ts):
    """Exact transitions after the TZif table, sampling zoneinfo month by month."""
    zi = zoneinfo.ZoneInfo(z)
    out = []
    t = start_ts
    cur = zinfo_off(zi, t)
    # advance in ~20-day steps then refine any change by binary search to the second
    step = 15 * 86400
    while t < FUTURE:
        nxt = min(t + step, FUTURE)
        no = zinfo_off(zi, nxt)
        if no != cur:
            lo, hi = t, nxt
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if zinfo_off(zi, mid) == cur:
                    lo = mid
                else:
                    hi = mid
            cur = zinfo_off(zi, hi)
            out.append((hi, cur))
        t = nxt
    return out

def parse_tzif(path):
    data = open(path, 'rb').read()
    def hdr(off):
        if data[off:off+4] != b'TZif':
            return None
        ver = data[off+4:off+5]
        counts = struct.unpack('>6I', data[off+20:off+44])
        return ver, counts
    ver, counts = hdr(0)
    isut, isstd, leap, timecnt, typecnt, charcnt = counts
    off = 44
    body = timecnt*4 + timecnt + typecnt*6 + charcnt + leap*8 + isstd + isut
    off += body
    if ver in (b'2', b'3', b'4'):
        ver2, counts = hdr(off)
        isut, isstd, leap, timecnt, typecnt, charcnt = counts
        off += 44
        times = struct.unpack('>%dq' % timecnt, data[off:off+8*timecnt]); off += 8*timecnt
        tidx = struct.unpack('>%dB' % timecnt, data[off:off+timecnt]); off += timecnt
        types = []
        for i in range(typecnt):
            gmtoff, isdst, abbrind = struct.unpack('>iBB', data[off:off+6]); off += 6
            types.append(gmtoff)
        return times, tidx, types
    times = struct.unpack('>%di' % timecnt, data[44:44+4*timecnt]); off = 44+4*timecnt
    tidx = struct.unpack('>%dB' % timecnt, data[off:off+timecnt]); off += timecnt
    types = []
    for i in range(typecnt):
        gmtoff, isdst, abbrind = struct.unpack('>iBB', data[off:off+6]); off += 6
        types.append(gmtoff)
    return times, tidx, types

zone_names = sorted(zoneinfo.available_timezones())
names = []
starts = []
all_times = []
all_offs = []
for z in zone_names:
    p = os.path.join(BASE, z)
    if not os.path.exists(p):
        continue
    try:
        times, tidx, types = parse_tzif(p)
    except Exception as e:
        sys.stderr.write('skip %s: %s\n' % (z, e))
        continue
    # offset active at LO
    cur_off = types[0]
    for i, t in enumerate(times):
        if t <= LO:
            cur_off = types[tidx[i]]
        else:
            break
    entries = [(LO, cur_off)]
    last_t = LO
    for i, t in enumerate(times):
        if t <= LO or t > HI:
            continue
        off = types[tidx[i]]
        last_t = t
        if off != entries[-1][1]:
            entries.append((t, off))
    # extend past the TZif table (or HI) with zoneinfo-computed future DST rules
    start_future = max(last_t + 1, LO)
    if start_future < FUTURE:
        for t, off in future_transitions(z, start_future):
            if t > last_t and off != entries[-1][1]:
                entries.append((t, off))
                last_t = t
    names.append(z)
    starts.append(len(all_times))
    for t, off in entries:
        all_times.append(t)
        all_offs.append(off)

print('zones', len(names), 'entries', len(all_times))

def arr(vals, ty, per_line=16):
    lines = []
    for i in range(0, len(vals), per_line):
        lines.append('    ' + ', '.join(str(v) for v in vals[i:i+per_line]))
    return '[\n' + ',\n'.join(lines) + '\n]'

out = []
out.append('/// Generated IANA timezone transition tables (source: /usr/share/zoneinfo, 1900-2200; last transition 2199-11-03).\n')
out.append('/// Do not edit by hand: regenerate with tests/gen_tzdata.py.\n')
out.append('namespace bd.types\n\n')
out.append('pub const TZ_NAMES: [str; %d] = [\n' % len(names))
for i in range(0, len(names), 8):
    out.append('    ' + ', '.join('"%s"' % n for n in names[i:i+8]) + ',\n')
out.append(']\n\n')
out.append('pub const TZ_START: [u64; %d] = %s\n\n' % (len(starts), arr(starts, 'u64')))
out.append('pub const TZ_TIME: [i64; %d] = %s\n\n' % (len(all_times), arr(all_times, 'i64')))
out.append('pub const TZ_OFF: [i32; %d] = %s\n' % (len(all_offs), arr(all_offs, 'i32')))
open(OUT, 'w').write(''.join(out))
print('wrote', OUT, os.path.getsize(OUT))
