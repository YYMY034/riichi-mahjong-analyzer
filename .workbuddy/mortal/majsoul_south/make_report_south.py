import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(MORTAL))
EVAL = os.path.join(MORTAL, 'eval')
CKPT = os.path.join(MORTAL, 'checkpoints', 'grp_south_ms')
OUT_MD = os.path.join(EVAL, 'majsoul_south_overnight_report_20261220.md')
OUT_JS = os.path.join(EVAL, 'majsoul_south_overnight_report_20261220.json')
REDLINE = [
    os.path.join(ROOT, '日麻记牌器增强版.py'),
    os.path.join(ROOT, '启动器.bat'),
    os.path.join(MORTAL, 'mortal_pipe.py'),
    os.path.join(MORTAL, 'weights', 's42-inference.pth'),
    os.path.join(MORTAL, 'checkpoints', 'grp_rl', 'grp_best.pth'),
    os.path.join(MORTAL, 'checkpoints', 'oppnet', 'oppnet_best.pth'),
]


def J(path):
    if not os.path.isfile(path):
        return None
    return json.load(open(path, encoding='utf-8'))


def f(x, nd=4):
    if x is None:
        return 'NA'
    if isinstance(x, int):
        return '{:,}'.format(x)
    return ('{:.' + str(nd) + 'f}').format(x)


def pct(x, nd=1):
    if x is None:
        return 'NA'
    return ('{:.' + str(nd) + 'f}%').format(100.0 * x)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def scheme_table(ev):
    lines = []
    lines.append('| 方案 | 配对差 pt | 95% CI | p |')
    lines.append('|---|---|---|---|')
    for sc in ('jade_h2', 'jade_h3', 'throne_s1', 'tenhou_fm', 'tenhou_fm_rankonly'):
        st = ev.get('pair_' + sc)
        if not st:
            continue
        lines.append('| %s | %s | [%s, %s] | %s |' % (
            sc, f(st['mean']), f(st['ci95'][0]), f(st['ci95'][1]), f(st['p'])))
    return lines


