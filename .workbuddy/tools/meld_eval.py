# -*- coding: utf-8 -*-
"""鸣牌评测 ②：我方鸣牌建议 × akochan 裁决（口径 b）

数据流：
    meld_probe.py            → ../tmp/meld_points.json（可鸣点 + 完整状态快照）
    logs/engine_review_best.json → akochan 在每个 trigger 上的候选 q（含 pon/chi/daiminkan）
    本脚本 → 在快照上**离线调用** `_analyze_meld_opportunities()` 拿我方建议

为什么用离线调用而不是读日志：
    日志里的 `🔔 碰杠吃机会[✅推荐]` 只有 4954 行且与 mjson 决策点无法可靠
    对齐（一个会话里 4~57 局，日志没有稳定的局边界标记）。离线调用是
    口径 (b)：同状态、同代码、逐点可复现。

判据（akochan 侧）：
    q 是"期望打点"，**越大越好**。
    q_pass = candidates 里 type=='none' 的 q
    q_meld = 各鸣牌候选（pon/chi/daiminkan）里的**最大** q
    akochan 认为"该鸣" ⇔ q_meld > q_pass
    漏鸣损失 = q_meld − q_pass（>0）
    误鸣损失 = q_pass − q_meld（>0）

用法：
    python meld_eval.py --limit 200          # 先小样本体检
    python meld_eval.py --out ../tmp/meld_eval.json
"""
import argparse
import collections
import io
import json
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import offline_discard_probe as DP  # noqa: E402

ROOT = DP.ROOT
AKO = os.path.join(ROOT, 'logs', 'engine_review_best.json')
PTS = os.path.join(ROOT, '.workbuddy', 'tmp', 'meld_points.json')

VERDICTS = ('✅推荐', '⚠️谨慎', '❌不推荐')


def to_state(st):
    """token 快照 -> set_state 需要的 MahjongTile 形式"""
    T = DP.tok2tile
    return {
        'hand': [T(x) for x in st['hand']],
        'melds': [dict(tiles=[T(x) for x in m['tiles']], type=m['type'],
                       is_ankan=m['is_ankan']) for m in st['melds']],
        'melds_by_pos': {p: [dict(tiles=[T(x) for x in m['tiles']],
                                 type=m['type'], is_ankan=m['is_ankan'])
                             for m in v]
                         for p, v in st['melds_by_pos'].items()},
        'discards': {p: [T(x) for x in v] for p, v in st['discards'].items()},
        'dora': [T(x) for x in st['dora']],
        'riichi': set(st['riichi']),
        'my_pos': st['my_pos'],
        'round_wind': st['round_wind'],
        'is_dealer': st['is_dealer'],
        'tiles_left': st['tiles_left'],
        'scores': st.get('scores') or {},
    }


def parse_verdict(advice):
    """从建议文本里抽 (kind, verdict)；一条机会一行"""
    out = {}
    for a in advice or []:
        if not a.startswith('🔔'):
            continue
        v = ''
        for cand in VERDICTS:
            if cand in a:
                v = cand
                break
        if '可碰' in a:
            out['pon'] = v
        elif '可吃' in a:
            out['chi'] = v
        elif '可明杠' in a or '大明杠' in a:
            out['daiminkan'] = v
        elif '可加杠' in a:
            out['kakan'] = v
        elif '可暗杠' in a:
            out['ankan'] = v
    return out


