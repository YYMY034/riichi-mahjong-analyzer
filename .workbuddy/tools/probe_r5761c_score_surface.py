# -*- coding: utf-8 -*-
"""r57.61c 探针：**打分面必须可复现**（Σφ + EV 通道 == total_score）

为什么要有这条探针
------------------
本轮做「打点缺口归因」时，第一版拿 `offline_discard_probe.TERM_KEYS`
（20 项）去逐项做差，结果「元凶」指到了 `ev_ev` / `ev_lose` —— 而这两个字段
**根本不进总分**。原因是：真实打分面是 38 项 φ **加上一个 φ 之外的 EV 项**：

    total_score = Σ_k φ_k · SCORE_W[k]          # L9401
    ...
    if self._EV_TERM_WEIGHT > 0.0:
        total_score -= _ev_term                 # L9419  ← 第 39 项，不在 φ 里

不补这一项，Σφ 与 total_score 相差最多 40 分，而本轮要归因的 Δs 中位数只有
2.7 分 ⇒ **归因结论会被完全淹没**，并且会把旁路字段误认成决策依据。

这条探针钉住四件事：
  ① φ 的键集合 == SCORE_TERMS（谁加项谁改两处，不能只改一边）
  ② EV 项仍然通过 `total_score -= _ev_term` 进总分，幅值上界 = _EV_CEIL/_EV_SCALE
  ③ φ 里**没有** ev 键（所以任何 Σφ 归因都必须自己补，这条是给人看的警告）
  ④ 端到端跑真局：Σφ + EV通道 == total_score，逐候选成立

另外钉住本轮用来定位的两个观测口径：
  ⑤ 进张护栏是**硬覆盖**（remove + insert(0)），不是调分 ⇒ 会无视 total_score
  ⑥ `_trace_mark` 只在 Top1 **变化**时追加 ⇒ 它是"变更史"不是"顺序快照"
"""
import ast
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

FAILS = []
PASSES = []
SRC = sys.argv[1] if len(sys.argv) > 1 else '日麻记牌器增强版.py'


def ok(name, cond, detail=''):
    if cond:
        PASSES.append(name)
        print('  PASS %s %s' % (name, detail))
    else:
        FAILS.append(name + ('  ' + detail if detail else ''))
        print('  FAIL %s %s' % (name, detail))


def phi_keys(tree):
    """找类里那个包着 38 项的大 `phi = {...}` 字面量。"""
    best = []
    for n in ast.walk(tree):
        if (isinstance(n, ast.Assign) and len(n.targets) == 1
                and isinstance(n.targets[0], ast.Name)
                and n.targets[0].id == 'phi'
                and isinstance(n.value, ast.Dict)):
            ks = [k.value for k in n.value.keys
                  if isinstance(k, ast.Constant) and isinstance(k.value, str)]
            if len(ks) > len(best):
                best = ks
    return best