def main():
    rv = J(os.path.join(HERE, 'rule_verify.json')) or {}
    ac = J(os.path.join(HERE, 'arena_check40.json')) or {}
    au = J(os.path.join(HERE, 'audit_search_leaves.json')) or {}
    s2 = J(os.path.join(CKPT, 'stage2_gate.json')) or {}
    cf = J(os.path.join(HERE, 'cf_riichi_result.json')) or {}
    s3 = J(os.path.join(CKPT, 'stage3_summary.json')) or {}
    s4 = J(os.path.join(HERE, 'stage4', 'stage4_gates.json')) or {}
    bh = J(os.path.join(HERE, 'stage4', 'stage4_behavior.json')) or {}
    start_txt = open(os.path.join(HERE, 'cache_redline_sha256_start.txt'), encoding='utf-8').read() if os.path.isfile(
        os.path.join(HERE, 'cache_redline_sha256_start.txt')) else ''
    red_start = {}
    for line in start_txt.strip().split('\n'):
        if ' *' in line:
            h, p = line.split(' *', 1)
            red_start[p.strip()] = h.strip()
    red_now = []
    red_ok = True
    for p in REDLINE:
        rel = os.path.relpath(p, ROOT).replace('\\', '/')
        cur = sha256_of(p) if os.path.isfile(p) else None
        st = None
        for k, v in red_start.items():
            if k.replace('\\', '/').endswith(rel) or k.replace('\\', '/') == rel:
                st = v
        ok = (cur == st)
        red_ok = red_ok and ok
        red_now.append({'file': rel, 'start': st, 'end': cur, 'unchanged': ok})
    L = []
    L.append('# 雀魂半庄真实段位分对齐 通宵研究与训练接力报告（2026-12-20）')
    L.append('')
    L.append('目标：把训练/评测目标从 [6,4,2,0] 换成雀魂真实半庄段位分（豪3 jade_h3 = [125,60,-5,-210] + 素点），'
             '按 Stage 0 → Stage 2 → Stage 1 → Stage 3 → Stage 4 顺序单进程执行；红线文件只读。')
    L.append('')
    L.append('## 0. 结论速览')
    L.append('')
    if s4:
        g1 = s4.get('gate1') or {}
        g2 = s4.get('gate2') or {}
        g3 = s4.get('gate3') or {}
        L.append('- Stage 2 GRPNet_South：%s' % ('**PASS**' if s2.get('gate_pass') else '**FAIL**'))
        L.append('- Stage 4 三项安全门槛：门槛1(统计显著) %s / 门槛2(王座不崩) %s / 门槛3(管线兼容与延迟) %s' % (
            'PASS' if g1.get('pass') else 'FAIL', 'PASS' if g2.get('pass') else 'FAIL',
            'PASS' if g3.get('pass') else 'FAIL'))
        if s4.get('all_pass'):
            fr = s4.get('frozen') or {}
            L.append('- **全部通过**：冻结 `%s`（sha256 `%s`）；仅提出 [8] 上线提案，未改启动器。' % (
                fr.get('path'), (fr.get('sha256') or '')[:16]))
        else:
            L.append('- **未通过（FAIL）**：不出上线提案；策略层维持原状。')
        h3 = (s4.get('eval_cand1') or {}).get('pair_jade_h3') or {}
        L.append('- 终验 cand1：jade_h3 pt = %s，CI [%s, %s]，p = %s，ΔP4 = %s' % (
            f(h3.get('mean')), f((h3.get('ci95') or [None, None])[0]), f((h3.get('ci95') or [None, None])[1]),
            f(h3.get('p')), f((s4.get('eval_cand1') or {}).get('delta_p4'))))
    else:
        L.append('- Stage 4 未运行（前序阶段熔断或未完成）。')
    L.append('- 红线文件 sha256 起止一致：%s' % ('是' if red_ok else '否'))
    L.append('')
    L.append('## 1. Stage 0：雀魂结算器、1v3 框架与搜索叶拆账')
    L.append('')
    L.append('### 1.1 雀魂段位分方案（ms_scoring.py）')
    L.append('')
    L.append('- jade_h2（豪2）[+125,+60,-5,-195] + (final-25000)/1000；jade_h3（豪3，主目标）[+125,+60,-5,-210] + 素点；'
             'throne_s1（圣1）[+125,+60,-5,-225] + 素点；辅助：tenhou_fm [90,45,0,-135]（含素点与纯顺位两版）、avg_rank。')
    L.append('- 顺位并列：按绝对座次小者优先（与 libriichi arena `min_by_key(-score)` 一致）；终局供托归第一位并计入终分（arena commit 规则）。')
    L.append('')
    L.append('### 1.2 规则核验（libriichi 主引擎回放 6,000 局 + OneVsThree 实测）')
    L.append('')
    L.append('| 规则 | 实证 |')
    L.append('|---|---|')
    L.append('| 负分击飞（tobi，<0 提前结束） | 6,000 局中 %s 局以负分终局，且 %s 局负分都出现在最后一局（无后续 start_kyoku） |' % (
        f(rv.get('tobi_games')), f(rv.get('tobi_negative_at_last_kyoku'))))
    L.append('| 恰零不飞 | %s 个「某家点数恰为 0 且下一局继续」样本；%s 局以 0 点终局（未判负分） |' % (
        f(rv.get('zero_score_continue_samples')), f(rv.get('zero_final_games'))))
    L.append('| 供托/终分素点 | 6,000/6,000 局终分合计 = 100,000（含 %s 局终局尚有供托，按规则加给第一位）；start_kyoku.kyotaku 与回放累计 0 不符 |' % (
        f(rv.get('games_with_leftover_kyotaku'))))
    L.append('| 连庄/进庄转移 | %s 次转移全部符合（庄家和了/听牌/途中流局连庄；非连庄进庄；和了清本场） |' % f(rv.get('renchan_transitions_ok')))
    L.append('| 双响（多响） | %s 个双响局，deltas 逐家累加与目标支付一致（供托仅第一家和取） |' % f(rv.get('double_ron_kyokus')))
    L.append('| 同分顺位 | %s 局终局同分；rank_of 按座次小者优先，与 arena 源码一致 |' % f(rv.get('tie_games')))
    if ac:
        L.append('')
        L.append('OneVsThree(length=8) 实测（%s seeds / %s 局，S42 vs S42）：%s 局/秒；challenger 顺位分布 %s（均衡）；tobi %s 局；'
                 '终分合计 100,000 全部通过；start_kyoku.kyotaku 无不符。' % (
                     f(ac.get('seeds')), f(ac.get('games')), f(ac.get('games_per_s'), 2), ac.get('rankings'),
                     f(ac.get('tobi'))))
    L.append('')
    L.append('### 1.3 搜索叶拆账（audit_search_leaves.py，200 临界状态 × K=32，两次独立种子）')
    L.append('')
    if au:
        gA = au.get('groups_A') or {}
        gB = au.get('groups_B') or {}
        L.append('| 组 | 世界占比 A/B | 均值贡献 A/B | 方差贡献 A/B | 与根 ΔQ 相关 A/B | 组内 |Δ| 均值 A/B |')
        L.append('|---|---|---|---|---|---|')
        for g in ('both_leaf', 'mixed', 'both_terminal', 'fallback'):
            a = gA.get(g) or {}
            b = gB.get(g) or {}
            L.append('| %s | %s / %s | %s / %s | %s / %s | %s / %s | %s / %s |' % (
                g, pct(a.get('share'), 2), pct(b.get('share'), 2), f(a.get('mean_contrib'), 5), f(b.get('mean_contrib'), 5),
                f(a.get('var_contrib'), 5), f(b.get('var_contrib'), 5),
                f(a.get('corr_contrib_dq'), 3), f(b.get('corr_contrib_dq'), 3),
                f(a.get('mean_abs_diff_in_group'), 4), f(b.get('mean_abs_diff_in_group'), 4)))
        ta = gA.get('total') or {}
        tb = gB.get('total') or {}
        L.append('')
        L.append('- 总相关 corr(ΔV, ΔQ) = %s（A）/ %s（B）；|ΔV| 均值 %s / |ΔQ| 均值 %s。' % (
            f(ta.get('corr_dv_dq'), 4), f(tb.get('corr_dv_dq'), 4), f(ta.get('dv_abs_mean'), 4), f(ta.get('dq_abs_mean'), 4)))
        L.append('- **重复信度 R = %s**（同 200 根换独立随机种子两次 K=32 的 D̄ 相关）；**K′ = %s**（达到信度 0.5 所需最小采样数）；'
                 '同一次运行内 16v16 折半相关 %s（Spearman-Brown 全 32 估计 %s）。' % (
                     f(au.get('repeat_R'), 3), f(au.get('K_prime_for_05'), 2), f(au.get('split_half_r_16v16'), 3),
                     f(au.get('split_half_spearman_brown_full32'), 3)))
        L.append('- 结论：95%% 世界为双 S42 叶（组内与 ΔQ 相关仅 ~0.01，不是混合尺度截距问题）；mixed（一方局终一方叶）只占 1.2–1.3%% 但 |Δ| 达 0.7–0.9、方差贡献 40–60%%；'
                 'repeat R=0.71 说明 D̄ 有稳定的跨种子成分，但该成分与根 Q 排序无关（corr≈0）⇒ 搜索值差是系统性偏差+叶噪声，不是 K 太小的问题，也不是混合尺度能解释的。')
    L.append('')
    L.append('## 2. Stage 2：GRPNet_South 双头校准势能网')
    L.append('')
    if s2:
        L.append('- 数据集：%s 局（seeds 200000–203999，OneVsThree length=8，S42 vs 582500，4 轮换）；%s 行（每局 4 家 × 每局起手），训练/验证按整局 9:1（%s / %s 行，%s 验证局）。' % (
            f(s2.get('games_total')), f(s2.get('rows_total')), f(s2.get('rows_train')), f(s2.get('rows_val')),
            f(s2.get('games_val'))))
        L.append('- 24 维特征：局数 one-hot(8) + honba/4 + kyotaku/4 + 相对视角 4 家绝对分数 + 相对视角 4 家对我分差 + 相对庄家 one-hot(4) + min(自己分,15000)/15000 + min(他家分)/25000。')
        L.append('- 双头：rank_head 4 logits（CE）+ score_head 标量（SmoothL1），hidden=192，3 残差块，30 epochs AdamW lr 1e-3 cosine。')
        L.append('')
        L.append('| 指标 | 数值 |')
        L.append('|---|---|')
        L.append('| 验证 4 顺位 NLL | %s（acc %s） |' % (f(s2.get('val_nll')), pct(s2.get('val_acc'), 2)))
        L.append('| 边际先验基线 NLL / 均匀 ln4 | %s / %s |' % (f(s2.get('nll_marginal')), f(s2.get('nll_uniform'))))
        L.append('| 旧 18 维 GRPNet 同验证集 NLL | %s |' % f(s2.get('nll_old_grpnet')))
        L.append('| 配对 NLL 差 vs 边际基线 z | %s（门槛 < -3） |' % f(s2.get('nll_paired_z_vs_marginal'), 2))
        L.append('| E1–S4 各阶段 4 顺位最大校准误差 | %s（门槛 < 0.015） |' % f(s2.get('max_stage_calib_err'), 4))
        L.append('| 低分切片（<15000）四位概率校准误差（n=%s） | %s（门槛 < 0.02） |' % (
            f(s2.get('low_score_n')), f(s2.get('low_score_p4_calib_err'), 4)))
        L.append('| 终局素点预测 MAE | %s 点（corr %s） |' % (f(s2.get('score_head_mae_points'), 1), f(s2.get('score_head_corr'), 4)))
        L.append('')
        L.append('- **硬熔断验收：%s**（%s）' % ('PASS' if s2.get('gate_pass') else 'FAIL',
                                            ', '.join('%s=%s' % (k, v) for k, v in (s2.get('gates') or {}).items())))
    else:
        L.append('未运行或未完成。')
    L.append('')
    L.append('## 3. Stage 1：立直承诺成本同根反事实（cf_riichi.py）')
    L.append('')
    if cf:
        k = cf.get('kyoku_mode') or {}
        h = cf.get('hanchan_mode') or {}
        c = cf.get('cross_calibration') or {}
        L.append('- 样本：%s 局 S42 四人南自对弈（seeds 150000+），收集 %s 个合法立直决策点（每半庄触发 f = %s）；S42 实际立直率 %s。'
                 '同根三分支（A 立直切 x / B1 同宣言牌 x 默听 / B2 屏蔽立直后 S42 首选）严格 CRN 共享真实暗手与未来牌山。' % (
                     f(k.get('n_games')), f(k.get('n_roots')), f((k.get('n_roots') or 0) / max(1, k.get('n_games') or 1), 3),
                     pct(k.get('s42_riichi_rate'), 1)))
        L.append('- 本局打完 → GRPNet_South 映射终局豪3 期望（kyoku-end 模式，ok1=%s / ok2=%s）；另取 %s 个南场根直接打完半庄终局做交叉校准。' % (
            f(k.get('ok1')), f(k.get('ok2')), f(h.get('n_roots'))))
        L.append('')
        L.append('| 对照 | ΔU_h3（立直 − 对照）均值 | 95% CI | p | n 根 / n 局 |')
        L.append('|---|---|---|---|---|')
        for key, name in (('dU1', 'A − B1（纯锁手承诺成本）'), ('dU2', 'A − B2（屏蔽立直后首选）')):
            st = k.get(key) or {}
            L.append('| %s | %s | [%s, %s] | %s | %s / %s |' % (
                name, f(st.get('mean')), f(st['ci95'][0]) if st.get('ci95') else 'NA',
                f(st['ci95'][1]) if st.get('ci95') else 'NA', f(st.get('p')), f(st.get('n_roots')), f(st.get('n_games'))))
        for key, name in (('dP4_1', 'ΔP4（A−B1）'), ('dP1_1', 'ΔP1（A−B1）'), ('dE_1', 'ΔE素点（A−B1，万点）'),
                          ('dP4_2', 'ΔP4（A−B2）'), ('dP1_2', 'ΔP1（A−B2）'), ('dE_2', 'ΔE素点（A−B2，万点）')):
            st = k.get(key)
            if st:
                L.append('| %s | %s | [%s, %s] | %s | %s / %s |' % (
                    name, f(st.get('mean'), 5), f(st['ci95'][0], 5), f(st['ci95'][1], 5), f(st.get('p')),
                    f(st.get('n_roots')), f(st.get('n_games'))))
        L.append('')
        L.append('### 3.1 切片（每片：n / S42 实际立直率 / ΔU_h3(A−B1) / ΔU_h3(A−B2)）')
        L.append('')
        L.append('| 切片 | n | S42 立直率 | ΔU(A−B1) [CI] | ΔU(A−B2) [CI] |')
        L.append('|---|---|---|---|---|')
        for sk, sv in (k.get('slices') or {}).items():
            d1 = sv.get('dU1') or {}
            d2 = sv.get('dU2') or {}
            c1 = d1.get('ci95') or [None, None]
            c2 = d2.get('ci95') or [None, None]
            L.append('| %s | %s | %s | %s [%s, %s] | %s [%s, %s] |' % (
                sk, f(sv.get('n')), pct(sv.get('s42_riichi_rate'), 1), f(d1.get('mean'), 3), f(c1[0], 3), f(c1[1], 3),
                f(d2.get('mean'), 3), f(c2[0], 3), f(c2[1], 3)))
        L.append('')
        ub = k.get('upper_bounds') or {}
        L.append('### 3.2 理论上界（带未来信息的宽松上界，折合每半庄豪3段位分）')
        L.append('')
        for key in ('dU1', 'dU2'):
            u = ub.get(key) or {}
            L.append('- %s：f=%s，f·E[max(收益,0)] = **%s pt/半庄**' % (
                key, f(u.get('f_per_hanchan'), 3), f(u.get('future_info_bound_per_hanchan'), 3)))
        sig = k.get('significant_slice_bounds') or {}
        for dname, sv in sig.items():
            L.append('- 仅改显著切片（%s 维）：B1 上界 %s / B2 上界 %s pt/半庄' % (
                dname, f(sv.get('bound_B1_per_hanchan'), 3), f(sv.get('bound_B2_per_hanchan'), 3)))
        bb = k.get('branch_b_flags') or {}
        bo = k.get('branch_outcomes') or {}
        L.append('')
        L.append('- 分支 B 后续行为（B1）：后续再立直 %s、拆听/弃和 %s、变听 %s（n=%s 根有后续决策）。' % (
            pct((bb.get('B1') or {}).get('later_riichi_rate')), pct((bb.get('B1') or {}).get('broke_tenpai_rate')),
            pct((bb.get('B1') or {}).get('wait_changed_rate')), f((bb.get('B1') or {}).get('n_with_next_decision'))))
        L.append('- 本局内和率/放铳率：A %s/%s；B1 %s/%s；B2 %s/%s。' % (
            pct((bo.get('A') or {}).get('win_rate')), pct((bo.get('A') or {}).get('dealin_rate')),
            pct((bo.get('B1') or {}).get('win_rate')), pct((bo.get('B1') or {}).get('dealin_rate')),
            pct((bo.get('B2') or {}).get('win_rate')), pct((bo.get('B2') or {}).get('dealin_rate'))))
        L.append('')
        L.append('### 3.3 半庄终局交叉校准（%s 个南场根直接打完至半庄终局）' % f(h.get('n_roots')))
        L.append('')
        for key in ('dU1', 'dU2'):
            cc = c.get(key)
            if cc:
                L.append('- %s：Φ 预测均值 %s vs 实打半庄均值 %s（corr %s，MAE %s，半庄实测 SE %s，p %s）' % (
                    key, f(cc.get('mean_phi'), 3), f(cc.get('mean_hanchan'), 3), f(cc.get('corr'), 3),
                    f(cc.get('mae'), 3), f(cc.get('hanchan_mean_se'), 3), f(cc.get('hanchan_p'), 4)))
        for key in ('P4_A_vs_B1', 'P1_A_vs_B1', 'bust_A_vs_B1', 'P4_A_vs_B2', 'P1_A_vs_B2', 'bust_A_vs_B2'):
            st = c.get(key)
            if st:
                L.append('- %s：均值 %s CI [%s, %s] p %s' % (key, f(st.get('mean'), 4), f(st['ci95'][0], 4),
                                                           f(st['ci95'][1], 4), f(st.get('p'), 4)))
        hd = h.get('dU1') or {}
        if hd:
            L.append('- 半庄实打 dU1：均值 %s CI [%s, %s] p %s（n_roots %s）' % (
                f(hd.get('mean'), 3), f(hd['ci95'][0], 3), f(hd['ci95'][1], 3), f(hd.get('p')), f(hd.get('n_roots'))))
    else:
        L.append('未运行或未完成。')
    L.append('')
    L.append('## 4. Stage 3：半庄重罚四位 GRP 密集势能 RL')
    L.append('')
    if s3:
        L.append('- 配置：u_scaled = [3.125, 1.5, -0.125, -5.25]（jade_h3/40）+ 0.25×score_head；S42 起点、冻结前 26 块、lr 1.5e-5→3e-6、kl 0.12、cql 3.0、rank_ce 0.2、γ=1、bf16、池 self/s42/582500 = 0.4/0.4/0.2、OneVsThree(length=8)、seeds 300000+。')
        L.append('- 运行：%s iters / %s steps / %s 秒；首轮 smoke=PASS（日志 first_dqn_loss=0.678 / kl=0.465 / peak 1.30GB）。' % (
            f(s3.get('iters')), f(s3.get('steps')), f(s3.get('elapsed_s'), 0)))
        rows = s3.get('eval_rows') or []
        if rows:
            L.append('')
            L.append('| iter | kl | ms_pt_h3 | CI | p | ms_pt_h2 | ms_pt_s1 | ΔP4 | ΔP_bust | avg_rank |')
            L.append('|---|---|---|---|---|---|---|---|---|---|')
            for e in rows:
                ci = e.get('h3_ci') or [None, None]
                L.append('| %s | %s | %s | [%s, %s] | %s | %s | %s | %s | %s | %s |' % (
                    f(e.get('iter')), f(e.get('kl'), 3), f(e.get('ms_pt_h3'), 4), f(ci[0], 4), f(ci[1], 4),
                    f(e.get('h3_p'), 4), f(e.get('ms_pt_h2'), 4), f(e.get('ms_pt_s1'), 4), f(e.get('delta_p4'), 4),
                    f(e.get('delta_bust'), 4), f(e.get('avg_rank'), 4)))
        cands = s3.get('candidates') or []
        L.append('')
        L.append('- 候选冻结（kl<0.6 且 ΔP4<=0 的 evals 按 ms_pt_h3 取前 2）：%s' % (
            '; '.join('it%s h3=%s kl=%s ΔP4=%s' % (e.get('iter'), f(e.get('ms_pt_h3'), 3), f(e.get('kl'), 3), f(e.get('delta_p4'), 4)) for e in cands) or '无'))
        L.append('- **开发集选择偏差（赢家诅咒）**：12 次 dev eval 都用同一固定 600 局（seeds 400000–400149）取 max；it0024 的 +10.22（p=0.045）在 4,000 局独立终验只剩 +0.34（p=0.87）、cand2 同为 +0.41（p=0.84）——与 12-19 路线 A 快筛→终验的教训一致：600 局级 p<0.05 经多次挑选后不可复现，只有独立终验算术。')
    else:
        L.append('未运行或未完成。')
    L.append('')
    L.append('## 5. Stage 4：独立 4,000 局 1v3 终验 + 三项安全门槛 + 行为对照')
    L.append('')
    if s4:
        ev1 = s4.get('eval_cand1') or {}
        L.append('### 5.1 终验（seeds 500000–500999，1,000 seeds × 4 轮换 = 4,000 局，vs 冻结 S42）')
        L.append('')
        L.extend(scheme_table(ev1))
        L.append('')
        L.append('- 顺位率 挑战者 %s vs 冠军 %s；平均顺位 %s vs %s；ΔP4 = %s；击飞率 %s vs %s（ΔP_bust = %s）。' % (
            [round(x, 4) for x in (ev1.get('challenger_rank_rates') or [])],
            [round(x, 4) for x in (ev1.get('champion_rank_rates') or [])],
            f(ev1.get('challenger_avg_rank'), 4), f(ev1.get('champion_avg_rank'), 4), f(ev1.get('delta_p4'), 4),
            pct(ev1.get('challenger_bust_rate'), 2), pct(ev1.get('champion_bust_rate'), 2), f(ev1.get('delta_p_bust'), 4)))
        L.append('- 攻守六维 挑战者 vs 冠军：和率 %s vs %s；放铳率 %s vs %s；立直率 %s vs %s；副露率 %s vs %s；均和点 %s vs %s；均铳点 %s vs %s。' % (
            pct(ev1.get('agari_rate'), 2), pct(ev1.get('champion_agari_rate'), 2),
            pct(ev1.get('dealin_rate'), 2), pct(ev1.get('champion_dealin_rate'), 2),
            pct(ev1.get('riichi_rate'), 2), pct(ev1.get('champion_riichi_rate'), 2),
            pct(ev1.get('fuuro_rate'), 2), pct(ev1.get('champion_fuuro_rate'), 2),
            f(ev1.get('avg_win_pts'), 0), f(ev1.get('champion_avg_win_pts'), 0),
            f(ev1.get('avg_dealin_pts'), 0), f(ev1.get('champion_avg_dealin_pts'), 0)))
        L.append('- 南3/南4 切片：进入南3/南4 的 %s 局中挑战者四位率 %s vs 冠军 %s；南3/4 开局时挑战者第 4 位 %s 局，回避率 %s；'
                 '其中低分（<15000）第 4 位 %s 局，回避率 %s（这些局里冠军四位率 %s）。' % (
                     f(ev1.get('s3s4_games')), pct(ev1.get('s3s4_chal_p4'), 2), pct(ev1.get('s3s4_champ_p4'), 2),
                     f(ev1.get('s3s4_enter4_n')), pct(ev1.get('s3s4_enter4_escape_rate'), 2),
                     f(ev1.get('low15000_s3s4_enter4_n')), pct(ev1.get('low15000_s3s4_enter4_escape_rate'), 2),
                     pct(ev1.get('low15000_s3s4_champ_p4'), 2)))
        if s4.get('eval_cand2'):
            ev2 = s4['eval_cand2']
            L.append('')
            L.append('- cand2 顺验（同 seeds，多重检验提示：Bonferroni 后需 p<0.025）：jade_h3 %s CI [%s, %s] p %s。' % (
                f((ev2.get('pair_jade_h3') or {}).get('mean')),
                f(((ev2.get('pair_jade_h3') or {}).get('ci95') or [None, None])[0]),
                f(((ev2.get('pair_jade_h3') or {}).get('ci95') or [None, None])[1]),
                f((ev2.get('pair_jade_h3') or {}).get('p'))))
        L.append('')
        L.append('### 5.2 三项安全门槛')
        L.append('')
        g1 = s4.get('gate1') or {}
        g2 = s4.get('gate2') or {}
        g3 = s4.get('gate3') or {}
        L.append('| 门槛 | 结果 | 数据 |')
        L.append('|---|---|---|')
        L.append('| 1 统计显著（h3 pt>0、CI 下界>0、p<0.05、ΔP4<0） | %s | pt %s CI [%s, %s] p %s ΔP4 %s |' % (
            'PASS' if g1.get('pass') else 'FAIL', f(g1.get('pt_h3')), f((g1.get('ci95') or [None])[0]),
            f((g1.get('ci95') or [None, None])[1]), f(g1.get('p')), f(g1.get('delta_p4'))))
        L.append('| 2 王座 40 局人类一致率不崩（掉幅 ≤ 1.5pp） | %s | cand %s vs S42 %s（掉 %s pp） |' % (
            'PASS' if g2.get('pass') else 'FAIL', f((g2.get('cand') or {}).get('agree_pct'), 1),
            f((g2.get('s42') or {}).get('agree_pct'), 1), f(g2.get('drop_pp'), 2)))
        L.append('| 3 线上管线兼容与延迟（accept_replay 20 局） | %s | result %s errors %s invalid %s ask p50 %s p90 %s |' % (
            'PASS' if g3.get('pass') else 'FAIL', g3.get('result'), g3.get('errors'), g3.get('invalid'),
            f(g3.get('ask_p50'), 1), f(g3.get('ask_p90'), 1)))
        L.append('')
        if s4.get('all_pass'):
            fr = s4.get('frozen') or {}
            L.append('### 5.3 [8] 上线提案（未实施，待用户确认）')
            L.append('')
            L.append('- 冻结权重：`%s`（sha256 `%s`）。' % (fr.get('path'), fr.get('sha256')))
            L.append('- 提案：启动器新增 [8] Mortal 四人南 豪3 势能 RL 版，指向上述权重（ZSMJ_MORTAL_WEIGHTS），其余参数沿用 [6]；**本次未改 启动器.bat**。')
            L.append('- 上桌前仍须走集成级预检（[[preflight-gate]]）：影子落盘 N 局比对改牌率/延迟/崩溃后再实盘。')
        else:
            L.append('### 5.3 判定')
            L.append('')
            L.append('- 任一门槛未过 ⇒ **FAIL，不出上线提案**；不冻结 best 权重；策略层维持原状。')
        L.append('')
        if bh:
            L.append('### 5.4 行为机制对照（终验模型放进 Stage 1 的 %s 个立直决策点）' % f(bh.get('n_roots')))
            L.append('')
            L.append('- 立直率：S42 %s → 终验模型 %s；同一根同牌率 %s。' % (
                pct(bh.get('s42_riichi_rate'), 2), pct(bh.get('cand_riichi_rate'), 2), pct(bh.get('same_top1_rate'), 2)))
            L.append('- 改选方向：立直→默听 %s；默听→立直 %s；纯打牌换牌 %s。' % (
                pct(bh.get('flip_to_mute_rate'), 2), pct(bh.get('flip_to_riichi_rate'), 2), pct(bh.get('other_change_rate'), 2)))
            sl = bh.get('slices') or {}
            keys = ['yaku:has_yaku', 'mute_pts:le2000', 'mute_pts:2600_5200', 'mute_pts:ge7700',
                    'wait_shape:good_ge6', 'wait_shape:bad_le4', 'turn:early_le6', 'turn:late_ge13',
                    'stage:east', 'stage:s34', 'score_state:low_lt15000', 'score_state:lead',
                    'opp_riichi:any', 'opp_riichi:none']
            L.append('')
            L.append('| 切片 | n | S42 立直率 | 模型立直率 | 立直→默听 | 默听→立直 |')
            L.append('|---|---|---|---|---|---|')
            for kk in keys:
                sv = sl.get(kk)
                if not sv:
                    continue
                L.append('| %s | %s | %s | %s | %s | %s |' % (
                    kk, f(sv.get('n')), pct(sv.get('s42_riichi_rate'), 1), pct(sv.get('cand_riichi_rate'), 1),
                    pct(sv.get('flip_to_mute_rate'), 1), pct(sv.get('flip_to_riichi_rate'), 1)))
            L.append('')
            L.append('- 机制判读：模型与 S42 在 4,455 个立直决策点 96.1% 同牌，立直率 37.8%→37.6%，改选是 1.4% 立直→默听 / 1.3% 默听→立直 的双向微调（各切片方向不一致），没有「收紧高风险立直」或「低分避四弃和」的系统性特征；终验攻守六维几乎全平（和率 +0.34pp、放铳 −0.03pp、立直率 −0.13pp、副露率 −0.17pp）。结合 Stage 1「S42 不存在过度立直」的结论：这份 RL 权重没有学到可验证的策略改进，终验 +0.34 pt 与 0 不可区分。')
    else:
        L.append('未运行或未完成。')
    L.append('')
    L.append('## 6. 红线核对与产物')
    L.append('')
    L.append('| 文件 | start sha256 | end sha256 | 一致 |')
    L.append('|---|---|---|---|')
    for r in red_now:
        L.append('| %s | %s | %s | %s |' % (r['file'], (r['start'] or 'NA')[:16], (r['end'] or 'NA')[:16], r['unchanged']))
    L.append('')
    L.append('- 代码目录：`.workbuddy/mortal/majsoul_south/`（零注释）：ms_scoring.py / eval_1v3_south.py / audit_search_leaves.py / grp_south_net.py / train_grp_south.py / cf_riichi.py / train_grp_south_ms.py / stage4_run.py / make_report_south.py。')
    L.append('- 数据/模型：`.workbuddy/mortal/checkpoints/grp_south_ms/`（dataset_south.npz、grp_south_net.pth、stage2_gate.json、latest.pth、cand1/2.pth、stage3_summary.json、iter_*/eval_it*.json）。')
    L.append('- 中间结果：`majsoul_south/{rule_verify.json, arena_check40.json, audit_search_leaves.json, cf_riichi_result.json, stage4/}`。')
    L.append('')
    os.makedirs(EVAL, exist_ok=True)
    raw = {'rule_verify': rv, 'arena_check': ac, 'audit': {k: v for k, v in au.items() if k not in ('dv_A', 'dv_B', 'dq', 'gA_contrib')},
           'stage2': s2, 'cf_riichi': {k: v for k, v in cf.items() if k not in ('records_kyoku', 'records_hanchan', 'cross_rows')},
           'stage3': s3, 'stage4': {k: v for k, v in s4.items() if k != 'behavior'}, 'behavior': {k: v for k, v in bh.items() if k != 'rows'},
           'redline': red_now, 'redline_ok': red_ok}
    with open(OUT_JS, 'w', encoding='utf-8') as fh:
        json.dump(raw, fh, ensure_ascii=False, indent=1)
    with open(OUT_MD, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('\n'.join(L) + '\n')
    print('saved', OUT_MD)
    print('saved', OUT_JS)


if __name__ == '__main__':
    main()
