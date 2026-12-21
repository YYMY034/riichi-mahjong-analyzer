# -*- coding: utf-8 -*-
"""解析日志手牌串，计算每个 14 张态的所有合法切法及其和牌等待集。
用于核对"听九筒7条"/"听68万"两手在各时间点的真实待牌。"""
import json, sys

def parse_hand(s):
    """'12366699m 11689p 4s 25z' -> 34 长列表（赤宝 0m/0p 并入 5）"""
    cnt = [0]*34
    suit_off = {'m':0, 'p':9, 's':18, 'z':27}
    for tok in s.split():
        suit = tok[-1]
        off = suit_off[suit]
        for ch in tok[:-1]:
            v = int(ch)
            if v == 0:      # 赤 5
                v = 5
            cnt[off + v - 1] += 1
    return cnt

def can_form(cnt, n_blocks, n_pairs):
    """递归判定 cnt 能否分解为 n_blocks 个面子 + n_pairs 个雀头"""
    # 找第一张非空牌
    i = -1
    for k in range(34):
        if cnt[k] > 0:
            i = k
            break
    if i < 0:
        return n_blocks == 0 and n_pairs == 0
    if cnt[i] >= 3 and n_blocks > 0:
        cnt[i] -= 3
        ok = can_form(cnt, n_blocks-1, n_pairs)
        cnt[i] += 3
        if ok: return True
    if cnt[i] >= 2 and n_pairs > 0:
        cnt[i] -= 2
        ok = can_form(cnt, n_blocks, n_pairs-1)
        cnt[i] += 2
        if ok: return True
    if n_blocks > 0 and i < 27 and (i % 9) <= 6 and cnt[i+1] > 0 and cnt[i+2] > 0:
        cnt[i] -= 1
        for d in (1, 2): cnt[i+d] -= 1
        ok = can_form(cnt, n_blocks-1, n_pairs)
        cnt[i] += 1
        for d in (1, 2): cnt[i+d] += 1
        if ok: return True
    return False

def is_agari(cnt):
    """13 张（+将和的那张已并入）是否和牌：标准形 4面子1雀头 / 七对"""
    if sum(cnt) == 14:
        pass
    # 七对（14 张 = 7 个对子）
    if sum(cnt) == 14 and all(c in (0, 2) for c in cnt) and sum(1 for c in cnt if c == 2) == 7:
        return True
    # 标准形
    for i in range(34):
        if cnt[i] >= 2:
            cnt[i] -= 2
            ok = can_form(cnt, 4, 0)
            cnt[i] += 2
            if ok: return True
    return False

def waits_of_13(cnt13):
    """13 张态的等待集：加哪张牌能和"""
    out = []
    for t in range(34):
        if cnt13[t] >= 4: continue
        c = list(cnt13); c[t] += 1
        if is_agari(c): out.append(t)
    return out

NAME = {}
for v in range(1, 10):
    NAME[v-1]   = f"{v}万"
    NAME[9+v-1] = f"{v}筒"
    NAME[18+v-1]= f"{v}条"
for v, nm in enumerate(['东','南','西','北','白','发','中'], 1):
    NAME[27+v-1] = nm

def hand_str(cnt):
    parts = []
    for off, su in ((0,'万'), (9,'筒'), (18,'条')):
        t = ''.join(str(v) for v in range(1, 10) for _ in range(cnt[off+v-1]))
        if t: parts.append(t + su)
    z = ''.join('东南西北白发中'[k-27] for k in range(27, 34) for _ in range(cnt[k]))
    if z: parts.append(z)
    return ' '.join(parts)

def analyze_14(h14):
    """14 张态：返回 [(切牌, 切后13张等待集), ...] 只列能听牌的切法"""
    res = []
    for t in range(34):
        if h14[t] == 0: continue
        c = list(h14); c[t] -= 1
        w = waits_of_13(c)
        if w:
            res.append((NAME[t], [NAME[x] for x in w]))
    return res

def extract(path, lo, hi):
    d = json.load(open(path, encoding='utf-8'))
    out = []
    for e in d['events']:
        m = e['details'].get('message', '')
        t = e['timestamp'][11:19]
        if lo <= t <= hi and '手牌更新' in m and '(回合=True)' in m:
            body = m.split(':', 1)[1].strip()
            n = int(body.split('张')[0])
            rest = body.split('张', 1)[1].split('(回合')[0].strip()
            out.append((t, n, rest))
    return out

if __name__ == '__main__':
    path = sys.argv[1]
    lo, hi = sys.argv[2], sys.argv[3]
    states = extract(path, lo, hi)
    seen = set()
    for t, n, rest in states:
        key = rest
        if key in seen: continue
        seen.add(key)
        if n != 14:
            print(f"{t}  {n}张 {rest}  (非14张态，跳过)")
            continue
        h = parse_hand(rest)
        if sum(h) != 14:
            print(f"{t}  解析异常 {rest} -> {sum(h)}张")
            continue
        r = analyze_14(h)
        if not r:
            print(f"{t}  14张 {rest}  ⇒ 无任何听牌切法（未听）")
        else:
            print(f"{t}  14张 {rest}")
            for tile, w in r:
                print(f"        切{tile} ⇒ 听 {'/'.join(w)}")
