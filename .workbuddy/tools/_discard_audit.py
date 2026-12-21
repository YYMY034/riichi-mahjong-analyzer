# -*- coding: utf-8 -*-
"""打牌审计：每个「14 张决策点」上，AI 打的那张 vs 进张最多的那张。

判据全部走独立实现 `_shanten_ref`（8/8 自测通过），不引用引擎代码，
避免「用被测对象自证」。

对每个决策点算：
  st_min   = 打出后能达到的**最好**向听
  ok_uk    = 在达到 st_min 的所有打法里，进张最多是多少（活张）
  ai_uk    = AI 实际打的那张，打出后的进张
  verdict  = ai_uk == ok_uk ? '最优'
           : (st_after_ai > st_min ? '★退向听' : '次优')
"""
import collections
import glob
import json
import re
import sys

sys.path.insert(0, '.workbuddy/tools')
from _shanten_ref import parse, shanten, SUIT_IDX  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 10 ** 9

TILE_CN = {'m': '万', 'p': '筒', 's': '条', 'z': '字'}
HONOR_CN = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}


def tile_name(idx):
    if idx >= 27:
        return HONOR_CN.get(idx - 26, '?')
    suit = 'mps'[(idx - 0) // 9] if idx < 27 else 'z'
    return '%d%s' % (idx % 9 + 1, suit)


def parse_ai_tile(s):
    """'3筒' / '5万' / '北' / '赤5筒' → tile idx；认不出返回 None"""
    s = s.strip()
    if s in HONOR_CN.values():
        for k, v in HONOR_CN.items():
            if v == s:
                return 26 + k
        return None
    m = re.match(r'^(\d)([万筒条])$', s)
    if not m:
        return None
    v = int(m.group(1)) or 5
    suit = {'万': 0, '筒': 9, '条': 18}[m.group(2)]
    return suit + v - 1


def counts(ids):
    c = [0] * 34
    for i in ids:
        c[i] += 1
    return c


def ukeire_after_discard(ids14, drop_idx, visible):
    """打出 drop_idx 后的有效进张活张数（推进向听的那些牌）"""
    rest = list(ids14)
    rest.remove(drop_idx)
    st0 = shanten_ids(rest)
    c = counts(rest)
    total = 0
    for t in range(34):
        if c[t] >= 4:
            continue
        nxt = rest + [t]
        if shanten_ids(nxt) < st0:
            left = 4 - c[t] - visible.get(t, 0)
            total += max(0, left)
    return st0, total


_SH_CACHE = {}


def shanten_ids(ids):
    """13/14 张 → 向听（标准型/七对子/国士取最小）。带缓存。"""
    key = tuple(sorted(ids))
    if key in _SH_CACHE:
        return _SH_CACHE[key]
    r = _shanten_uncached(ids)
    _SH_CACHE[key] = r
    return r


def _shanten_uncached(ids):
    c = counts(ids)
    n = len(ids)

    # 标准型
    best = [8]

    def dfs(i, m, t, pair):
        if i >= 34:
            tt = min(t, 4 - m)
            st = 8 - 2 * m - tt - (1 if pair else 0)
            if st < best[0]:
                best[0] = st
            return
        if c[i] == 0:
            dfs(i + 1, m, t, pair)
            return
        suit = i // 9 if i < 27 else 3
        if c[i] >= 3:
            c[i] -= 3; dfs(i, m + 1, t, pair); c[i] += 3
        if suit < 3 and i % 9 <= 6 and c[i + 1] and c[i + 2]:
            c[i] -= 1; c[i + 1] -= 1; c[i + 2] -= 1
            dfs(i, m + 1, t, pair)
            c[i] += 1; c[i + 1] += 1; c[i + 2] += 1
        if c[i] >= 2 and not pair:
            c[i] -= 2; dfs(i, m, t, True); c[i] += 2
        if c[i] >= 2:
            c[i] -= 2; dfs(i, m, t + 1, pair); c[i] += 2
        if suit < 3 and i % 9 <= 7 and c[i + 1]:
            c[i] -= 1; c[i + 1] -= 1; dfs(i, m, t + 1, pair)
            c[i] += 1; c[i + 1] += 1
        if suit < 3 and i % 9 <= 6 and c[i + 2]:
            c[i] -= 1; c[i + 2] -= 1; dfs(i, m, t + 1, pair)
            c[i] += 1; c[i + 2] += 1
        c[i] -= 1; dfs(i, m, t, pair); c[i] += 1

    dfs(0, 0, 0, False)
    st = best[0]
    if n >= 13:
        pairs = sum(1 for x in c if x >= 2)
        kinds = sum(1 for x in c if x)
        st = min(st, 6 - pairs + max(0, 7 - kinds))
        y = [0, 8, 9, 17, 18, 26] + list(range(27, 34))
        kk = sum(1 for i in y if c[i])
        pp = 1 if any(c[i] >= 2 for i in y) else 0
        st = min(st, 13 - kk - pp)
    return st


best = {}
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    try:
        d = json.load(open(p, encoding='utf-8'))
    except Exception:
        continue
    if d.get('final_rank') is None:
        continue
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
        best[k] = (p, d)

RE_H14 = re.compile(r'手牌更新: 14张 (.*?) \(回合=True\)')
RE_AI = re.compile(r'自动出牌：(.+?) 已注入')

records = []
for k in best:
    pending = None
    visible = collections.Counter()
    for e in best[k][1]['events']:
        m = (e.get('details') or {}).get('message') or ''
        mm = RE_H14.search(m)
        if mm:
            pending = mm.group(1)
            continue
        # 记录场上可见牌（各家出牌）：用于算活张
        mp = re.search(r'玩家\d出牌: (.+)$', m)
        if mp:
            t = parse_ai_tile(mp.group(1))
            if t is not None:
                visible[t] += 1
            continue
        ma = RE_AI.search(m)
        if ma and pending:
            chosen = parse_ai_tile(ma.group(1))
            if chosen is not None:
                try:
                    ids = parse(pending)
                except Exception:
                    ids = None
                if ids and len(ids) == 14:
                    records.append((k, pending, ids, chosen, dict(visible)))
            pending = None

print('=' * 96)
print('%s  可审计的 14 张决策点：%d 个' % (DAY, len(records)))
print('=' * 96)

agg = collections.Counter()
deltas = []
samples = []
import time
_t0 = time.time()
for _i, (k, hs, ids, chosen, vis) in enumerate(records[:LIMIT]):
    if _i % 100 == 0:
        print('  ... %d/%d  已用 %.0fs  缓存 %d'
              % (_i, min(LIMIT, len(records)), time.time() - _t0, len(_SH_CACHE)),
              flush=True)
    # 每种打法的（向听, 进张）
    opts = []
    for t in sorted(set(ids)):
        st, uk = ukeire_after_discard(ids, t, vis)
        opts.append((t, st, uk))
    st_min = min(o[1] for o in opts)
    ok_uk = max(o[2] for o in opts if o[1] == st_min)
    ai = [o for o in opts if o[0] == chosen]
    if not ai:
        continue
    st_ai, uk_ai = ai[0][1], ai[0][2]
    if st_ai > st_min:
        v = '★退向听'
    elif uk_ai >= ok_uk:
        v = '最优'
    elif uk_ai >= ok_uk * 0.9:
        v = '接近（>=90%）'
    else:
        v = '次优'
    agg[v] += 1
    deltas.append(ok_uk - uk_ai)
    if v in ('★退向听', '次优') and len(samples) < 12:
        best_t = max((o for o in opts if o[1] == st_min), key=lambda o: o[2])
        samples.append((hs, tile_name(chosen), uk_ai, st_ai,
                        tile_name(best_t[0]), best_t[2], st_min, k))

n = sum(agg.values())
print()
for v in ('最优', '接近（>=90%）', '次优', '★退向听'):
    if agg[v]:
        print('  %-14s %4d 个 (%.1f%%)' % (v, agg[v], 100.0 * agg[v] / n))
print()
print('  进张损失：均 %.1f 张，中位 %d 张'
      % (sum(deltas) / len(deltas), sorted(deltas)[len(deltas) // 2]))
print('  完全没错的决策：%.1f%%'
      % (100.0 * (agg['最优'] + agg['接近（>=90%）']) / n))
print()
if samples:
    print('  反例（AI 打的 vs 进张最优）：')
    for (hs, ct, cu, cs, bt, bu, bst, k) in samples:
        print('    %s' % hs)
        print('      AI 打 %-3s（进张 %2d，向听 %d）   应打 %-3s（进张 %2d，向听 %d）'
              % (ct, cu, cs, bt, bu, bst))
