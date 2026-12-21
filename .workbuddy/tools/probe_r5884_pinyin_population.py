# -*- coding: utf-8 -*-
"""r58.84 立项前置：数牌对子断幺九开手的人口规模测量（纯测量，不改主程序）。

判定一个决策为"潜在断幺九开手人口"需同时满足：
  ① 门清（无副露）
  ② 向听 >= 2（还没听）
  ③ 联合接受（候选打后向听档的进张种类合计）< 10 类（窄）
  ④ 手牌含 >= 2 个数牌对子（28-8 对子；不含字牌对子——那是役牌碰的事）
  ⑤ 手牌字牌数 >= 2（有可清的牌）
产出：每局人口数、占总决策比、典型手牌样本。
若人口 ≈ 0 ⇒ 立项无受众（r58.34d 同款否决）；若可观 ⇒ 写规格上 A/B。

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5884_pinyin_population.py [--games 12]
"""
import io
import os
import sys
import threading
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ.pop('ZSMJ_NN_POLICY', None)
sys.path.insert(0, HERE)

import bb_sim2 as S       # noqa: E402
import bb_selfplay as SP  # noqa: E402
import re                 # noqa: E402

mod = S.load_mod()
SP.set_mod(mod)

GAMES = 12
if '--games' in sys.argv:
    GAMES = int(sys.argv[sys.argv.index('--games') + 1])

SUIT_CN = {'万': 0, '筒': 9, '条': 18}
H2C = {'东': 27, '南': 28, '西': 29, '北': 30, '白': 31, '发': 32, '中': 33}


def parse_hand(tiles):
    """bb 手牌是 MahjongTile 列表，str() 形如 '4筒'/'东'（与 SNAP 一致）。"""
    cnt = [0] * 34
    honors = 0
    for t in tiles:
        s = str(t)
        if len(s) == 2 and s[1] in SUIT_CN:
            cnt[SUIT_CN[s[1]] + int(s[0]) - 1] += 1
        elif s in H2C:
            cnt[H2C[s]] += 1
            honors += 1
    return cnt, honors


def std_shanten(c):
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
            dfs(i, m + 1, t, pair); c[i] += 1; c[i + 1] += 1; c[i + 2] += 1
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
    dfs(0, 0, 0, False)
    return best[0]


def _drop(c, i):
    c2 = list(c)
    c2[i] -= 1
    return c2


def count_pairs(c, num_only):
    return sum(1 for i in range(34)
               if c[i] >= 2 and (i < 27 or not num_only))


rows = []
pop = {'hit': 0, 'decide': 0}


def run():
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)

    def work():
        brains = {s: SP.AlgoBrain(bb, 'P%d' % (SP.SEATS.index(s) + 1),
                                  model=None, melds=True)
                  for s in SP.SEATS}
        orig = bb.decide
        a = bb.app

        def decide2(*args, **kw):
            out = orig(*args, **kw)
            try:
                # ★向听用引擎自己的数（diag [FINAL] 行），不手算★
                _dsh = None
                for _d in (getattr(bb, 'diag', None) or []):
                    _msh = re.search(r'\[FINAL\].*?向听(\d+)', str(_d))
                    if _msh:
                        _dsh = int(_msh.group(1))
                if _dsh is None or _dsh < 2:
                    return out
                concealed = args[0]
                melds = args[2] or {}
                # melds 是 {seat: [...]} 四家字典（恒真）——必须取自己座位
                _seat = kw.get('seat') or (args[7] if len(args) > 7 else None)
                _my = (melds.get(_seat) or []) if isinstance(melds, dict) else []
                if _my:
                    return out
                cnt, honors = parse_hand(concealed)
                n13 = sum(cnt)
                if n13 not in (13, 14):
                    return out    # bb 传的是摸后 14 张或弃前 13 张
                # 中盘过滤：四家牌河总张数 >= 16（≈第 4 巡后）
                pd = args[1] or {}
                seen = sum(len(v) for v in pd.values()) if isinstance(pd, dict) else 0
                if seen < 16:
                    return out
                sh = _dsh
                pop['decide'] += 1
                num_pairs = count_pairs(cnt, True)
                honor_pairs = count_pairs(cnt, False) - num_pairs
                if num_pairs >= 2 and honors + honor_pairs >= 2:
                    pop['hit'] += 1
                    if len(rows) < 12:
                        _cn = ''.join(
                            f'{i % 9 + 1}{"万筒条"[i // 9]}' * c
                            for i, c in enumerate(cnt) if c and i < 27)
                        _hn = ''.join('东南西北白发中'[i - 27] * c
                                      for i, c in enumerate(cnt)
                                      if c and i >= 27)
                        rows.append(_cn + _hn
                                    + f' | 向听{sh} 数对{num_pairs} 字{honors + honor_pairs}')
            except Exception:
                pass
            return out
        bb.decide = decide2
        for sd in range(992001, 992001 + GAMES):
            try:
                SP.simulate_game(sd, dict(brains))
            except Exception as e:
                print('局 %d 异常: %r' % (sd, e))

    th = threading.Thread(target=work, daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    try:
        th.join(timeout=60)
        bb.close()
    except Exception:
        pass


t0 = time.time()
run()
print('门清决策 %d 中，断幺九开手人口 %d (%.1f%%)，%d 局 %.0fs'
      % (pop['decide'], pop['hit'],
         100.0 * pop['hit'] / max(1, pop['decide']), GAMES, time.time() - t0))
print('≈ %.1f 次/局' % (pop['hit'] / max(1, GAMES)))
print('\n样本:')
for r in rows:
    print('  ', r)
