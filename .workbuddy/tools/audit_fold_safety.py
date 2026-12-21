# -*- coding: utf-8 -*-
"""audit_fold_safety.py —— 「弃后安全牌不安」专项诊断（r57.79）

背景（2026-10-30，audit_riichi_2shanten.py 的结论）
--------------------------------------------------
被立直 + 向听>=2 的 147 局：和了 0/147（结构性），放铳 14.3% 且
**21 次全部发生在全弃之后**。⇒ 改进点不是"放开对攻"，而是
"全弃之后打的'安全牌'不安全"。

本工具要回答的唯一问题
--------------------
这 21 次弃后放铳（以及同口径更多样本），引擎当时的判断是：
  A. **知道危险还打**（Top1 danger 高 / 有更安全的候选却没选）⇒ 排序权重问题
  B. **以为安全**（Top1 danger 低却放铳）⇒ 危险度公式盲区
修哪个取决于 A/B 的占比 —— 先诊断再改。

数据源与口径（与 audit_danger_calibration.py 完全一致）
----------------------------------------------------
  · `.workbuddy/tmp/ab_off.json`（444 局 offline probe，全候选 danger 落盘）
  · `logs/mjai/*.mjson`（立直时间线 + 放铳结局）
  · find_ron / riichi_timeline / build_trigger_index 同口径复制，别改。
  · 危险度 = my_terms[pai][TERM_KEYS.index('danger')]（0~10 整数档）
  · 放铳 = 我的 dahai 之后 3 事件内的 hora 且 target==我

守恒量闸门（铁律 6：重建型工具必须带）
  · 决策点手牌必须 14 张（tsumo 后）；解析数必须 == 声明数；
  · 向听计算异常必须计数，脏点剔除并报告占比。

用法
----
  python audit_fold_safety.py [ab_off.json] [--verbose]
"""
import glob
import importlib
import io
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

MJAI = os.path.join(ROOT, 'logs', 'mjai')
DEF_JSON = os.path.join(ROOT, '.workbuddy', 'tmp', 'ab_off.json')

verbose = '--verbose' in sys.argv

# ---------------------------------------------------------------- 引擎加载
probe = importlib.import_module('offline_discard_probe')
probe._init()                      # 注入 MahjongTile
TERM_KEYS = probe.TERM_KEYS
I_DANGER = TERM_KEYS.index('danger')

import bb_sim2                     # noqa: E402
_mod = bb_sim2.load_mod(None)
_app = bb_sim2.BlackBox(_mod, _mod.CompleteMahjongRecordEnhancedGUI).app
shanten_fn = _app._calculate_precise_shanten


def wilson(k, n, z=1.96):
    """返回 (点估计%, 上界%) —— 小样本必须给上界，不能只报点估计"""
    if n <= 0:
        return (0.0, 0.0)
    p = k / float(n)
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return (100 * p, 100 * min(1.0, (c + r) / d))


def riichi_timeline(events, seat):
    out = []
    cur = set()
    for e in events:
        out.append(frozenset(cur))
        if e.get('type') == 'reach' and e.get('actor') is not None:
            if e['actor'] != seat:
                cur = cur | {e['actor']}
    return out


def find_ron(events, dai_i, seat):
    """返回 (是否我被荣和, 荣和者座位或 None)。
    【v2】荣和者身份必须分出 —— 危险度是对"立直者"算的，
    被"未立直听牌者"荣和不能记在安全牌头上。"""
    for j in range(dai_i + 1, min(dai_i + 4, len(events))):
        e = events[j]
        t = e.get('type')
        if t == 'hora':
            if e.get('target') == seat:
                return True, e.get('actor')
            return False, e.get('actor')
        if t in ('tsumo', 'dahai', 'ryukyoku', 'end_kyoku',
                 'chi', 'pon', 'daiminkan', 'ankan', 'kakan'):
            return False, None
    return False, None


def danger_of(rec, pai):
    terms = (rec.get('my_terms') or {}).get(pai)
    if not terms or len(terms) <= I_DANGER or terms[I_DANGER] is None:
        return None
    return int(round(float(terms[I_DANGER])))


