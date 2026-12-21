# -*- coding: utf-8 -*-
"""r57.91 探针：08:18:46 那手（剩余牌 17）到底该打什么？

用户质疑：「这个牌山没剩多少牌的时候，不是得尽快听牌吗，流局扣点数的，
这个5打的不好」。

口径：
  · 向听 —— 独立实现 _shanten_ref（不引用引擎，避免"用被测对象自证"）
  · 可见牌 —— 从 events 重建该局**全部舍牌 + 副露 + 宝牌指示牌**
    （不能拿自己手牌当 visible，那会把自己的牌重复扣两次）
  · 到听牌概率 —— 牌山 WALL 张是「未见面 56 张」的随机子集，
    故每摸一张命中率 ≈ 进张 / 未见面张数
"""
import json
import re
import sys

sys.path.insert(0, '.workbuddy/tools')
sys.stdout.reconfigure(encoding='utf-8')

from _shanten_ref import parse, _std, _chiitoi, _kokushi

SESSION = 'logs/mahjong_session_20261101_082844_on_close.json'
ROUND_START = 1259       # 「对局初始化」idx
DECIDE_IDX = 1918        # 「手牌更新: 14张 5999m 23566p 12356s」idx
WALL = 17                # 同一时刻「剩余牌: 17」
HAND = '5999m 23566p 12356s'

CN = {}
for _s, _n in (('m', '万'), ('p', '筒'), ('s', '条')):
    for _v in range(1, 10):
        CN[_s + str(_v)] = str(_v) + _n
for _v, _n in zip(range(1, 8), '东南西北白发中'):
    CN['z' + str(_v)] = _n
NAME2IDX = {v: k for k, v in CN.items()}
SUIT_BASE = {'m': 0, 'p': 9, 's': 18, 'z': 27}


def name(idx):
    if idx < 9:
        return CN['m' + str(idx + 1)]
    if idx < 18:
        return CN['p' + str(idx - 8)]
    if idx < 27:
        return CN['s' + str(idx - 17)]
    return CN['z' + str(idx - 26)]


def tile_idx(cn_name):
    """中文牌名 -> 0..33；认不出返回 None。"""
    key = NAME2IDX.get(cn_name)
    if not key:
        return None
    return SUIT_BASE[key[0]] + int(key[1:]) - 1


def to_cnt(tiles):
    c = [0] * 34
    for t in tiles:
        c[t] += 1
    return c


def sh(cnt):
    n = sum(cnt)
    return min(_std(list(cnt)), _chiitoi(cnt, n), _kokushi(cnt, n))


def ukeire(cnt13, visible):
    base = sh(cnt13)
    tot, detail = 0, []
    for t in range(34):
        left = 4 - cnt13[t] - visible[t]
        if left <= 0:
            continue
        c2 = list(cnt13)
        c2[t] += 1
        if sh(c2) < base:
            tot += left
            detail.append((name(t), left))
    return base, tot, detail


def build_visible():
    """重建本局场上可见牌（舍牌 + 副露 + 宝牌指示），不含我的手牌。"""
    d = json.load(open(SESSION, encoding='utf-8'))
    evs = d['events']
    seen = []
    for i in range(ROUND_START, DECIDE_IDX + 1):
        s = json.dumps(evs[i].get('details'), ensure_ascii=False)
        # 舍牌
        for m in re.finditer(r'玩家(\d)出牌: (\S+?)\"', s):
            if m.group(1) != '1':          # 玩家1 = 我（my_seat=1）
                t = tile_idx(m.group(2))
                if t is not None:
                    seen.append(t)
        # 副露（碰/吃/杠）
        for m in re.finditer(r'(?:碰|吃|杠) ?[:：] ?(\S+?)\"', s):
            t = tile_idx(m.group(1))
            if t is not None:
                seen.append(t)
    return to_cnt(seen), len(seen)


def main():
    tiles = parse(HAND)
    assert len(tiles) == 14, len(tiles)
    cnt14 = to_cnt(tiles)

    vis, n_vis = build_visible()
    print('=' * 84)
    print('手牌 14 张：%s    剩余牌山 %d 张' % (HAND, WALL))
    print('场上可见（不含我手牌）：%d 张' % n_vis)
    print('=' * 84)

    rows = []
    for t in sorted(set(tiles)):
        c13 = list(cnt14)
        c13[t] -= 1
        st, uk, det = ukeire(c13, vis)
        rows.append((name(t), st, uk, det))
    rows.sort(key=lambda r: (r[1], -r[2]))

    print('\n候选（按 出后向听 ↑、进张 ↓ 排序）：')
    print('  %-5s %-5s %-5s %s' % ('打', '向听', '进张', '进张明细'))
    for nm, st, uk, det in rows:
        print('  %-5s %-5d %-5d %s'
              % (nm, st, uk, ' '.join('%s×%d' % (a, b) for a, b in det)))

    # 未见面张数 = 136 - 我手牌14 - 场上可见
    unseen = 136 - 14 - n_vis
    my_draws = max(1, WALL // 4)
    print('\n未见面 %d 张（其中牌山 %d 张）⇒ 我大约还能摸 %d 次'
          % (unseen, WALL, my_draws))

    def p_tenpai(uk):
        p_miss = 1.0
        for i in range(my_draws):
            u = max(1, unseen - 4 * i)
            p_miss *= (1.0 - min(1.0, uk / float(u)))
        return 1.0 - p_miss

    print('\n本局到听牌概率：')
    for nm, st, uk, _ in rows:
        if st <= 1:
            print('  打 %-4s 向听%d 进张%-3d ⇒ ≈ %5.1f%%' % (nm, st, uk, 100 * p_tenpai(uk)))
        else:
            print('  打 %-4s 向听%d 进张%-3d ⇒ ≈   ~0%%（差 2 档，剩 %d 次摸牌不够）'
                  % (nm, st, uk, my_draws))

    print('\n【引擎当时的选择】5万（向听1，自报进张15，危险度7，守门阈值8 ⇒ 判"安全"）')
    print('【进张护栏拦下的】5条（进张多，但向听 1→2）')


if __name__ == '__main__':
    main()
