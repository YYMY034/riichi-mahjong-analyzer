# -*- coding: utf-8 -*-
"""用 (seed, turn) 精确对账：我方每个 dahai 事件下标 vs 导出的决策下标。"""
import glob, json, os, sys, collections
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MJAI = os.path.join(ROOT, 'logs', 'mjai')


def scan(path):
    """→ (seat, {dahai 事件下标}, {所有我方动作下标:type}, n_kyoku)"""
    seat = None
    dahai = set()
    kinds = {}
    nk = 0
    idx = -1
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            idx += 1
            ev = json.loads(line)
            t = ev.get('type')
            if t == 'start_kyoku':
                nk += 1
                th = ev.get('tehais') or []
                cand = [i for i, h in enumerate(th)
                        if len([x for x in (h or []) if x != '?']) >= 13]
                seat = cand[0] if len(cand) == 1 else None
                continue
            if seat is None:
                continue
            if ev.get('actor') == seat:
                kinds[idx] = t
                if t == 'dahai':
                    dahai.add(idx)
    return seat, dahai, kinds, nk


def main():
    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    d = np.load(os.path.join(HERE, 'buffer', 'real_v6.npz'), allow_pickle=True)
    ptr = d['ptr'].astype(np.int64); seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64)
    T = collections.defaultdict(set)
    for i in range(len(ptr) - 1):
        T[int(seed[i])].add(int(turn[i]))

    miss_kind = collections.Counter()
    extra_kind = collections.Counter()
    n_dahai = n_got = n_miss = n_extra = 0
    no_seat = 0
    for gi in sorted(T):
        seat, dahai, kinds, nk = scan(files[gi])
        if seat is None:
            no_seat += 1
            continue
        got = T[gi]
        miss = dahai - got
        extra = got - dahai
        n_dahai += len(dahai); n_got += len(got)
        n_miss += len(miss); n_extra += len(extra)
        for m in miss:
            miss_kind[kinds.get(m, '?')] += 1
        for e in extra:
            extra_kind[kinds.get(e, '不在我方动作里')] += 1

    print('我方 dahai %d / 导出决策 %d / 漏 %d / 多 %d / 座位不明 %d 局'
          % (n_dahai, n_got, n_miss, n_extra, no_seat))
    print('精确覆盖率 %.1f%%' % (100.0 * n_got / max(n_dahai, 1)))
    print('\n漏掉的决策，事件类型是：')
    for k, v in miss_kind.most_common(10):
        print('  %-16s %5d' % (k, v))
    print('\n多出来的决策，对应事件类型是：')
    for k, v in extra_kind.most_common(10):
        print('  %-16s %5d' % (k, v))


if __name__ == '__main__':
    main()
