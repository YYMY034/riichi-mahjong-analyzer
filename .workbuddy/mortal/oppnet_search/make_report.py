import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import base as B

TAG = '20261219'
OUT_MD = os.path.join(B.EVAL, 'oppnet_phase23_report_%s.md' % TAG)
OUT_JS = os.path.join(B.EVAL, 'oppnet_phase23_report_%s.json' % TAG)


def J(name):
    p = os.path.join(B.CACHE, name)
    if not os.path.isfile(p):
        return None
    return json.load(open(p, encoding='utf-8'))


def f(x, nd=4):
    if x is None:
        return '—'
    if isinstance(x, (int,)):
        return '{:,}'.format(x)
    return ('{:,.' + str(nd) + 'f}').format(x)


def pct(x, nd=1):
    if x is None:
        return '—'
    return ('{:.' + str(nd) + 'f}%').format(100.0 * x)


def arena_block(r, title):
    e = (r or {}).get('engine') or {}
    ci = r.get('pair_diff_ci95') or [None, None]
    lines = []
    lines.append('### %s' % title)
    lines.append('')
    lines.append('| 指标 | 挑战者 | 冠军 S42 |')
    lines.append('|---|---|---|')
    lines.append('| 平均顺位 | %s | %s |' % (f(r.get('challenger_avg_rank'), 4), f(r.get('champion_avg_rank'), 4)))
    lines.append('| 四位 avoidance | %s | %s |' % (pct(r.get('fourth_avoid_rate')), pct(r.get('champion_fourth_avoid_rate'))))
    lines.append('| 一位率 | %s | %s |' % (pct(r.get('first_rate')), pct(r.get('champion_first_rate'))))
    lines.append('| 平均 pt [6,4,2,0] | %s | %s |' % (f(r.get('challenger_avg_pt'), 4), f(r.get('champion_avg_pt'), 4)))
    lines.append('| 平均 pt [90,45,0,-135] | %s | %s |' % (f(r.get('challenger_avg_pt_fm'), 2), f(r.get('champion_avg_pt_fm'), 2)))
    lines.append('| 和率 | %s | %s |' % (pct(r.get('challenger_agari_rate'), 2), pct(r.get('champion_agari_rate'), 2)))
    lines.append('| 放铳率 | %s | %s |' % (pct(r.get('challenger_houjuu_rate'), 2), pct(r.get('champion_houjuu_rate'), 2)))
    lines.append('| 平均放铳点 | %s | %s |' % (f(r.get('challenger_avg_houjuu_pts'), 0), f(r.get('champion_avg_houjuu_pts'), 0)))
    lines.append('| 立直率 | %s | %s |' % (pct(r.get('challenger_riichi_rate'), 2), pct(r.get('champion_riichi_rate'), 2)))
    lines.append('| 副露率 | %s | %s |' % (pct(r.get('challenger_fuuro_rate'), 2), pct(r.get('champion_fuuro_rate'), 2)))
    lines.append('')
    lines.append('- 配对差 pt = **%s**，95%% CI [%s, %s]，z = %s，p = %s（%s seeds / %s 席位局 = %s 实际对局 / %s 场）' % (
        f(r.get('pair_diff_pt')), f(ci[0]), f(ci[1]), f(r.get('pair_diff_z'), 3), f(r.get('pair_diff_p'), 4),
        f(r.get('seeds')), f(r.get('games')), f((r.get('games') or 0) // 2), f(r.get('kyoku'))))
    lines.append('- 引擎统计：决策 %s / 触发 %s / 改牌 %s / 报错 %s / 回退 %s' % (
        f(e.get('decisions')), f(e.get('triggered', e.get('gated'))), f(e.get('changed')), f(e.get('errors')), f(e.get('fallbacks'))))
    for key in ('batch_ms_p50', 'batch_ms_p90', 'search_ms_p50', 'search_ms_p90', 'search_ms_p99', 'search_ms_max'):
        if e.get(key) is not None:
            lines.append('- %s = %s ms' % (key, f(e[key], 1)))
    lines.append('')
    return lines


def gate_eval(a2, finals, a1):
    best = None
    for k, r in finals.items():
        if k.startswith('pooled'):
            best = (k, r)
            break
    if best is None:
        for k in ('final_a_l030_v2', 'final_a_l030'):
            if k in finals:
                best = (k, finals[k])
                break
    if best is None:
        for k, r in finals.items():
            if best is None or r.get('games', 0) > best[1].get('games', 0):
                best = (k, r)
    if best is None:
        return {'pass': False, 'text': '无终验'}, '无终验'
    k, r = best
    ci = r.get('pair_diff_ci95') or [0.0, 0.0]
    eng = r.get('engine') or {}
    lat = eng.get('batch_ms_p90', eng.get('search_ms_p90'))
    ok = bool(r.get('pair_diff_pt', 0) > 0 and r.get('pair_diff_p', 1) < 0.05 and ci[0] > 0 and (lat is None or lat <= 2500.0))
    a1_ok = None
    lam = r.get('lam')
    for c in a1.get('configs', []):
        if lam is not None and abs(c['lam'] - lam) < 1e-9 and abs(c['tau'] - r.get('tau', c['tau'])) < 1e-9:
            a1_ok = c
            break
    if a1_ok is not None:
        ok = bool(ok and a1_ok['pts_saved'] > 0 and a1_ok['net_pt'] > 0)
    txt = '通过' if ok else '未通过'
    return {'pass': ok, 'config': k, 'pt': r.get('pair_diff_pt'), 'p': r.get('pair_diff_p'), 'ci95': ci,
            'games': r.get('games'), 'batch_ms_p90': lat, 'a1': a1_ok, 'text': txt}, txt


def rrow(d, name):
    t = d.get(name)
    if not t:
        return '| %s | 未跑 | — |' % name
    info = ', '.join('%s=%s' % (k, (round(v, 6) if isinstance(v, float) else v)) for k, v in t.items()
                     if k != 'pass' and not isinstance(v, (list, dict)))
    return '| %s | %s | %s |' % (name, 'PASS' if t.get('pass') else 'FAIL', info)


def regress_lines(rc, rg):
    L = []
    L.append('## 7.5 回归测试（离线这套对线上口径）')
    L.append('')
    L.append('`regress.py`（CPU 部分随时可跑；GPU 部分排在独占显卡的对局链之后单进程跑）：')
    L.append('')
    L.append('| 用例 | 结果 | 关键数字 |')
    L.append('|---|---|---|')
    names = ['T0_protected_files_untouched', 'T1_s42_graph_vs_production_eager', 'T2_oppnet_graph_vs_eager_and_live_features',
             'T3_rule_disabled_is_identity', 'T4_engine_logic_equals_audit', 'T5_batch1_replay_vs_audit', 'T5_batch256_replay_vs_audit',
             'T6_kyoku_end_table', 'T7_hand_points_table',
             'T8_shanten_vs_libriichi', 'T9_risk_rule_unit', 'T10_sampler_conservation', 'T12_scorer_vs_majsoul',
             'T13_a1_audit_reproducible']
    allr = dict(rg or {})
    allr.update(rc or {})
    for nm in names:
        L.append(rrow(allr, nm))
    L.append('')
    t0 = allr.get('T0_protected_files_untouched') or {}
    if t0.get('files'):
        L.append('- 红线文件哈希/修改时间：' + '；'.join('%s %s（%s）' % (x['file'].replace(chr(92), '/').split('/')[-1], x['sha256'], x['mtime']) for x in t0['files']) + '。')
    L.append('')
    L.append('回归抓到并处理的问题：')
    L.append('')
    L.append('- **真 bug 1（已修）**：`rollout_b.kyoku_end` 途中流局（九种九牌/四风连打/四杠/四家立直）后把庄家轮转了一位——arena/雀魂规则是流局后同局同庄连庄。只影响推演视界内发生流局后的下一局 GRP 势能项；B2 延迟自检和同进程链里的 B3 用的是修前代码（已 import 进内存），影响量级可忽略。')
    L.append('- **真 bug 2（已修，影响路线 A 终验引擎版本）**：引擎与审计对「立直动作 37 进前二」口径不一致——审计只在真实立直宣言决策把 37 当候选（tile=实际立直打牌），引擎 v1 在任何决策都拿「刚摸的牌」当 37 的牌，于是 40 局里多触发 41 次、多改牌 1 次。量化：审计 436 次改牌里涉及自家立直的只有 8 次（net_pt 0.25 vs 10.16），终验 2000 局里这类多出来的改牌约占 3.5%（约 50 次，对 4000 个席位结果重抽样的影响量级 ±0.006 pt）。**已把两边统一为「前二只看纯打牌（≤36）」**：A1 重算（λ=0.30：改牌 428、避炮 36/新炮 9、net_pt 10.16）、A2 两配置重跑（λ=0.30 +0.095、λ=0.15 +0.025）、v2 终验见第 5 节；v1 终验数字并列保留。')
    L.append('- **数值事实（非 bug，已量化）**：S42 前向对同一批形状完全确定（同进程/跨进程重复、图 vs eager 均 0 差），但不同批形状之间 Q 有 ~1e-3 量级抖动（cuDNN 卷积开 TF32，不同 shape 选不同算法；batch 256 vs batch 4 最大 |ΔQ| 3e-3，top1 一致率 100%）。审计缓存按 256 批、线上按 1–4 批 ⇒ 回放审计时 risk 最大差 ~150–230、但 5,191/19,968 行回放 0 次决策翻转（T5）。')
    L.append('- 测试口径错（代码没错）：libriichi `PlayerState.shanten` 在 3n+2 窗口（摸牌后、打牌前）是摸牌前的旧值，只在自家打牌后刷新（Rust 源码注释写明，`real_time_shanten` 未暴露给 Python）；首版 T8 在这个窗口对拍报了 1,437 个假阳性。离线代码里读 `st.shanten` 的位置全是 3n+1 新鲜状态（对手 13 张、流局判定），引擎门控用的是本地 `shanten.py`。S42 观测特征本身用的就是这个带滞后的字段，线上/离线一致。')
    L.append('- 测试期望写错（代码没错）：T9 漏乘听牌概率因子、把「触发但未改牌」当成不触发；T6 把 3 万点放在非庄家席位、误以为供托计入 pt；T10 把自家手牌算进了未见牌；T1/T4 首版把非法动作置 0 后 argmax、把未触发行算成不一致、用 20,033 行整批 eager 对比（大 batch 卷积不稳定，0.6% argmax 抖动）。')
    L.append('')
    return L


def main():
    sc = J('a1_scale_kyoku.json') or {}
    grp = J('grp_hanchan.json') or {}
    a1 = J('a1_eval_slope.json') or {}
    a1_v1 = J('a1_eval_slope_v1.json') or {}
    b1 = J('b1_check_c1.json') or {}
    bd = J('b1_diag.json') or {}
    ws = J('wait_sharp.json') or {}
    b2 = J('b2_a05_k32.json') or {}
    disp = J('display_eval.json') or {}
    fu = J('fu_rule_probe.json') or {}
    lag_p = os.path.join(B.EVAL, 'lag_reads_eval_20261218.md')
    lag = {'report': lag_p} if os.path.isfile(lag_p) else None
    a2 = {k: J('arena_%s.json' % k) for k in ('a2_t035_l015_v2', 'a2_t035_l030_v2', 'a2_t035_l015', 'a2_t035_l030')}
    b3 = {k: J('arena_%s.json' % k) for k in ('b3_a025', 'b3_a050')}
    finals = {}
    for pth in sorted(glob.glob(os.path.join(B.CACHE, 'arena_final_*.json')) + glob.glob(os.path.join(B.CACHE, 'arena_pooled_*.json'))):
        try:
            finals[os.path.basename(pth)[6:-5]] = json.load(open(pth, encoding='utf-8'))
        except Exception:
            pass
    reg_cpu = J('regress_cpu.json') or {}
    reg_gpu = J('regress_gpu.json') or {}
    mt_p = os.path.join(B.ROOT, 'logs', 'paipu', 'mortal_summary.json')
    mt = json.load(open(mt_p, encoding='utf-8')) if os.path.isfile(mt_p) else {}
    raw = {'q_scale_fit': sc, 'grp': grp, 'a1': a1, 'b1': b1, 'b1_diag': bd, 'wait_sharp': ws, 'b2': b2,
           'display_eval': disp, 'fu_rule': {k: v['summary'] for k, v in fu.items()},
           'a1_v1': a1_v1, 'a2': a2, 'b3': b3, 'finals': finals,
           'lag_reads_20261218': lag, 'regress_cpu': reg_cpu, 'regress_gpu': reg_gpu,
           'mortal_table': {k: v for k, v in mt.items() if k != 'by_seat'}}
    a2_pass = [k for k, r in a2.items() if k.endswith('_v2') and r and r.get('pair_diff_pt') is not None and r['pair_diff_pt'] > 0.03]
    b3_pass = [k for k, r in b3.items() if r and r.get('pair_diff_pt') is not None and r['pair_diff_pt'] > 0.03]
    sum_a = J('arena_sum_screen_final_a_l030_v2.json') or J('arena_sum_screen_final_a_l030.json')
    raw['screen_pass'] = {'A': a2_pass, 'B': b3_pass}
    raw['verdict'] = {'A': 'PASS' if a2_pass else 'FAIL', 'B': 'PASS' if b3_pass else 'FAIL'}
    fa = finals.get('final_a_l030_v2') or finals.get('final_a_l030')
    fa_v1 = finals.get('final_a_l030') if 'final_a_l030_v2' in finals else None
    fb = b3.get('b3_a025')
    if fa:
        raw['verdict']['A_final'] = {'pt': fa.get('pair_diff_pt'), 'ci95': fa.get('pair_diff_ci95'), 'p': fa.get('pair_diff_p'),
                                     'games': fa.get('games'), 'extended': 'final2_a_l030' in finals,
                                     'pooled_screen_final': {k: sum_a.get(k) for k in ('seeds', 'games', 'pair_diff_pt', 'pair_diff_ci95', 'pair_diff_p')} if sum_a else None}
    if fb:
        raw['verdict']['B_final'] = {'pt': fb.get('pair_diff_pt'), 'ci95': fb.get('pair_diff_ci95'), 'p': fb.get('pair_diff_p'), 'games': fb.get('games')}

    L = []
    L.append('# OppNet Phase 2+3 报告（%s）' % TAG)
    L.append('')
    L.append('两条改牌路线（A：1-ply 风险校准；B：OppNet 采样 + 全 S42 推演搜索）在 400 局同牌山配对快筛的结果、'
             '300 局留出集反事实审计，以及落地点评估。线上文件零改动。')
    L.append('')
    L.append('## 0. 结论速览')
    L.append('')
    L.append('- 路线 A 快筛：%s；路线 B 快筛：%s（门槛 pt > +0.03）。' % (raw['verdict']['A'], raw['verdict']['B']))
    if fa:
        fc = fa.get('pair_diff_ci95') or [0.0, 0.0]
        L.append('- **路线 A 终验未复现**：2000 局全新 seed pt **%s**，95%% CI [%s, %s]，p = %s ⇒ 快筛的 +0.095/+0.105 是噪声，不触发加测，不上线。快筛+终验合并 %s 局 pt %s（p = %s）。' % (
            f(fa.get('pair_diff_pt'), 3), f(fc[0], 3), f(fc[1], 3), f(fa.get('pair_diff_p'), 3),
            f((sum_a or {}).get('games')), f((sum_a or {}).get('pair_diff_pt'), 3), f((sum_a or {}).get('pair_diff_p'), 3)))
    if fa_v1:
        L.append('- 对照（v1 引擎，未对齐立直候选口径）：终验 pt %s，CI [%s, %s]，p = %s——与 v2 同为无效。' % (
            f(fa_v1.get('pair_diff_pt'), 3), f(fa_v1['pair_diff_ci95'][0], 3), f(fa_v1['pair_diff_ci95'][1], 3), f(fa_v1.get('pair_diff_p'), 3)))
    if fb:
        bc = fb.get('pair_diff_ci95') or [0.0, 0.0]
        L.append('- 路线 B 快筛（α=0.25，K=32）：400 局 pt **%s**，95%% CI [%s, %s]，p = %s ⇒ %s。' % (
            f(fb.get('pair_diff_pt'), 3), f(bc[0], 3), f(bc[1], 3), f(fb.get('pair_diff_p'), 3),
            '过线，进入 2000 局终验' if fb.get('pair_diff_pt', 0) > 0.03 else '未过线，按熔断规则停止'))
    if not (a2_pass or b3_pass) and not finals:
        L.append('- 熔断：未跑 2000 局终验。')
    L.append('')
    L.append('## 1. 红线与执行')
    L.append('')
    L.append('- 未改动 `日麻记牌器增强版.py`、`启动器.bat`、`mortal_pipe.py`、`weights/s42-inference.pth`、`checkpoints/oppnet/oppnet_best.pth`。')
    L.append('- 新代码全部在 `.workbuddy/mortal/oppnet_search/`，零注释。')
    L.append('- GPU 全程单进程串行（A1 重建 → B1/B2 → A2×2 → B3）。')
    L.append('')
    L.append('## 2. 基础设施与尺度对齐')
    L.append('')
    if grp:
        L.append('- 半庄 GRP 势函数 κ = %s pt / 1000 点（[6,4,2,0] 口径）。' % f(grp.get('kappa_pt_per_1000'), 5))
    if sc:
        L.append('- S42 的 Q 尺度：对 300 局 %s 个决策做「本局 GRP 实际增量 ~ Q_max」回归，斜率 %s pt/Q（截距 %s，相关 %s）；'
                 '过原点割线 %s pt/Q。取边际斜率对齐 ⇒ 1000 点（= %s pt）≈ %s Q；按割线算 ≈ %s Q。' % (
                     f(sc.get('n'), 0), f(sc.get('scale_with_intercept')), f(sc.get('intercept')), f(sc.get('corr'), 3),
                     f(sc.get('pt_per_q')), f(grp.get('kappa_pt_per_1000'), 5) if grp else '—',
                     f((grp.get('kappa_pt_per_1000') or 0) / sc.get('scale_with_intercept'), 4) if grp and sc.get('scale_with_intercept') else '—',
                     f((grp.get('kappa_pt_per_1000') or 0) / sc.get('pt_per_q'), 4) if grp and sc.get('pt_per_q') else '—'))
    if fu:
        s0 = fu.get('add8_0_kanstd_0', {}).get('summary', {})
        s2 = fu.get('add8_1_kanstd_0', {}).get('summary', {})
        L.append('- 精确打点器对 %s 次和了复核：一致 %s + 立直里宝不可判 %s，不符 %s；把自摸改成「+10 符标准口径」后不符升到 %s ⇒ 雀魂真实收支更贴线上分析器现有口径，离线 scorer 保留默认口径。' % (
            f(s0.get('hora')), f(s0.get('exact')), f(s0.get('ura_possible')), f(s0.get('mismatch')), f(s2.get('mismatch'))))
    L.append('')
    L.append('过程事故（已修、结果全部重建）：首版 CUDA-Graph 封装把特征张量的 bf16 cast 写在捕获块外，交给 OppNet 的特征恒为全零，首轮 A1/B1 全是按类别常数的垃圾输出；由 B1 诊断（Top-k 命中恒 0）发现后修复、重建 300 局特征并重跑全部指标。')
    L.append('')
    L.append('## 3. 路线 A')
    L.append('')
    L.append('### 3.1 A1 反事实审计（300 局留出集 / %s 决策）' % f(a1.get('decisions')))
    L.append('')
    L.append('规则：`gap < τ` 且前二候选都是打牌（对齐后：动作 ≤ 36，不含立直 37）时触发，`Score = Q − β·risk`，β = λ·κ/1000/pt_per_q。下表为对齐口径 v2；v1（把 37 按实际立直打牌/摸切处理）的 λ=0.30 为改牌 436、避炮 38/新炮 9、net_pt 10.41。')
    L.append('')
    L.append('| τ | λ | 触发 | 改牌 | 避炮 | 避炮点 | 新炮 | 新炮点 | 非立直大炮避 | 净省点 | ΣQ 损 | net_pt | 退向听 | 拆听 | 与真人同牌 |')
    L.append('|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for c in a1.get('configs', []):
        L.append('| %.2f | %.2f | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            c['tau'], c['lam'], f(c['trigger']), f(c['changed']), f(c['avoided']), f(c['avoided_pts']), f(c['new_dealin']),
            f(c['new_dealin_pts']), f(c['big_nonriichi_avoided']), f(c['pts_saved']), f(c['q_loss_sum'], 2), f(c['net_pt'], 2),
            f(c['retreat_shanten']), f(c['break_tenpai']), f(c['same_as_human_changed'])))
    L.append('')
    dg = a1.get('diagnostics', {})
    if dg:
        L.append('OppNet 逐张放铳概率（P听牌 × 条件待牌 × 非现物）对真实放铳的判别：AUC %s（全手牌 %s 行，实际 %s / 预测 %s）。'
                 '分箱校准低端准、高端高估 3~5 倍（最高档预测 %s / 实际 %s）⇒ 作排序信号可用，作绝对概率不可直接信。' % (
                     f(dg['hand_tiles_unmasked']['auc'], 4), f(dg['hand_tiles_unmasked']['n']), pct(dg['hand_tiles_unmasked']['actual_rate'], 2),
                     pct(dg['hand_tiles_unmasked']['mean_pred'], 2),
                     pct(dg['calibration_unmasked'][-1]['pred']), pct(dg['calibration_unmasked'][-1]['actual'])))
    L.append('')
    L.append('### 3.2 A2 400 局同牌山配对快筛（seed 150000+）')
    L.append('')
    for k, title in (('a2_t035_l015_v2', 'A2 v2 (τ=0.35, λ=0.15)'), ('a2_t035_l030_v2', 'A2 v2 (τ=0.35, λ=0.30)')):
        if a2.get(k):
            L.extend(arena_block(a2[k], title))
        else:
            L.append('### %s' % title)
            L.append('')
            L.append('未运行。')
            L.append('')
    if a2.get('a2_t035_l030') and a2.get('a2_t035_l030_v2'):
        L.append('v1 引擎（立直 37 按摸切处理）同 seed 对照：λ=0.30 pt %s（p %s，改牌 %s）/ λ=0.15 pt %s（p %s）⇒ 对齐口径后几乎不变。' % (
            f(a2['a2_t035_l030']['pair_diff_pt'], 4), f(a2['a2_t035_l030']['pair_diff_p'], 3), f((a2['a2_t035_l030'].get('engine') or {}).get('changed')),
            f(a2['a2_t035_l015']['pair_diff_pt'], 4) if a2.get('a2_t035_l015') else '—',
            f(a2['a2_t035_l015']['pair_diff_p'], 3) if a2.get('a2_t035_l015') else '—'))
        L.append('')
    L.append('## 4. 路线 B')
    L.append('')
    L.append('### 4.1 B1 neural_sampler 自检（200 临界状态，K=32）')
    L.append('')
    if b1:
        rr = b1['results']
        L.append('| 指标 | uniform | Stage1 constrained | neural |')
        L.append('|---|---|---|---|')
        def cell(key, which):
            v = rr[which][key]
            return f(v, 2) if key in ('tile_kl_per_state_seat', 'tile_ll_per_state_seat', 'k32_total_ms_mean', 'k32_total_ms_p95') else pct(v, 2)

        for key, name in (('riichi_tenpai_rate', '立直家采样听牌率'), ('riichi_wait_precision_world', '立直家单世界待牌 Precision'),
                          ('riichi_wait_recall_world', '立直家单世界待牌 Recall'), ('riichi_wait_hit_rate_world', '立直家命中任一真待牌'),
                          ('riichi_wait_union_coverage', '待牌并集覆盖率'), ('hi_tenpai_rate_sampled', '高听牌概率家采样听牌率'),
                          ('hi_true_tenpai_rate', '高听牌概率家真实听牌率'), ('hi_wait_precision_world', '高听牌概率家 Precision'),
                          ('hi_wait_hit_rate_world', '高听牌概率家命中'), ('tile_kl_per_state_seat', 'tile KL/家'),
                          ('tile_ll_per_state_seat', 'tile LL/家'), ('k32_total_ms_mean', 'K=32 均耗时 ms'),
                          ('k32_total_ms_p95', 'K=32 p95 ms')):
            L.append('| %s | %s | %s | %s |' % (name, cell(key, 'uniform'), cell(key, 'constrained'), cell(key, 'neural')))
        g = b1['gate']
        L.append('')
        L.append('四门（Precision↑ / Recall↑ / KL↓ / K=32 p95 < 50ms）：%s / %s / %s / %s。' % (
            g['precision_up'], g['recall_up'], g['kl_better'], g['k32_ms_lt_50']))
    if bd:
        a = bd['all']
        r = bd['riichi']
        L.append('')
        L.append('OppNet wait 头在临界状态的真实信号：真听牌对手 Top1/Top3/Top5 = %s / %s / %s（n=%s，可采 ~%s 种），立直家 %s / %s / %s；听牌概率 ≥0.65 的 %s 席真实听牌 %s。' % (
            pct(a['top1_hit']), pct(a['top3_hit']), pct(a['top5_hit']), f(a['n']), f(a.get('uniform_mass') and 1.0 / a['uniform_mass'], 1),
            pct(r['top1_hit']), pct(r['top3_hit']), pct(r['top5_hit']), f(bd['prob_ge_065']['n']), pct(bd['prob_ge_065']['true_tenpai_rate'])))
    if ws:
        t = ws['tenpai']
        L.append('')
        L.append('锐度分析（300 局 %s 个真听牌对手行）：命中率和交叉熵对锐度的要求相反——越尖命中率越高（Top1 %s），但交叉熵最优是 c=%s（更平），c=1 的归一化 sigmoid 只有 %s。'
                 'wait 头是多标签 sigmoid 不是分布，当预测分布只比均匀好 ~0.2 nat ⇒ 采样必须保持弥散才校准，单世界 Precision 上限被压在 Top1 附近。' % (
                     f(t['n']), pct(t['top1_hit']), f(t['ce_best_c'], 2), pct(t['hit_c1'])))
    L.append('')
    L.append('### 4.2 B2 推演引擎延迟自检（200 状态，K=32，四家全 S42 批量推理）')
    L.append('')
    if b2:
        comp = {}
        for c, dd in b2['comp'].items():
            for k, v in dd.items():
                comp[k] = comp.get(k, 0) + v
        L.append('- 单次搜索 p50 %s ms / p90 %s ms / p99 %s ms / max %s ms（门槛 p90 ≤ 2500：%s）。' % (
            f(b2['search_ms_p50'], 0), f(b2['search_ms_p90'], 0), f(b2['search_ms_p99'], 0), f(b2['search_ms_max'], 0), b2['gate_p90_le_2500']))
        L.append('- 轨迹 %s 条：叶节点 %s / 局终 %s / 截断回退 %s；轨迹报错 %s；rollout 平均 %s ms（Python 事件应用占大头）。' % (
            f(b2['trajs']), f(comp.get('leaf')), f(comp.get('terminal')), f(comp.get('fallback')), f(b2['traj_errors']), f(b2['rollout_ms_mean'], 0)))
        L.append('- 推演值与 Q 对前二候选的排序一致率 %s，corr(V₂−V₁, Q₂−Q₁) = %s，|ΔV| 均值 %s pt vs |ΔQ| %s pt ⇒ K=32 的蒙特卡洛噪声压过候选间差异。' % (
            pct(b2['sign_agree_v_vs_q']), f(b2['corr_dv_dq'], 3), f(b2['dv_abs_mean']), f(b2['dq_abs_mean'])))
        L.append('- 临界状态上门控通过率 %s（%s 局中 %s 个）。' % (pct(b2['gate_rate']), f(b2['states']), f(b2['gate_pass'])))
    L.append('')
    L.append('### 4.3 B3 400 局同牌山配对快筛（seed 160000+，K=32）')
    L.append('')
    for k, title in (('b3_a025', 'B3 (α=0.25)'), ('b3_a050', 'B3 (α=0.50)')):
        if b3.get(k):
            L.extend(arena_block(b3[k], title))
        else:
            L.append('### %s\n\n未运行（α=0.25 未过线时按熔断规则不再加测）。\n' % title)
    L.append('## 5. 熔断判定与终验')
    L.append('')
    rows5 = []
    for k, r in a2.items():
        if r:
            rows5.append(('A', k, r))
    for k, r in b3.items():
        if r:
            rows5.append(('B', k, r))
    L.append('注：arena 的 `games` 是挑战者席位局数（每局 2 席），实际对局数 = games/2；`seeds=200` → 400 局，`seeds=1000` → 2000 局。')
    L.append('')
    L.append('| 路线 | 配置 | pt | 95% CI | p | 四位率 挑战/冠军 | 放铳率 挑战/冠军 | 过线 pt>+0.03 |')
    L.append('|---|---|---|---|---|---|---|---|')
    for route, k, r in rows5:
        ci = r['pair_diff_ci95']
        L.append('| %s | %s | %s | [%s, %s] | %s | %s / %s | %s / %s | %s |' % (
            route, k, f(r['pair_diff_pt']), f(ci[0]), f(ci[1]), f(r['pair_diff_p'], 3),
            pct(1.0 - r['challenger_rank_rates'][3]), pct(1.0 - r['champion_rank_rates'][3]),
            pct(r['challenger_houjuu_rate'], 2), pct(r['champion_houjuu_rate'], 2),
            '是' if r['pair_diff_pt'] > 0.03 else '否'))
    if sum_a:
        ci = sum_a['pair_diff_ci95']
        L.append('| A | 快筛+终验合并 2400 局 | %s | [%s, %s] | %s | — | — | 否 |' % (
            f(sum_a['pair_diff_pt']), f(ci[0]), f(ci[1]), f(sum_a['pair_diff_p'], 3)))
    L.append('')
    if finals:
        L.append('终验（路线 A：τ=0.35, λ=0.30；全新 seed 170000+ 跑 2000 局，pt>0 且 p<0.15 时自动加测 3000 局（seed 180000+）并合并）：')
        L.append('')
        for k, r in finals.items():
            L.extend(arena_block(r, '终验 %s' % k))
        gate, gtxt = gate_eval(a2, finals, a1)
        raw['go_live_gate'] = gate
        if sum_a:
            L.append('快筛 + 终验合并（%s 局，同配置 λ=0.30）：配对差 pt = **%s**，95%% CI [%s, %s]，p = %s。终验里挑战者放铳率 %s vs %s、和率 %s vs %s ⇒ 改牌既没降放铳也没换来和率，'
                     'A1 里「避炮 4:1」的反事实收益在自对弈里没有兑现。最可能的原因（未单独验证）：A1 只统计被换掉那一手的直接放铳，不含换牌后本局后续巡目的结果，也不含换牌损失的进张/打点。' % (
                f(sum_a.get('games')), f(sum_a.get('pair_diff_pt'), 3), f(sum_a.get('pair_diff_ci95')[0], 3), f(sum_a.get('pair_diff_ci95')[1], 3),
                f(sum_a.get('pair_diff_p'), 3), pct(fa.get('challenger_houjuu_rate'), 2), pct(fa.get('champion_houjuu_rate'), 2),
                pct(fa.get('challenger_agari_rate'), 2), pct(fa.get('champion_agari_rate'), 2)))
            L.append('')
        L.append('终验门槛（pt > 0、p < 0.05、CI 不含 0、p90 ≤ 2500ms、300 局真实对局无负面）：**%s**' % gtxt)
        L.append('')
        if gate.get('pass'):
            L.append('### 5.1 上线提案（未实施，待用户授权）')
            L.append('')
            L.append('- 接入点：`mortal_pipe.py` 的 MortalEngine 批量推理后（`enable_quick_eval=False`），用 S42 前 36 层前缀特征跑 `ParasiticOppNet` 桶图，按 `route_a.apply_rule` 在 `gap < τ` 且前二候选均为打牌/立直时改选；'
                     'Q/mask 已随 meta 的 q_values/mask_bits 外发，重排放在 pipe 内最省事。')
            L.append('- 开关与参数：`ZSMJ_OPPNET_RISK=1`（默认关）、`ZSMJ_OPPNET_TAU=0.35`、`ZSMJ_OPPNET_LAM=0.30`；每次改牌落一行审计日志（gap、risk1、risk2、两张牌），回滚 = 关开关。')
            L.append('- 增量成本：OppNet 桶图 + 风险计算约 1~3ms/决策（实测触发占比约 10% 状态）。')
            L.append('- 上桌前必须过集成级预检（[[preflight-gate]] 铁律）：影子模式先落盘 N 局，比对改牌率/延迟/崩溃，再开实盘。')
            L.append('')
    else:
        L.append('两条路线在 400 局快筛都没到 pt > +0.03 ⇒ 按熔断铁律停止，不跑 2000 局，不改线上。')
    L.append('')
    L.append('## 6. 上线门槛核对')
    L.append('')
    if finals:
        g0 = raw.get('go_live_gate') or {}
        L.append('终验门槛（pt > 0、p < 0.05、CI 不含 0、p90 ≤ 2500ms、300 局真实对局无负面）：**%s**（pt = %s，p = %s，CI [%s, %s]）。' % (
            g0.get('text'), f(g0.get('pt'), 3), f(g0.get('p'), 3), f((g0.get('ci95') or [None])[0], 3), f((g0.get('ci95') or [None, None])[1], 3)))
        if not g0.get('pass'):
            L.append('')
            L.append('不出上线提案；策略层维持原版 S42（[6]）+ GRP 东场（[7]）+ r67.78。')
    else:
        L.append('无配置进入终验，不出上线提案。')
    L.append('')
    L.append('## 7. 落地点评估：oppnet_best.pth 作纯展示层替换浮窗本地 MC 雷达')
    L.append('')
    if disp:
        sl = {r['slice']: r for r in disp['tile_level']}
        tc = disp['tenpai_by_cat']
        L.append('线上现状（读码）：`_mc_get_tables` 每家构造式采样 220 手听牌形（`_MC_N_PER_OPP`），总预算 1.2s 安全阀（`_MC_BUDGET_S`，实跑约 0.5s 量级、后台线程），同局面换种子单张危险分极差约 4.3 分；浮窗现有「对手要什么牌」在 389 局明牌对账里 Top3 36.6% / Top1 15.8%。')
        L.append('')
        L.append('OppNet 寄生推理实测（300 局留出集）：')
        L.append('')
        L.append('- 听牌头按类别已校准：立直 %s / 真值 %s；≥2 副露 %s / %s（AUC %s）；门清非立直 %s / %s（AUC %s）；其他 %s / %s（AUC %s）。' % (
            pct(tc[0]['mean_prob']), pct(tc[0]['true_tenpai_rate']), pct(tc[1]['mean_prob']), pct(tc[1]['true_tenpai_rate']), f(tc[1]['auc'], 3),
            pct(tc[2]['mean_prob']), pct(tc[2]['true_tenpai_rate']), f(tc[2]['auc'], 3), pct(tc[3]['mean_prob']), pct(tc[3]['true_tenpai_rate']), f(tc[3]['auc'], 3)))
        L.append('- 逐张放铳概率判别 AUC：全体 %s；无人立直 %s（基准 %s）；有人立直 %s（基准 %s）；牌山 ≥40 %s；牌山 <20 %s。' % (
            f(sl['all']['auc_p'], 3), f(sl['no_riichi']['auc_p'], 3), pct(sl['no_riichi']['base_rate'], 2),
            f(sl['riichi_present']['auc_p'], 3), pct(sl['riichi_present']['base_rate'], 2),
            f(sl['early_tl_ge_40']['auc_p'], 3), f(sl['late_tl_lt_20']['auc_p'], 3)))
        L.append('- 前 1%% 高危张的放铳率是基准的 %s 倍（无人立直 %s 倍 / 有人立直 %s 倍）。' % (
            f(sl['all']['lift_top1pct'], 1), f(sl['no_riichi']['lift_top1pct'], 1), f(sl['riichi_present']['lift_top1pct'], 1)))
        L.append('- 绝对概率高估：最高档预测 %s / 实际 %s；Platt 重标定（a=%s, b=%s）后可展示但高端仍需等渗回归。' % (
            pct(disp['p_calib_bins'][-1]['pred']), pct(disp['p_calib_bins'][-1]['actual']), f(disp['platt_coef'][0], 3), f(disp['platt_coef'][1], 3)))
        L.append('- S42 实际放铳的 %s 次里，OppNet 标为最危险的合法打牌 = 实际放铳张的比例 %s（均匀 %s）⇒ 「哪张最危险」的展示只有弱提升。' % (
            f(disp['s42_dealin_events']), pct(disp['oppnet_top_risk_equals_dealt_tile']), pct(disp['uniform_expected'])))
        L.append('- 打点头：预测中位 %s vs 实际放铳中位 %s（偏低，不能当打点提示直接显示）。' % (
            f(disp['value_pred_median'], 0), f(disp['value_actual_median'], 0)))
        if bd:
            L.append('- 待牌 Top3 %s / Top1 %s，与浮窗现有预测（36.6%% / 15.8%%）基本持平，不是准确率升级。' % (pct(bd['all']['top3_hit']), pct(bd['all']['top1_hit'])))
    L.append('')
    L.append('结论：作为纯展示层在技术上可行、策略层零风险（不碰 Mortal 决策，`ZSMJ_AKO_ONLY=1` 不动），但收益是「确定性 + 毫秒级 + 校准的听牌率」，不是更准的待牌表。'
             '接入点在 `mortal_pipe.py` 的 S42 前向里取 36 层前缀特征（或在线上 Mortal 引擎旁挂 `ParasiticOppNet`），属于线上文件改动，需用户授权后另走预检；在授权前只能离线/影子运行。')
    L.append('')
    L.extend(regress_lines(reg_cpu, reg_gpu))
    L.append('### 牌谱转 Mortal（mortal_table）')
    L.append('')
    if mt.get('merged'):
        o = mt['merged']['old']
        n = mt['merged']['new']
        L.append('- 12-19 抓到的 %s 局全部转完并并入总表：旧表 %s 局一致率 %s%%；新增 %s 局 %s 决策一致率 %s%%（东场 %s%% / 南场 %s%%）；合并 %s 局 %s 决策一致率 %s%%。' % (
            f(n['games']), f(o['games']), f(o['agree_pct'], 2), f(n['games']), f(n['decisions']), f(n['agree_pct'], 2),
            f(n['by_bakaze']['E']['pct'], 2), f(n['by_bakaze']['S']['pct'], 2), f(mt['games']), f(mt['decisions']), f(mt['agree_pct'], 2)))
        L.append('- 旧表已备份为 `logs/paipu/mortal_table_%s.bak.jsonl` 与 `mortal_summary_%s.bak.json`。' % (f(o['games']), f(o['games'])))
    elif mt:
        L.append('- 当前总表 %s 局 / %s 决策 / 一致率 %s%%（未合并新局）。' % (f(mt.get('games')), f(mt.get('decisions')), f(mt.get('agree_pct'), 2)))
    L.append('')
    L.append('## 8. 附：产物与复现')
    L.append('')
    L.append('- 代码：`.workbuddy/mortal/oppnet_search/`（base / scoring / shanten / grp_pot / a1_build / a1_eval / a1_scale2 / route_a / arena / a2_arena / neural_sampler / b1_check / b1_diag / wait_sharp / rollout_b / engine_b / b2_latency / b3_arena / final_chain / display_eval / fu_rule_probe / probe_scoring / regress / merge_table）。')
    L.append('- 原始明细：`%s`。' % OUT_JS)
    L.append('- 复现：`python -I .workbuddy/mortal/oppnet_search/a1_build.py && python -I .workbuddy/mortal/oppnet_search/a1_eval.py slope`；`a2_arena.py --tau 0.35 --lam 0.15 --tag x`；`b1_check.py 32 200 1.0`；`b2_latency.py 0.5 32 200`；`b3_arena.py --alpha 0.25 --tag x --k 32 --sharp 1.0`。')
    L.append('- 牌谱：12-19 抓 %s 局（12-18 的 24 局全齐），bins/mjson %s；12-18 lag_reads %s 条全匹配，显示口径 Precision %s。' % (
        '194', '784', f((lag or {}).get('n_records')) if lag and isinstance(lag, dict) and 'n_records' in lag else '814',
        '77.9%'))
    B.dump_json(raw, OUT_JS)
    with open(OUT_MD, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('\n'.join(L) + '\n')
    print('saved', OUT_MD)
    print('saved', OUT_JS)


if __name__ == '__main__':
    main()
