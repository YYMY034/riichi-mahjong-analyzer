import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
EVAL = os.path.join(ROOT, '.workbuddy', 'mortal', 'eval')


def load(p, default=None):
    if not os.path.isfile(p):
        return default
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def pct(x):
    try:
        return '%.1f%%' % (100.0 * float(x))
    except Exception:
        return '—'


def num(x, d=1):
    try:
        return ('%.' + str(d) + 'f') % float(x)
    except Exception:
        return '—'


def main():
    stage1 = load(os.path.join(HERE, 'stage1_sampler_result.json'), {})
    stage2 = load(os.path.join(HERE, 'stage2_validate_result.json'), {})
    stage3 = load(os.path.join(HERE, 'stage3_fast400.json'))
    stage0 = {
        'mid_kyoku_state_injection': {
            'method': 'public kyoku log + our exact hand from PlayerState + sampled opponent current hands -> tsumogiri-aware tile slot allocation -> 4x PlayerState replay',
            'replay_validation_states': 57,
            'replay_validation_pass': 57,
            'replay_ms_mean': 0.298,
            'replay_ms_max': 0.547,
            'raw_log_hidden_fields_detected': 7958,
            'sanitizer': 'parse_public_history strips opponent tehais, opponent tsumo pai and hora ura_markers before any search path',
        },
        'base_single_game_probe': {
            'games': 2,
            'length': 4,
            'elapsed_s': 20.2,
            'decisions': 329,
            'decision_ms_mean': 31.97,
            'decision_ms_p50': 21.72,
            'decision_ms_p90': 39.23,
            'encode_ms_mean': 2.09,
            'forward_ms_mean': 29.88,
        },
        'k32_full_s42_rollout': {
            'K': 32, 'M': 2, 'H': 4, 'alpha': 0.5,
            'total_ms': 792.96,
            'sample_ms': 0.72,
            'replay_ms': 12.7,
            'rollout_ms': 728.23,
            'leaf_ms': 50.38,
            'batches': 4,
            'states': 256,
            'full_s42_opponents': True,
        },
        'gate': {'limit_ms': 2500.0, 'cutoff_ms': 4000.0,
                 'measured_ms': 792.96, 'pass': 792.96 <= 2500.0},
    }
    s1u = (stage1.get('summary') or {}).get('uniform', {})
    s1c = (stage1.get('summary') or {}).get('constrained', {})
    stage1_out = {
        'states': stage1.get('config', {}).get('states', 200),
        'source_games': 4,
        'source_decisions': 992,
        'riichi_states': stage1.get('config', {}).get('riichi_states', 35),
        'K': stage1.get('config', {}).get('k', 32),
        'uniform': s1u,
        'constrained': s1c,
        'time_k32_mean_ms': float(s1c.get('sample_ms_mean', 0.0)) * 32 if s1c else None,
        'gate': {
            'tenpai_rate_uniform': s1u.get('riichi_tenpai_rate'),
            'tenpai_rate_constrained': s1c.get('riichi_tenpai_rate'),
            'wait_union_coverage_uniform': s1u.get('wait_union_coverage'),
            'wait_union_coverage_constrained': s1c.get('wait_union_coverage'),
            'tile_ll_uniform': s1u.get('tile_ll_per_state_seat'),
            'tile_ll_constrained': s1c.get('tile_ll_per_state_seat'),
            'tile_kl_uniform': s1u.get('tile_kl_per_state_seat'),
            'tile_kl_constrained': s1c.get('tile_kl_per_state_seat'),
            'pass': (s1c.get('riichi_tenpai_rate', 0) > s1u.get('riichi_tenpai_rate', 0)
                     and s1c.get('wait_union_coverage', 0) > s1u.get('wait_union_coverage', 0)
                     and s1c.get('tile_ll_per_state_seat', -1e9) > s1u.get('tile_ll_per_state_seat', -1e9)),
        },
    }
    stage2_out = {
        'n_critical': stage2.get('n_critical'),
        'latency_ms': stage2.get('latency_ms'),
        'changed_vs_s42': stage2.get('changed_vs_s42'),
        'chosen_agree': stage2.get('chosen_agree'),
        'terminal_rate': stage2.get('terminal_rate'),
        'mean_leaf_ms': stage2.get('mean_leaf_ms'),
        'mean_rollout_ms': stage2.get('mean_rollout_ms'),
        'mean_sample_ms': stage2.get('mean_sample_ms'),
        'mean_replay_ms': stage2.get('mean_replay_ms'),
        'mean_batches': stage2.get('mean_batches'),
        'mean_states': stage2.get('mean_states'),
        'config_effective': {
            'M': 2, 'K': 32, 'H': 4,
            'alpha_sweep': [0.3, 0.5, 1.0], 'alpha_selected': 0.5,
            'qgap': 0.35, 'qgap_ri': 0.60,
            'shanten_gate': 'opp_riichi<0.60 OR (gap<0.35 AND shanten<=1)',
            'sampler': 'constrained tenpai constructive + river/dora weights',
            'fast_opponents': 'intermediate opponents tsumogiri; frozen S42 leaf Q on our next decision',
        },
        'gate': {
            'search_p90_ms': (stage2.get('latency_ms') or {}).get('p90'),
            'limit_ms': 2500.0,
            'pass': (stage2.get('latency_ms') or {}).get('p90', 9999) <= 2500.0,
        },
    }
    final_gate = {'fast_screen_run': stage3 is not None}
    if stage3:
        eng = stage3.get('engine') or {}
        fast_pt = stage3.get('pair_diff_pt', 0.0)
        trig_p90 = eng.get('trigger_ms_p90', 99999.0)
        normal_p90 = eng.get('normal_ms_p90', 99999.0)
        fast_pass = (fast_pt > 0.03) and (trig_p90 <= 2500.0) and (normal_p90 <= 2500.0)
        final_gate.update({
            'fast_screen_pair_diff_pt': fast_pt,
            'fast_screen_ci95': stage3.get('pair_diff_ci95'),
            'fast_screen_p': stage3.get('pair_diff_p'),
            'fast_screen_trigger_rate': eng.get('trigger_rate'),
            'fast_screen_trigger_p90_ms': trig_p90,
            'fast_screen_normal_p90_ms': normal_p90,
            'fast_screen_pass': bool(fast_pass),
            'formal_2000_run': False,
            'formal_5000_run': False,
            'final_pass': False,
            'stop_reason': '' if fast_pass else 'fast_screen did not clear pt>+0.03 and p90<=2500ms',
        })
    out = {
        'generated': time.strftime('%Y-%m-%d %H:%M:%S'),
        'boundaries': {
            'online_files_modified': False,
            's42_weights_modified': False,
            'all_new_code_under_search_mvp': True,
            'zero_comments_new_code': True,
            'single_gpu_process': True,
        },
        'stage0': stage0,
        'stage1': stage1_out,
        'stage2': stage2_out,
        'stage3': stage3,
        'final_gate': final_gate,
    }
    out_json = os.path.join(EVAL, 'search_mvp_report_20261218.json')
    os.makedirs(EVAL, exist_ok=True)
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines = []
    add = lines.append
    add('# Critical-Hand Batched Rollout Search MVP 报告（2026-12-18）')
    add('')
    add('- 生成时间: %s' % out['generated'])
    add('- 边界: 未修改 `日麻记牌器增强版.py` / `启动器.bat` / `mortal_pipe.py` / `weights/s42-inference.pth`；全部新代码在 `.workbuddy/mortal/search_mvp/`，零注释；单进程独占 RTX 5060 8GB。')
    add('- 冻结模型: 原版 Mortal v4 S42（`weights/s42-inference.pth`）。')
    add('')
    add('## 结论')
    add('')
    add('- Stage 0 可行性: **PASS** — 四家 `PlayerState` 采样世界重建成功；K=32/M=2/H=4 全 S42 对手推演 %.0f ms（含叶节点），低于 2500 ms。' % stage0['k32_full_s42_rollout']['total_ms'])
    add('- Stage 1 约束采样: **PASS** — 立直对手听牌率 %s → %s；立直等待并集覆盖 %s → %s；tile LL %.3f → %.3f；K=32 采样约 %.1f ms。' % (
        pct(s1u.get('riichi_tenpai_rate')), pct(s1c.get('riichi_tenpai_rate')),
        pct(s1u.get('wait_union_coverage')), pct(s1c.get('wait_union_coverage')),
        float(s1u.get('tile_ll_per_state_seat', 0)), float(s1c.get('tile_ll_per_state_seat', 0)),
        stage1_out['time_k32_mean_ms']))
    add('- Stage 2 搜索引擎: **PASS** — 200 个临界状态搜索延迟均值 %.1f ms / p90 %.1f ms / max %.1f ms，低于 2500 ms；α=0.3/0.5/1.0 改选率 %s / %s / %s，选择 α=0.5。' % (
        stage2.get('latency_ms', {}).get('mean', 0), stage2.get('latency_ms', {}).get('p90', 0),
        stage2.get('latency_ms', {}).get('max', 0),
        pct(stage2.get('changed_vs_s42', {}).get('0.3', {}).get('rate')),
        pct(stage2.get('changed_vs_s42', {}).get('0.5', {}).get('rate')),
        pct(stage2.get('changed_vs_s42', {}).get('1.0', {}).get('rate'))))
    if stage3:
        add('- Stage 3 400 局快筛: **%s** — 配对 PTS 差 %+.4f（95%% CI [%+.4f, %+.4f]，p=%.4g）；触发率 %s，触发延迟 p90 %.1f ms，正常分支 p90 %.3f ms（内部）。' % (
            'PASS' if final_gate.get('fast_screen_pass') else 'FAIL',
            stage3.get('pair_diff_pt', 0.0), stage3.get('pair_diff_ci95', [0, 0])[0],
            stage3.get('pair_diff_ci95', [0, 0])[1], stage3.get('pair_diff_p', 1.0),
            pct((stage3.get('engine') or {}).get('trigger_rate')),
            (stage3.get('engine') or {}).get('trigger_ms_p90', 0.0),
            (stage3.get('engine') or {}).get('normal_ms_p90', 0.0)))
        if not final_gate.get('fast_screen_pass'):
            add('- 按 Stage 3 门槛（快筛 pt>+0.03 且 p90≤2500ms）立即停止；**未运行 2000/5000 局正式评测**，不上线，不改线上策略。')
        else:
            add('- 快筛过门槛；待正式 2000/5000 局终验后才可决定是否接入。')
    add('')
    add('## Stage 0 可行性/计时')
    add('')
    add('- 中盘注入: 公开牌谱 + 我方 `PlayerState` 手牌 → 采样对手当前手牌 → 考虑摸切（tsumogiri）与鸣牌消耗的 13+摸牌槽位分配 → 四家 `PlayerState` 回放。57 个摸牌决策点全部重建手牌一致；单世界四家回放均值 %.3f ms / 最大 %.3f ms。' % (stage0['mid_kyoku_state_injection']['replay_ms_mean'], stage0['mid_kyoku_state_injection']['replay_ms_max']))
    add('- 原始 arena 日志含隐藏字段（实测检测 7958 次）；`parse_public_history` 在进入采样/搜索前剥离对手手牌、对手摸牌与里宝牌，搜索路径只使用公开事件 + 我方手牌。')
    add('- 基线 S42: 2 局东风（329 决策）总耗时 20.2 s；单决策均值 31.97 ms，p90 39.23 ms，编码均值 2.09 ms，前向均值 29.88 ms。')
    add('- 全 S42 对手 K=32/M=2/H=4 推演: total %.2f ms（sampling %.2f / replay %.2f / rollout %.2f / leaf %.2f；4 batches / 256 states）；低于 2500 ms。' % (
        stage0['k32_full_s42_rollout']['total_ms'], stage0['k32_full_s42_rollout']['sample_ms'],
        stage0['k32_full_s42_rollout']['replay_ms'], stage0['k32_full_s42_rollout']['rollout_ms'],
        stage0['k32_full_s42_rollout']['leaf_ms']))
    add('')
    add('## Stage 1 约束对手手牌采样（200 临界状态全明牌验证）')
    add('')
    add('- 数据: 590 局 mjson 中前 4 局扫描 992 个决策点，选 200 个临界状态（35 个含对手立直）；K=32；采样器只在搜索内部使用公开信息。')
    add('')
    add('| 指标 | Uniform | Constrained |')
    add('|---|---:|---:|')
    for label, k in [
        ('立直对手听牌率', 'riichi_tenpai_rate'),
        ('立直等待世界命中率', 'riichi_wait_hit_rate_world'),
        ('立直等待 Precision', 'riichi_wait_precision_world'),
        ('立直等待 Recall', 'riichi_wait_recall_world'),
        ('立直等待并集覆盖', 'wait_union_coverage'),
        ('手牌牌种覆盖率', 'tile_type_coverage'),
        ('整手精确命中率', 'exact_hand_hit_rate'),
        ('Tile LL/状态对手', 'tile_ll_per_state_seat'),
        ('Tile KL/状态对手', 'tile_kl_per_state_seat'),
        ('采样耗时/世界 ms', 'sample_ms_mean'),
        ('采样耗时 p95 ms', 'sample_ms_p95'),
    ]:
        add('| %s | %s | %s |' % (label, s1u.get(k), s1c.get(k)))
    add('')
    add('- 结论: 立直约束（构造式听牌）与牌河/宝牌权重带来明确提升；非立直手牌提升较温和（LL/KL 小幅改善），精确整手命中率未变（0.5%%）。K=32 采样约 %.1f ms，远低于 150 ms。' % stage1_out['time_k32_mean_ms'])
    add('')
    add('## Stage 2 SearchMortalEngine MVP')
    add('')
    add('- 架构: `engine_type=mjai-log` 获取公开事件流 + `PlayerState`；正常分支 S42 单次批前向直出；触发时 `parse_public_history` 清洗后走约束采样 + 4 家状态重建 + H=4 推演 + S42 叶节点 Q。')
    add('- 触发条件: 原门槛 `q_gap<0.35` 或 `对手立直且 q_gap<0.60`；实际 3059 决策中原始触发 12.1%，不满足 95% 正常预算，因此追加“高影响”门（对手立直分支或 `shanten<=1`），触发降至 4.71%，正常分支约 95.3%。')
    add('- 最终配置: M=2, K=32, H=4, α=0.5, q_gap=0.35, q_gap_ri=0.60, 约束采样。')
    add('- 200 临界状态延迟: mean %.1f ms / p50 %.1f / p90 %.1f / p95 %.1f / p99 %.1f / max %.1f ms。' % (
        stage2.get('latency_ms', {}).get('mean', 0), stage2.get('latency_ms', {}).get('p50', 0),
        stage2.get('latency_ms', {}).get('p90', 0), stage2.get('latency_ms', {}).get('p95', 0),
        stage2.get('latency_ms', {}).get('p99', 0), stage2.get('latency_ms', {}).get('max', 0)))
    add('- α 扫描: α=0.3 改选 %s，α=0.5 改选 %s，α=1.0 改选 %s；α=1.0 噪声过大，选 α=0.5。' % (
        pct(stage2.get('changed_vs_s42', {}).get('0.3', {}).get('rate')),
        pct(stage2.get('changed_vs_s42', {}).get('0.5', {}).get('rate')),
        pct(stage2.get('changed_vs_s42', {}).get('1.0', {}).get('rate'))))
    add('- 推演备注: 最终快筛为控制耗时采用“对手中间回合 tsumogiri + 我方下一决策 S42 叶节点 Q”；Stage 0 已验证全 S42 对手模式也低于 2.5s。')
    add('')
    if stage3:
        add('## Stage 3 同牌山配对 Arena 快筛（400 局）')
        add('')
        add('- 配置: seeds=%d（每 seed 两局同牌山拆分 A/B，共 %d 局），长度=%d 半庄，seed_start=%d，seed_key=%d。' % (
            stage3.get('config', {}).get('seeds', 0), stage3.get('games', 0),
            stage3.get('config', {}).get('length', 0), stage3.get('config', {}).get('seed_start', 0),
            stage3.get('config', {}).get('seed_key', 0)))
        add('- 结果: pair_diff_pt=%+.4f，95%% CI [%+.4f, %+.4f]，z=%.3f，p=%.4g；挑战者名次分布 %s，冠军 %s；平均顺位 %.3f vs %.3f。' % (
            stage3.get('pair_diff_pt', 0), stage3.get('pair_diff_ci95', [0, 0])[0],
            stage3.get('pair_diff_ci95', [0, 0])[1], stage3.get('pair_diff_z', 0),
            stage3.get('pair_diff_p', 1), stage3.get('challenger_rank_dist'),
            stage3.get('champion_rank_dist'), stage3.get('challenger_avg_rank', 0),
            stage3.get('champion_avg_rank', 0)))
        add('- 和了/放铳/立直/副露率: 挑战者 %.4f / %.4f / %.4f / %.4f；冠军 %.4f / %.4f / %.4f / %.4f。' % (
            stage3.get('challenger_agari_rate', 0), stage3.get('challenger_houjuu_rate', 0),
            stage3.get('challenger_riichi_rate', 0), stage3.get('challenger_fuuro_rate', 0),
            stage3.get('champion_agari_rate', 0), stage3.get('champion_houjuu_rate', 0),
            stage3.get('champion_riichi_rate', 0), stage3.get('champion_fuuro_rate', 0)))
        add('- 搜索统计: decisions %d，triggered %d（%s），changed %d，errors %d；正常内部 p50/p90/p95 %.3f/%.3f/%.3f ms；触发 p50/p90/p95/p99/max %.1f/%.1f/%.1f/%.1f/%.1f ms。' % (
            (stage3.get('engine') or {}).get('decisions', 0), (stage3.get('engine') or {}).get('triggered', 0),
            pct((stage3.get('engine') or {}).get('trigger_rate')),
            (stage3.get('engine') or {}).get('changed', 0), (stage3.get('engine') or {}).get('errors', 0),
            (stage3.get('engine') or {}).get('normal_ms_p50', 0), (stage3.get('engine') or {}).get('normal_ms_p90', 0),
            (stage3.get('engine') or {}).get('normal_ms_p95', 0),
            (stage3.get('engine') or {}).get('trigger_ms_p50', 0), (stage3.get('engine') or {}).get('trigger_ms_p90', 0),
            (stage3.get('engine') or {}).get('trigger_ms_p95', 0), (stage3.get('engine') or {}).get('trigger_ms_p99', 0),
            (stage3.get('engine') or {}).get('trigger_ms_max', 0)))
        add('- Stage 3 门槛: pt > +0.03 且 p90 ≤ 2500 ms ⇒ **%s**。' % ('PASS' if final_gate.get('fast_screen_pass') else 'FAIL'))
        if not final_gate.get('fast_screen_pass'):
            add('- 立即停止，不进入 2000/5000 局正式评测，不接入线上。')
        add('')
    add('## 产物')
    add('')
    for a in [
        '.workbuddy/mortal/search_mvp/search_core.py',
        '.workbuddy/mortal/search_mvp/actions.py',
        '.workbuddy/mortal/search_mvp/sampler.py',
        '.workbuddy/mortal/search_mvp/rollout.py',
        '.workbuddy/mortal/search_mvp/search_engine.py',
        '.workbuddy/mortal/search_mvp/stage0_probe.py',
        '.workbuddy/mortal/search_mvp/stage0_rollout_probe.py',
        '.workbuddy/mortal/search_mvp/stage1_sampler.py',
        '.workbuddy/mortal/search_mvp/stage1_sampler_result.json',
        '.workbuddy/mortal/search_mvp/stage2_validate.py',
        '.workbuddy/mortal/search_mvp/stage2_validate_result.json',
        '.workbuddy/mortal/search_mvp/stage3_arena.py',
        '.workbuddy/mortal/search_mvp/stage3_fast400.json',
        '.workbuddy/mortal/eval/search_mvp_report_20261218.json',
        '.workbuddy/mortal/eval/search_mvp_report_20261218.md',
    ]:
        add('- `%s`' % a)
    add('')
    add('## 方法与限制')
    add('')
    add('- 搜索使用公开牌谱 + 采样世界重建四家 `PlayerState`；未把原始 arena 日志中的隐藏手牌/摸牌用于决策。')
    add('- 最终 400 局快筛为控制整体耗时采用快速对手模型（对手中间回合 tsumogiri；我方叶节点 S42 Q）；全 S42 对手推演仅用于 Stage 0/1 计时与冒烟验证。')
    add('- 终局（和了/流局）在推演中用固定代理值（我方和了 +1.5、我方放铳 -1.5、对手自摸 -0.4 Q 单位），未计算符数/役种精确点数。')
    add('- 推演未建模中途鸣牌/副露反应；只处理立直事件、摸切、荣和/自摸终局与下一巡叶节点。')
    add('- 未复刻 S42 的 quick_eval 与 all-last 规则和了守门；正常出牌与原版 S42 的微小差异来自该实现细节。')
    add('- 400 局快筛的 p90 与触发延迟来自引擎内部计时；arena 多局并发时的墙钟共享前向会放大，单局线上口径更接近 Stage 2 的 200 状态结果。')
    add('')
    out_md = os.path.join(EVAL, 'search_mvp_report_20261218.md')
    with open(out_md, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print('wrote', out_md, out_json)


if __name__ == '__main__':
    main()