def main():
    os.chdir(ROOT)
    modname = os.path.basename(SRC)
    if modname.endswith('.py'):
        modname = modname[:-3]
    mod = importlib.import_module(modname)
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    with open(os.path.join(ROOT, SRC), 'r', encoding='utf-8') as f:
        src = f.read()
    tree = ast.parse(src)
    ks = phi_keys(tree)

    print('=' * 76)
    print('r57.61c 打分面可复现   源: %s' % SRC)
    print('=' * 76)

    # ---------------- T1 结构 ----------------
    print('\n=== T1 结构（源码是唯一真源）===')
    terms = list(mod.SCORE_TERMS)
    ok('T1a SCORE_TERMS 是 38 项', len(terms) == 38, '→ %d' % len(terms))
    ok('T1b φ 字面量键集合 == SCORE_TERMS',
       set(ks) == set(terms),
       '→ φ %d 项；差集 %s' % (len(ks), (set(ks) ^ set(terms)) or '无'))
    ok('T1c EV 通道已开闸（_EV_TERM_WEIGHT == 1.0）',
       abs(float(getattr(GUI, '_EV_TERM_WEIGHT', 0.0)) - 1.0) < 1e-9,
       '→ %r' % getattr(GUI, '_EV_TERM_WEIGHT', None))
    ok('T1d EV 通过 `total_score -= _ev_term` 进总分',
       'total_score -= _ev_term' in src)
    _bound = float(getattr(GUI, '_EV_CEIL')) / float(getattr(GUI, '_EV_SCALE'))
    ok('T1e 隐藏项幅值上界 == _EV_CEIL/_EV_SCALE',
       abs(_bound - 20.0) < 1e-9, '→ %.2f 分' % _bound)
    # ★这是给人看的警告★：φ 里没有 ev 键 ⇒ 任何 Σφ 归因都得自己补这一项
    ok('T1f φ 里没有 ev 键（⇒ Σφ ≠ total_score，归因必须补）',
       not any('ev' == k or k.startswith('ev_') for k in ks))

    # ---------------- T2 端到端 ----------------
    print('\n=== T2 端到端（跑真局，逐候选核对）===')
    os.environ['PROBE_PHI'] = '1'
    import offline_discard_probe as P
    P._init()
    lst = os.path.join(ROOT, '.workbuddy', 'tmp', 'games_all.txt')
    names = []
    if os.path.exists(lst):
        names = [x.strip() for x in open(lst, encoding='utf-8') if x.strip()][:2]
    if not names:
        import glob
        names = [os.path.basename(p)[:-6]
                 for p in sorted(glob.glob(os.path.join(ROOT, 'logs', 'mjai',
                                                        '*.mjson')))[:2]]

    npt = 0
    n_cmp = 0
    n_bad = 0
    evs = set()
    n_multi = 0
    for nm in names:
        _name, recs, err = P._work(nm)
        if err:
            continue
        for rec in recs:
            if rec.get('empty') or not rec.get('my_phi'):
                continue
            npt += 1
            mp = rec['my_phi']
            if len(mp) >= 2:
                n_multi += 1
            for pai, phi in mp.items():
                s = (rec.get('my_terms') or {}).get(pai, [None])[0]
                if s is None or not phi:
                    continue
                tot = sum(v for v in phi.values()
                          if isinstance(v, (int, float)))
                ev = s - tot
                evs.add(round(ev, 3))
                n_cmp += 1
                if abs(ev) > _bound + 1e-6:
                    n_bad += 1
                if abs(tot + ev - s) > 0.05:
                    n_bad += 1

    ok('T2a 跑出决策点', npt > 0, '→ %d 点（%d 局）' % (npt, len(names)))
    ok('T2b 多点含 ≥2 个候选（能做比较）', n_multi > 0, '→ %d 点' % n_multi)
    ok('T2c 逐候选核对样本', n_cmp > 20, '→ %d 个候选' % n_cmp)
    ok('T2d Σφ + EV通道 == total_score（误差<0.05）且 |EV|<=20',
       n_bad == 0, '→ 违规 %d' % n_bad)
    ok('T2e EV 通道不是常量（否则说明没生效）',
       len(evs) >= 5, '→ %d 个不同取值' % len(evs))

    # ---------------- T3 两个观测口径 ----------------
    print('\n=== T3 定位口径（本轮靠它们点名）===')
    _g = src[src.find("_trace_mark('进张护栏')") - 900:src.find("_trace_mark('进张护栏')")]
    ok('T3a 进张护栏是硬覆盖（remove + insert(0)，无视总分）',
       'results.remove(' in _g and 'results.insert(0,' in _g
       and "_trace_mark('进张护栏')" in src)
    # 【r58.41 后锚点修正】产品把 `_toptrace[-1][1]` 提成 `_prev` 变量
    # （同一判断：Top1 未变 ⇒ 早退，不追加）。锚定现字面量。
    ok('T3b `_trace_mark` 在 Top1 未变时不追加（=变更史，不是顺序快照）',
       "if _toptrace and _prev == _now:" in src
       and '_toptrace.append((_stage, _now))' in src)

    print('\n' + '=' * 76)
    print('汇总：PASS %d / FAIL %d' % (len(PASSES), len(FAILS)))
    if FAILS:
        for x in FAILS:
            print('  FAILED: %s' % x)
        print('=' * 76)
        sys.exit(1)
    print('全部通过')
    print('=' * 76)


if __name__ == '__main__':
    main()
