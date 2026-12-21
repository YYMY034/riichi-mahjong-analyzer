# -*- coding: utf-8 -*-
"""反推 seed → 局名 的正确映射（第二版：用**打出的牌序列**做指纹）。

第一版只用 review 下标集合，215/436 多解（不同局的 turn 集合高度重叠）。
这里再加一道硬约束：npz 里每个决策都存了 `actual`（我实际打出的那张牌），
而每局的「我方 dahai 序列」可以直接从 mjson 读出来。
于是判据变成：`actual_seq(seed)` 必须是 `dahai_seq(name)` 的**有序子序列**，
且两者计数接近。牌序列基本唯一，足够把多解压到唯一解。

★为什么必须做这件事★
`seed` 是「成功局计数器」，不是文件下标：某局导出失败就不递增，
后面的 seed 整体前移。v5 成功 355 局、v6 成功 436 局，
实测 **275/355 个 seed 在两版之间错位**。
任何按 seed 分组的跨版本对比（包括配对检验）都会把 A 局的预测
和 B 局的标签比在一起 —— 数字看着合理，结论完全无效。
"""
import glob
import json
import os
import sys
import collections

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MJAI = os.path.join(ROOT, 'logs', 'mjai')


def my_dahai_seq(path):
    """→ (我方座位, [我打出的牌...])，按事件顺序。"""
    seat = None
    seq = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            t = ev.get('type')
            if t == 'start_kyoku':
                th = ev.get('tehais') or []
                cand = [i for i, h in enumerate(th)
                        if len([x for x in (h or []) if x != '?']) >= 13]
                seat = cand[0] if len(cand) == 1 else None
                continue
            if seat is None:
                continue
            if t == 'dahai' and ev.get('actor') == seat:
                seq.append(str(ev.get('pai')))
    return seat, seq


def is_subseq(small, big):
    it = iter(big)
    return all(any(x == y for y in it) for x in small)


def main(npz):
    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    d = np.load(os.path.join(HERE, npz), allow_pickle=True)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    pai = np.asarray(d['pai']).astype(str)
    # `actual` 是**全局候选行号**（base + 决策内序号），不是牌面
    actual = np.asarray(d['actual']).astype(np.int64)

    n_dec = len(ptr) - 1
    # `actual` 是**决策级**（每个决策一条），不是候选级
    assert len(actual) == n_dec, (len(actual), n_dec)
    S = collections.defaultdict(list)
    for i in range(n_dec):
        S[int(seed[i])].append(pai[int(actual[i])])

    # 只对可能成功的局建索引（全部 444 个，反正便宜）
    games = []
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        seat, seq = my_dahai_seq(path)
        if seat is None or len(seq) < 2:
            continue
        games.append((name, seq))

    mapping = {}
    ambiguous = 0
    none_ = 0
    for s in sorted(S):
        a = S[s]
        cand = [n for n, seq in games
                if len(seq) >= len(a) and is_subseq(a, seq)
                and len(seq) - len(a) <= 8]
        if len(cand) == 1:
            mapping[s] = cand[0]
        elif len(cand) > 1:
            ambiguous += 1
            if ambiguous <= 3:
                print('  多解 seed %d：%s' % (s, cand[:4]))
        else:
            none_ += 1
            if none_ <= 3:
                print('  无解 seed %d：actual %s' % (s, a[:10]))
    print('%s：seed %d → 唯一解 %d / 多解 %d / 无解 %d'
          % (os.path.basename(npz), len(S), len(mapping), ambiguous, none_))
    used = collections.Counter(mapping.values())
    dup = {k: v for k, v in used.items() if v > 1}
    print('  映射冲突（同一局被多个 seed 认领）：%d' % len(dup))
    out = os.path.join(HERE, 'buffer',
                       'seedmap_%s.json' % os.path.basename(npz).replace('.npz', ''))
    json.dump({str(k): v for k, v in mapping.items()},
              open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('  → %s' % out)
    return mapping


if __name__ == '__main__':
    for p in (sys.argv[1:] or ['buffer/real_v6.npz', 'buffer/real_v5.npz']):
        main(p)
