# -*- coding: utf-8 -*-
"""从 fetch_records.py 进程内存里捞 ResGameRecord.head（RecordGame），
解码 robots/accounts —— 不打断它正在跑的抓取会话。
"""
import ctypes
import ctypes.wintypes as wt
import json
import sys
import time

import liqi_pb2

PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
PAGE_NOACCESS = 0x01
READABLE = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}


class MBI(ctypes.Structure):
    _fields_ = [
        ('BaseAddress', ctypes.c_void_p),
        ('AllocationBase', ctypes.c_void_p),
        ('AllocationProtect', wt.DWORD),
        ('PartitionId', wt.WORD),
        ('RegionSize', ctypes.c_size_t),
        ('State', wt.DWORD),
        ('Protect', wt.DWORD),
        ('Type', wt.DWORD),
    ]


k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
k32.ReadProcessMemory.restype = wt.BOOL
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.argtypes = [wt.HANDLE]


def _varint(buf, off):
    val = 0
    shift = 0
    while off < len(buf):
        b = buf[off]
        off += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, off
        shift += 7
    return None, off


def find_heads(pid, uuids):
    h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    if not h:
        raise OSError(f'OpenProcess failed {ctypes.get_last_error()}')
    targets = {u.encode('utf-8'): u for u in uuids}
    found = {}
    addr = 0
    mbi = MBI()
    CHUNK = 8 * 1024 * 1024
    while k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        base = mbi.BaseAddress or 0
        size = int(mbi.RegionSize)
        if (mbi.State == MEM_COMMIT and (mbi.Protect & 0xFF) in READABLE
                and not (mbi.Protect & PAGE_GUARD) and size > 0):
            off = 0
            while off < size:
                n = min(CHUNK, size - off)
                buf = ctypes.create_string_buffer(n)
                got = ctypes.c_size_t(0)
                ok = k32.ReadProcessMemory(h, ctypes.c_void_p(base + off), buf, n, ctypes.byref(got))
                if ok and got.value:
                    data = buf.raw[:got.value]
                    for uuid_b, uuid_s in targets.items():
                        if uuid_s in found:
                            continue
                        pos = data.find(uuid_b)
                        while pos >= 0:
                            # 期望结构：... 1a <len> 0a 24 <uuid 36B> ...
                            head = _try_decode_head(data, pos, uuid_s)
                            if head is not None:
                                found[uuid_s] = head
                                print(f'[HIT] {uuid_s} @0x{base+off+pos:x}', flush=True)
                                break
                            pos = data.find(uuid_b, pos + 1)
                off += n
        addr = base + size
        if addr == 0:
            break
    k32.CloseHandle(h)
    return found


def _try_decode_head(data, pos, uuid_s):
    # uuid 前应是 0a <varint(len(uuid))>（雀魂牌谱 uuid 是 43 字符，不是标准 36）
    ub = uuid_s.encode('utf-8')
    prefix = b'\x0a' + bytes([len(ub)]) if len(ub) < 128 else None
    if not prefix or pos < len(prefix) or data[pos - len(prefix):pos] != prefix:
        return None
    rg_start = pos - len(prefix)
    # 往前找 ResGameRecord 的 field3 tag 0x1a 与长度 varint
    for j in range(max(0, rg_start - 8), rg_start):
        if data[j] != 0x1a:
            continue
        ln, after = _varint(data, j + 1)
        if ln is None or ln <= 0:
            continue
        start = after
        end = start + ln
        if start <= rg_start < end and end <= len(data):
            raw = data[start:end]
            rg = liqi_pb2.RecordGame()
            try:
                rg.ParseFromString(raw)
            except Exception:
                continue
            if rg.uuid == uuid_s:
                import bot_audit as _ba
                return {
                    'uuid': rg.uuid,
                    'start_time': rg.start_time,
                    'end_time': rg.end_time,
                    'fields': sorted(_ba.parse_fields(raw).keys()),
                    'config': {
                        'category': rg.config.category,
                        'mode': {
                            'mode': rg.config.mode.mode,
                            'ai': bool(rg.config.mode.ai),
                            'ai_level': int(rg.config.mode.detail_rule.ai_level),
                        },
                        'meta': {
                            'room_id': rg.config.meta.room_id,
                            'mode_id': rg.config.meta.mode_id,
                            'contest_uid': rg.config.meta.contest_uid,
                        },
                    },
                    'accounts': [
                        {'account_id': a.account_id, 'seat': a.seat,
                         'nickname': a.nickname,
                         'avatar_id': a.avatar_id,
                         'title': a.title,
                         'verified': a.verified,
                         'avatar_frame': a.avatar_frame,
                         'character': {
                             'charid': a.character.charid,
                             'level': a.character.level,
                             'skin': a.character.skin,
                         } if a.HasField('character') else None,
                         'views_count': len(a.views),
                         'level': {'id': a.level.id, 'score': a.level.score},
                         'level3': {'id': a.level3.id, 'score': a.level3.score}}
                        for a in rg.accounts
                    ],
                    'robots': [
                        {'account_id': a.account_id, 'seat': a.seat,
                         'nickname': a.nickname}
                        for a in rg.robots
                    ],
                }
    return None


def main():
    pid = int(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    lines = open('logs/paipu/index.jsonl', encoding='utf-8').read().splitlines()
    recs = {}
    for l in lines:
        try:
            r = json.loads(l)
        except Exception:
            continue
        u = r.get('uuid')
        if u and (u not in recs or r.get('start_time', 0) > recs[u].get('start_time', 0)):
            recs[u] = r
    ordered = sorted(recs.values(), key=lambda r: r.get('start_time', 0), reverse=True)[:n]
    uuids = [r['uuid'] for r in ordered]
    print('targets:', len(uuids), uuids[:3], '...', flush=True)
    t0 = time.time()
    found = find_heads(pid, uuids)
    print(f'found {len(found)}/{len(uuids)} in {time.time()-t0:.1f}s', flush=True)
    out = []
    for u in uuids:
        h = found.get(u)
        if not h:
            print('MISS', u)
            continue
        accounts = h.get('accounts') or []
        robots = h.get('robots') or []
        mode = (h.get('config') or {}).get('mode') or {}
        verdict = 'ALL_HUMAN' if accounts and not robots else ('HAS_ROBOT' if robots else 'UNKNOWN')
        st = h.get('start_time')
        ts = time.strftime('%m-%d %H:%M:%S', time.localtime(st)) if st else '?'
        names = ', '.join(f"{a['nickname']}({a['account_id']})" for a in accounts)
        print(f"[{verdict}] {ts} {u} mode={mode.get('mode')} ai={mode.get('ai')} "
              f"accounts={len(accounts)} robots={len(robots)} | {names}", flush=True)
        out.append({'uuid': u, 'verdict': verdict, 'head': h})
    with open('logs/paipu_audit_last10.json', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)


if __name__ == '__main__':
    main()
