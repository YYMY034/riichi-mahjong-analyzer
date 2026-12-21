# -*- coding: utf-8 -*-
"""统计实盘日志里"危险警告"的档位分布(纯解析,不跑引擎)。

用途:离线还原的档位有系统性偏低(快照时点早一拍),所以"极端档会不会真触发"
必须看**实盘日志自己的档位分布**,不能看还原器的分布。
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
    hist = {}
    n = 0
    files = 0
    tiles_ge9 = {}
    for f in sorted(glob.glob(pat)):
        try:
            data = json.load(io.open(f, encoding='utf-8'))
        except Exception:
            continue
        files += 1
        for rd in H.parse_rounds(f, want=('warn',)):
            for o in rd.obs:
                n += 1
                lv = o.get('level')
                hist[lv] = hist.get(lv, 0) + 1
                if isinstance(lv, int) and lv >= 9:
                    k = str(o.get('tile'))
                    tiles_ge9[k] = tiles_ge9.get(k, 0) + 1

    print('扫描文件 %d 个,危险警告 %d 条' % (files, n))
    for k in sorted(hist, key=lambda x: (x is None, x)):
        print('   档 %-4s : %4d  (%.1f%%)'
              % (k, hist[k], 100.0 * hist[k] / max(1, n)))
    for thr in (7, 8, 9, 10):
        c = sum(hist[k] for k in hist if isinstance(k, int) and k >= thr)
        print('   >=%-2d : %4d  (%.1f%%)' % (thr, c, 100.0 * c / max(1, n)))
    if tiles_ge9:
        top = sorted(tiles_ge9.items(), key=lambda kv: -kv[1])[:12]
        print('   >=9 的牌: ' + ', '.join('%s×%d' % (a, b) for a, b in top))


if __name__ == '__main__':
    main()