def ako_q(rec):
    """-> (q_pass, {type: best_q})"""
    q_pass = None
    best = {}
    for c in (rec.get('candidates') or []):
        t = c.get('type')
        q = c.get('q')
        if q is None:
            continue
        if t == 'none':
            q_pass = q if q_pass is None else max(q_pass, q)
        elif t in ('pon', 'chi', 'daiminkan', 'ankan', 'kakan'):
            if t not in best or q > best[t]:
                best[t] = q
    return q_pass, best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--out', default=os.path.join(ROOT, '.workbuddy', 'tmp',
                                                 'meld_eval.json'))
    args = ap.parse_args()

    pts = json.load(io.open(PTS, encoding='utf-8'))
    ako = json.load(io.open(AKO, encoding='utf-8'))
    aidx = {}
    for g, recs in ako.items():
        for r in recs:
            if isinstance(r, dict) and r.get('idx') is not None:
                aidx[(g, r['idx'])] = r

    DP._init()
    pr = DP._PROBE
    G = pr.G

    rows = []
    stat = collections.Counter()
    todo = [p for p, _ in pts if p['src'] == 'dahai']
    if args.limit:
        todo = todo[:args.limit]

    for n, st in enumerate(todo):
        rec = aidx.get((st['game'], st['idx']))
        if rec is None:
            stat['no_ako'] += 1
            continue
        if rec.get('trigger_pai') != st['trigger_pai']:
            stat['pai_mismatch'] += 1
            continue
        q_pass, q_meld = ako_q(rec)
        if q_pass is None or not q_meld:
            stat['no_q'] += 1
            continue
        best_t = max(q_meld, key=lambda k: q_meld[k])
        q_best = q_meld[best_t]

        # ---- 离线调用我方鸣牌评估 ----
        try:
            pr.new_kyoku() if n == 0 else None
            pr.set_state(to_state(st))
            pr.g.majsoul_game_state = SimpleNamespace(my_seat=st['my_seat_abs'])
            pr.g.riichi_players = set(st.get('riichi_abs') or [])
            pr.g.player_count = 4
            pr.g.is_sanma = False
            tile = DP.tok2tile(st['trigger_pai'])
            advice = pr.g._analyze_meld_opportunities(tile, st['source_seat'])
            verdicts = parse_verdict(advice)
        except Exception as ex:
            stat['algo_err:%s' % type(ex).__name__] += 1
            continue

        # 我方对该牌的最佳裁决（能鸣的类型里取最强）
        avail = [verdicts[k] for k in st['kinds'] if k in verdicts]
        if '✅推荐' in avail:
            my_verdict = '✅推荐'
        elif '⚠️谨慎' in avail:
            my_verdict = '⚠️谨慎'
        elif '❌不推荐' in avail:
            my_verdict = '❌不推荐'
        else:
            my_verdict = '无建议'

        ako_says = '该鸣' if q_best > q_pass else '该过'
        rows.append({
            'game': st['game'], 'kyoku': st['kyoku'], 'junme': st['junme'],
            'idx': st['idx'], 'pai': st['trigger_pai'],
            'kinds': st['kinds'], 'actual': st['actual'],
            'taken': st['taken_by_other'],
            'q_pass': q_pass, 'q_best': q_best, 'best_type': best_t,
            'ako': ako_says, 'mine': my_verdict,
            'verdicts': verdicts,
        })
        if (n + 1) % 100 == 0:
            print('  %d/%d' % (n + 1, len(todo)), flush=True)

    print()
    print('=' * 74)
    print('鸣牌评测（口径 b）· 可鸣点 × akochan 裁决')
    print('=' * 74)
    print('可鸣点 %d，可用 %d，跳过 %s' % (len(todo), len(rows), dict(stat)))
    if not rows:
        return

    # ---- 1. akochan 认为该鸣的比例 ----
    c = collections.Counter(r['ako'] for r in rows)
    print()
    print('【一】akochan 眼里"该鸣 / 该过"')
    for k, v in c.most_common():
        print('   %-4s %5d  (%.1f%%)' % (k, v, v / len(rows) * 100))

    # ---- 2. 混淆矩阵 ----
    print()
    print('【二】我方建议 × akochan 裁决（行=我方，列=akochan）')
    order = ['✅推荐', '⚠️谨慎', '❌不推荐', '无建议']
    print('   %-10s %8s %8s' % ('我方\\ako', '该鸣', '该过'))
    for m in order:
        sub = [r for r in rows if r['mine'] == m]
        if not sub:
            continue
        a = sum(1 for r in sub if r['ako'] == '该鸣')
        b = len(sub) - a
        print('   %-10s %8d %8d   (n=%d)' % (m, a, b, len(sub)))

    # ---- 3. 一致性 ----
    def agree(r):
        return ((r['mine'] == '✅推荐') and r['ako'] == '该鸣') or \
               ((r['mine'] != '✅推荐') and r['ako'] == '该过')

    n_ag = sum(1 for r in rows if agree(r))
    print()
    print('【三】一致性（我方"✅推荐" ⇔ akochan"该鸣"）')
    print('   一致 %d/%d = %.1f%%' % (n_ag, len(rows), n_ag / len(rows) * 100))

    # ---- 4. 损失 ----
    miss = [r['q_best'] - r['q_pass'] for r in rows
            if r['mine'] != '✅推荐' and r['ako'] == '该鸣']
    false_p = [r['q_pass'] - r['q_best'] for r in rows
               if r['mine'] == '✅推荐' and r['ako'] == '该过']
    print()
    print('【四】失分（akochan q 差，越大越糟）')
    for label, xs in (('漏鸣（我方没推、akochan 该鸣）', miss),
                      ('误鸣（我方推荐、akochan 该过）', false_p)):
        if not xs:
            print('   %-28s n=0' % label)
            continue
        xs2 = sorted(xs)
        print('   %-28s n=%4d  均值 %6.3f  中位 %6.3f  p90 %6.3f'
              % (label, len(xs), sum(xs) / len(xs), xs2[len(xs2) // 2],
                 xs2[int(len(xs2) * 0.9)]))
    net = (sum(miss) - sum(false_p)) / len(rows)
    print('   净损失/点 = %+.4f' % net)

    # ---- 5. 人类实际动作对照 ----
    print()
    print('【五】人类实际动作 × akochan 裁决')
    for a in ('pass', 'pon', 'chi', 'daiminkan'):
        sub = [r for r in rows if r['actual'] == a]
        if not sub:
            continue
        w = sum(1 for r in sub if r['ako'] == '该鸣')
        print('   实际 %-11s n=%4d  akochan 该鸣 %5.1f%%'
              % (a, len(sub), w / len(sub) * 100))

    json.dump(rows, io.open(args.out, 'w', encoding='utf-8'), ensure_ascii=False)
    print('\n-> %s' % args.out)


if __name__ == '__main__':
    main()
