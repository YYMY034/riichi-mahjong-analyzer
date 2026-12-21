# -*- coding: utf-8 -*-
"""实盘档位 → 点炮率:把"分析时写入日志的危险档位"配对到"实际打出的那张牌"。

配对口径:同一局内按消息序号扫描,记住最近一条 warn 的档位,遇到 mine(我出牌)
就配对并检查该出牌之后是否被荣和。窗口用已在上游校准过的 ronned_after(mine.k)。
"""
import glob
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import replay_danger_calibration as H  # noqa: E402


def main():
    pat = sys.argv[1] if len(sys.argv) > 1 else 'logs/replay_202610*.json'
    # (level, tile_str) -> [n, ron]  —— level 用 -1 表示"这一手没有危险警告"
    by_lv = {}
    total = 0
    for f in sorted(glob.glob(pat)):
        try:
            json.load(io.open(f, encoding='utf-8'))
        except Exception:
            continue
        for rd in H.parse_rounds(f, want=('warn', 'mine', 'ron')):
            obs = sorted(rd.obs, key=lambda o: o['k'])
            pending = None          # 最近一条 warn 的 (level, tile, k)
            for o in obs:
                if o['kind'] == 'warn':
                    pending = (o.get('level'), str(o.get('tile')), o['k'])
                    continue
                if o['kind'] != 'mine':
                    continue
                # 只配对"紧邻分析"的那一手:warn 必须在我这次出牌之前
                lv = -1
                mt = str(o.get('tile'))
                if pending is not None and pending[2] < o['k']:
                    # 严格口径:只有"实际打出的牌 == 被警告的牌"才算数,
                    # 排除"警告了 A 但打的是 B"的状态级混淆。
                    if pending[1] == mt:
                        lv = pending[0]
                    else:
                        lv = -2          # 有警告但牌不一致(对照臂)
                pending = None
                key = lv
                total += 1
                hit = H.ronned_after(rd, o['k'])
                d = by_lv.setdefault(key, [0, 0])
                d[0] += 1
                if hit:
                    d[1] += 1

    print('[实盘档位→点炮] 配对样本 %d 手' % total)
    print('   档  | 样本 | 点炮 |  点炮率  |   95%CI')
    for lv in sorted(by_lv):
        n, k = by_lv[lv]
        lo, hi = H.wilson(k, n)
        tag = '无警告' if lv == -1 else ('档%d' % lv)
        if lv == -2:
            tag = '警告了别的牌'
        print('   %-6s | %4d | %4d |  %5.1f%%  | %.1f%%~%.1f%%'
              % (tag, n, k, 100.0 * k / max(1, n), 100.0 * lo, 100.0 * hi))
    print()
    for thr in (5, 6, 7, 8, 9):
        hi_n = sum(v[0] for l, v in by_lv.items()
                   if l != -1 and l != -2 and l >= thr)
        hi_k = sum(v[1] for l, v in by_lv.items()
                   if l != -1 and l != -2 and l >= thr)
        lo_n = sum(v[0] for l, v in by_lv.items()
                   if l == -1 or (l != -2 and l < thr))
        lo_k = sum(v[1] for l, v in by_lv.items()
                   if l == -1 or (l != -2 and l < thr))
        if thr == 5:
            al_n = sum(v[0] for l, v in by_lv.items() if l == -2)
            al_k = sum(v[1] for l, v in by_lv.items() if l == -2)
            print('   [对照] 警告了别的牌(牌不一致): %d/%d=%.1f%%'
                  % (al_k, al_n, 100.0 * al_k / max(1, al_n)))
            print()
        hr = 100.0 * hi_k / max(1, hi_n)
        lr = 100.0 * lo_k / max(1, lo_n)
        print('   阈值%d: 高危(警告>=%d) %d/%d=%.1f%%  vs 其余 %d/%d=%.1f%%  '
              '⇒ 倍率 %s'
              % (thr, thr, hi_k, hi_n, hr, lo_k, lo_n, lr,
                 ('%.1f' % (hr / lr)) if lr > 0 else 'inf'))


if __name__ == '__main__':
    main()