# ---------------------------------------------------------------- 主流程
def main():
    src = [a for a in sys.argv[1:] if not a.startswith('--')]
    data = json.load(io.open(src[0] if src else DEF_JSON, encoding='utf-8'))
    files = {os.path.basename(p)[:-6]: p
             for p in glob.glob(os.path.join(MJAI, '*.mjson'))}

    qc = Counter()
    # 【v2】分组锚定"实际打出的牌"：safe=danger<=3（以为安全）、risky=danger>=6
    grp = {
        'safe':   Counter(), 'safe_ron': Counter(),
        'risky_fold':   Counter(), 'risky_fold_ron': Counter(),
        'risky_attack': Counter(), 'risky_attack_ron': Counter(),
        'quiet':  Counter(), 'quiet_ron': Counter(),   # 无立直+远向听对照组
    }
    lowdanger_ron = []        # B 证据：被立直下打 danger<=3 却放铳
    sortfail = [0, 0]         # C 证据：存在 danger 更低的候选仍打这张
    no_safe_alt = [0, 0]
    dirty = 0

    for name, recs in data.items():
        if not recs or recs[0].get('_error'):
            continue
        path = files.get(name)
        if not path:
            continue
        try:
            events = []
            with io.open(path, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        events.append(json.loads(line))
            seat, _pts = probe.replay_game(path)
        except Exception:
            qc['load_fail'] += 1
            continue
        # 与 audit_danger_calibration 同口径的触发点索引
        trig = [e for e in events
                if e.get('actor') is not None and
                ((e['actor'] == seat and e['type'] == 'tsumo') or
                 (e['actor'] != seat and e['type'] in ('dahai', 'kakan')))]
        rstate = riichi_timeline(events, seat)
        ev_pos = {}
        for i, e in enumerate(events):
            ev_pos.setdefault(id(e), i)

        for r in recs:
            if r.get('empty'):
                continue
            if not r.get('actual') or not r.get('my_top1'):
                continue
            k = r.get('idx')
            if k is None or k >= len(trig):
                continue
            tsumo_ev = trig[k]
            if tsumo_ev.get('type') != 'tsumo':
                continue
            base = ev_pos.get(id(tsumo_ev))
            if base is None:
                continue
            dai_i = None
            for j in range(base + 1, min(base + 4, len(events))):
                if events[j].get('type') == 'dahai' and events[j].get('actor') == seat:
                    dai_i = j
                    break
            if dai_i is None:
                continue
            # ---- 守恒量闸门：决策点手牌 n%3==2（14/11/8/5/2，副露局合法）----
            # 【v2 教训】v1 用 len!=14 判脏 ⇒ 副露局（11/8/5/2 张）全被剔除，
            # 重蹈 audit_riichi_2shanten v1 覆辙。
            # hand 落盘是 ''.join(sorted(...))：数字牌 2 字符、字牌 1 字符
            toks = []
            s = r.get('hand') or ''
            i = 0
            while i < len(s):
                if s[i] in 'ESWN PFC'.replace(' ', '') and not s[i].isdigit():
                    toks.append(s[i]); i += 1
                else:
                    toks.append(s[i:i + 2]); i += 2
            qc['hands_seen'] += 1
            tiles = [probe.tok2tile(t) for t in toks]
            if any(t is None for t in tiles) or not (
                    len(tiles) % 3 == 2 and 2 <= len(tiles) <= 14):
                dirty += 1
                continue
            # ---- 向听：base = min over 打出一张后的 (n-1)%3==1 张态 ----
            try:
                uniq = set(toks)
                base_sh = min(shanten_fn([probe.tok2tile(t) for t in toks
                                          if t != tp])
                              for tp in uniq)
            except Exception:
                dirty += 1
                qc['shanten_fail'] += 1
                continue
            d_top = danger_of(r, r['my_top1'])
            d_act = danger_of(r, r['actual'])
            if d_top is None or d_act is None:
                qc['no_danger'] += 1
                continue
            ron, ron_actor = find_ron(events, dai_i, seat)
            opp_ri = bool(rstate[dai_i])
            ron_is_riichi = (ron_actor is not None
                             and ron_actor in rstate[dai_i])
            b = '0-3' if d_act <= 3 else ('4-5' if d_act <= 5 else
                                          ('6-7' if d_act <= 7 else '8-10'))
            alts = [danger_of(r, p) for p in (r.get('my_rank') or [])]
            alts = [a for a in alts if a is not None]
            min_alt = min(alts) if alts else None
            if opp_ri:
                # 【v2】主分组锚定"实际打出的牌"：base_shanten(min 口径)衡量
                # 手牌潜力而非实际交枪 —— v1 拿它分组 ⇒ 交枪点只剩 148 个、
                # 放铳 2 次，与工作日志口径(21 次)严重不符，已废。
                # 【v3】risky 组再按 base_shanten 分：>=2 ⇒「交枪不彻底」
                #（离听还远还打危险牌）；<=1 ⇒ 对攻（本就该承受放铳）。
                gk = ('safe' if d_act <= 3 else
                      ('risky_fold' if base_sh >= 2 else 'risky_attack'))
                grp[gk][b] += 1
                if ron:
                    grp[gk + '_ron'][b] += 1
                    qc['ron_vs_riichi' if ron_is_riichi else 'ron_vs_nonriichi'] += 1
                if d_act <= 3:
                    if ron:
                        lowdanger_ron.append({
                            'game': name, 'idx': r.get('idx'),
                            'junme': r.get('junme'),
                            'base_shanten': base_sh,
                            'actual': r['actual'], 'd_act': d_act,
                            'top1': r['my_top1'], 'd_top': d_top,
                            'min_alt': min_alt, 'n_cand': len(alts),
                            'ron_actor_riichi': ron_is_riichi,
                            'can_win': r.get('can_win'),
                        })
                else:
                    # C：打危险牌时，桌上有没有 danger 低 >=3 的候选没打
                    if min_alt is not None and min_alt <= d_act - 3:
                        sortfail[0] += 1
                        if ron:
                            sortfail[1] += 1
                    else:
                        no_safe_alt[0] += 1
                        if ron:
                            no_safe_alt[1] += 1
            elif base_sh >= 2:
                # 无立直 + 远向听：安全切下被默听者荣和的通道（meld_read 管
                # 副露者，无副露默听者防不住）—— 单独计数观察
                grp['quiet'][b] += 1
                if ron:
                    grp['quiet_ron'][b] += 1
                    qc['ron_vs_riichi' if ron_is_riichi else 'ron_vs_nonriichi'] += 1

    # ---------------------------------------------------------------- 输出
    print('=' * 78)
    print('QC：hands_seen=%d  dirty=%d  load_fail=%d  放铳分解：%s'
          % (qc['hands_seen'], dirty, qc['load_fail'],
             dict((k, v) for k, v in qc.items() if k.startswith('ron'))))
    print('（dirty 占比 >5%% 视为数据不可信，结论作废）')
    print('=' * 78)
    for g, label in (('safe', '★被立直 + 打 danger<=3 的牌（"以为安全"）★'),
                     ('risky_fold', '被立直 + base_shanten>=2 + 打 danger>=6（"交枪不彻底"）'),
                     ('risky_attack', '被立直 + base_shanten<=1 + 打 danger>=6（对攻）'),
                     ('quiet', '对照组：无立直 + base_shanten>=2 + danger<=3')):
        tot = sum(grp[g].values())
        ron = sum(grp[g + '_ron'].values())
        print('\n%s  点数=%d  放铳=%d (%.2f%%)' % (label, tot, ron,
                                                  100.0 * ron / tot if tot else 0))
        for b in ('0-3', '4-5', '6-7', '8-10'):
            n, kk = grp[g][b], grp[g + '_ron'][b]
            if n:
                pc, ub = wilson(kk, n)
                print('  danger %s：%5d 点 放铳 %2d  %5.2f%%  [上界 %.2f%%]'
                      % (b, n, kk, pc, ub))
    stot = sum(grp['safe'].values())
    sron = sum(grp['safe_ron'].values())
    print('\n' + '-' * 78)
    print('B 证据（公式低估·对立直者）：被立直下打 danger<=3 却被立直者荣和：')
    _b = [d for d in lowdanger_ron if d['ron_actor_riichi']]
    print('   %d / %d (%.2f%%)  ——荣和者=立直者的仅这几条：' % (
        len(_b), stot, 100.0 * len(_b) / stot if stot else 0))
    for d in _b:
        print('  %s#%s 巡%d base_sh=%d actual=%s(d=%d) top1=%s(d=%s) '
              'min_alt=%s can_win=%s'
              % (d['game'][-14:], d['idx'], d['junme'],
                 d['base_shanten'], d['actual'], d['d_act'],
                 d['top1'], d['d_top'], d['min_alt'], d['can_win']))
    _o = [d for d in lowdanger_ron if not d['ron_actor_riichi']]
    print('   荣和者=非立直者（防守对象单一盲区）：%d 条：' % len(_o))
    for d in _o:
        print('  %s#%s 巡%d base_sh=%d actual=%s(d=%d) min_alt=%s'
              % (d['game'][-14:], d['idx'], d['junme'],
                 d['base_shanten'], d['actual'], d['d_act'], d['min_alt']))
    print('C 证据（排序失败）：risky 切里存在 danger<=d_act-3 的候选仍打这张：'
          '%d 点，放铳 %d (%.2f%%)' % (sortfail[0], sortfail[1],
                                       100.0 * sortfail[1] / sortfail[0] if sortfail[0] else 0))
    print('   对照（无更低候选）：%d 点，放铳 %d (%.2f%%)'
          % (no_safe_alt[0], no_safe_alt[1],
             100.0 * no_safe_alt[1] / no_safe_alt[0] if no_safe_alt[0] else 0))
    print('=' * 78)


if __name__ == '__main__':
    main()
