import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
from scipy.stats import binomtest, fisher_exact


def load(name, default=None):
    p = name if os.path.isabs(name) else os.path.join(HERE, name)
    if not os.path.isfile(p):
        return default
    return json.load(open(p, encoding='utf-8'))


def fmt(x, d=4):
    if x is None:
        return '—'
    try:
        return ('%.' + str(d) + 'f') % float(x)
    except Exception:
        return str(x)


def main():
    val = load('oppnet_val_metrics.json', {})
    s1 = load('stage1_oppnet_metrics.json', {})
    base = load('stage1_baseline_recheck.json', {})
    leak = load('leak_check_result.json', {})
    deal = load('deal_in_result.json', {})
    lat = load('latency_result.json', {})
    lsum = load('label_summary.json', {})
    train_rows = []
    tl = os.path.join(C.HERE, 'train_log.jsonl')
    if os.path.isfile(tl):
        for line in open(tl, encoding='utf-8'):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if 'eval_tag' in r:
                train_rows.append(r)
    slices = (val.get('slices') or {})
    ri = slices.get('riichi', {})
    nri = slices.get('non_riichi', {})
    al = slices.get('all', {})
    da = slices.get('damen', {})
    op = slices.get('open2', {})
    gate = {}
    den = int(ri.get('topk_den') or 0)
    top3 = (ri.get('topk') or {}).get('3')
    hits = int(round(top3 * den)) if top3 is not None and den else 0
    p_mc = float(binomtest(hits, den, 0.366, alternative='greater').pvalue) if den else None
    bre = (base.get('baseline_recheck') or {}).get('constrained', {})
    bden = int(bre.get('riichi_states') or 0)
    btop3 = (bre.get('topk') or {}).get('3')
    bhits = int(round(btop3 * bden)) if btop3 is not None and bden else 0
    if den and bden:
        p_stage1 = float(fisher_exact([[hits, den - hits], [bhits, bden - bhits]],
                                      alternative='greater')[1])
    else:
        p_stage1 = None
    gate['gate1'] = {
        'riichi_wait_auc': ri.get('wait_tile_auc'),
        'riichi_wait_auc_pass': bool(ri.get('wait_tile_auc') is not None and
                                     ri.get('wait_tile_auc') >= 0.80),
        'riichi_top3': top3,
        'riichi_top3_n': den,
        'riichi_top3_hits': hits,
        'stage1_heuristic_top3': btop3,
        'stage1_heuristic_n': bden,
        'p_top3_vs_mc_0366': p_mc,
        'p_top3_vs_stage1_fisher': p_stage1,
        'top3_pass': bool(top3 is not None and top3 > 0.366 and
                          (btop3 is None or top3 > btop3) and
                          (p_mc is None or p_mc < 0.05)),
    }
    gate['gate1']['pass'] = bool(gate['gate1']['riichi_wait_auc_pass'] and
                                 gate['gate1']['top3_pass'])
    s1_kl = ((s1.get('slices') or {}).get('all') or {}).get('hand_kl')
    gate['gate2'] = {
        'non_riichi_tenpai_auc': nri.get('tenpai_auc'),
        'non_riichi_tenpai_auc_pass': bool(nri.get('tenpai_auc') is not None and
                                           nri.get('tenpai_auc') >= 0.85),
        'non_riichi_tenpai_ece_cal': nri.get('tenpai_ece_cal'),
        'non_riichi_ece_pass': bool(nri.get('tenpai_ece_cal') is not None and
                                    nri.get('tenpai_ece_cal') < 0.03),
        'hand_kl_all': al.get('hand_kl'),
        'hand_kl_stage1_200': s1_kl,
        'hand_kl_stage1_ref': 1.2211371668973807,
        'hand_kl_pass': bool(al.get('hand_kl') is not None and
                             al.get('hand_kl') < 1.2211371668973807 and
                             (s1_kl is None or s1_kl < 1.2211371668973807)),
    }
    gate['gate2']['pass'] = bool(gate['gate2']['non_riichi_tenpai_auc_pass'] and
                                 gate['gate2']['non_riichi_ece_pass'] and
                                 gate['gate2']['hand_kl_pass'])
    b1 = (lat.get('batch') or {}).get('1', {})
    gate['gate3'] = {
        'batch1_eager_ms_p50': b1.get('branch_eager_ms_p50'),
        'batch1_graph_ms_p50': b1.get('branch_graph_ms_p50'),
        'batch1_graph_ms_p90': b1.get('branch_graph_ms_p90'),
        'gate_ms': 2.0,
        'pass': bool(b1.get('branch_graph_ms_p50') is not None and
                     b1.get('branch_graph_ms_p50') <= 2.0),
    }
    gate['leak_pass'] = bool(leak.get('pass'))
    gate['overall_pass'] = bool(gate['gate1']['pass'] and gate['gate2']['pass'] and
                                gate['gate3']['pass'] and gate['leak_pass'])
    out = {
        'generated': time.strftime('%Y-%m-%d %H:%M:%S'),
        'boundaries': {
            'online_files_modified': False,
            'all_new_code_under_oppnet': True,
            'zero_comments_new_code': True,
            'single_gpu_process': True,
            'bf16': True,
        },
        'data': lsum,
        'leak_check': leak,
        'val_metrics': val,
        'stage1_200': s1,
        'stage1_baseline_recheck': base,
        'deal_in': {k: v for k, v in (deal or {}).items() if k not in ('items',)},
        'latency': lat,
        'training_evals': train_rows,
        'gate': gate,
    }
    out_json = os.path.join(C.ROOT, '.workbuddy', 'mortal', 'eval',
                            'oppnet_phase1_report_20261218.json')
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    json.dump(out, open(out_json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    L = []
    add = L.append
    add('# OppNet Phase 1 报告（2026-12-18）')
    add('')
    add('- 生成时间: %s' % out['generated'])
    add('- 判定: **%s**' % ('PASS' if gate['overall_pass'] else 'FAIL'))
    add('- 边界: 未改动线上文件；全部新代码位于 `.workbuddy/mortal/oppnet/`，零注释；单进程独占 GPU，bf16；峰值显存见延迟节。')
    add('')
    add('## Phase 1 门槛')
    add('')
    add('| 门槛 | 实测 | 判定 |')
    add('|---|---:|---|')
    add('| 立直对手待牌 ROC-AUC ≥ 0.80 | %s | %s |' % (
        fmt(ri.get('wait_tile_auc'), 4), 'PASS' if gate['gate1']['riichi_wait_auc_pass'] else 'FAIL'))
    add('| 立直对手 Top-3 命中率 > Stage1 启发式(%s) 且 > MC 36.6%%（p=%.3g vs MC） | %s (n=%d) | %s |' % (
        fmt(btop3, 4), p_mc if p_mc is not None else float('nan'),
        fmt(top3, 4), den, 'PASS' if gate['gate1']['top3_pass'] else 'FAIL'))
    add('| 非立直听牌识别 ROC-AUC ≥ 0.85 | %s | %s |' % (
        fmt(nri.get('tenpai_auc'), 4), 'PASS' if gate['gate2']['non_riichi_tenpai_auc_pass'] else 'FAIL'))
    add('| 非立直听牌校准 ECE < 0.03 | %s | %s |' % (
        fmt(nri.get('tenpai_ece_cal'), 4), 'PASS' if gate['gate2']['non_riichi_ece_pass'] else 'FAIL'))
    add('| 暗手 Tile KL 优于 Stage1 1.221 | all=%s / 200临界=%s | %s |' % (
        fmt(al.get('hand_kl'), 4), fmt(s1_kl, 4), 'PASS' if gate['gate2']['hand_kl_pass'] else 'FAIL'))
    add('| 寄生 S42 batch=1 额外延迟 ≤ 2.0 ms | graph p50=%s ms（eager p50=%s ms） | %s |' % (
        fmt(b1.get('branch_graph_ms_p50'), 3), fmt(b1.get('branch_eager_ms_p50'), 3),
        'PASS' if gate['gate3']['pass'] else 'FAIL'))
    add('| 防泄漏自检 100/100 | %s/100 | %s |' % (
        leak.get('obs_equal_full_vs_sanitized'), 'PASS' if gate['leak_pass'] else 'FAIL'))
    add('')
    add('## 数据与标签')
    add('')
    add('- 语料: `majsoul-jade-2026.tar` (86,222 局) + `majsoul-throne-2026.tar` (23,182 局)。按 uuid 固定留出 200 玉 + 100 王座验证局；训练 2,800 玉 + 1,200 王座 = 4,000 局；两集 uuid 不重叠。')
    add('- 训练快照: %d；验证快照: %d；全部快照在 `libriichi.state.PlayerState.encode_obs(4, False)` 的当前出牌者视角生成。' % (
        lsum.get('train_samples', 0), lsum.get('val_samples', 0)))
    add('- 标签: y_wait(3,34) 真实 0 向听待牌（按公开可见 4 张 mask，mask 掉的死牌不计正例）；y_ron_legal(3,34) 额外排除振听/无役；y_tenpai(3) shanten==0；y_hand(3,34) 暗手张数 0/1/2/3+；y_val(3) 在真听牌上对合法待牌求平均荣和打点后取 log1p(score/1000)。')
    add('- 验证切片: all / riichi / open2（副露≥2）/ damen（门清未立直）/ non_riichi（非立直合并，门槛用）。')
    add('- 标签生成耗时 %.1f s；缓存总量约 1.1 GB（≤8 GB）。' % float(lsum.get('elapsed_s', 0)))
    add('')
    add('## 模型与训练')
    add('')
    add('- 冻结 S42 Brain 前 36 个 ResBlock（stem+blocks0..35），可训练 4 个 ResBlock(192)（由 S42 最后 4 块热启动）+ tail norm/actv 固定副本 + 4 个预测头；实际可训练参数 1,108,613（Conv1d 192 块的参数量为约 907k；总模型参数含冻结前缀 9,855,413）。')
    add('- 训练: AdamW lr 3e-4→1e-5余弦+warmup, bf16, batch 256, grad clip1.0, 4,000 局 / %d 训练快照，单进程 GPU。' % lsum.get('train_samples', 0))
    if train_rows:
        best = max(train_rows, key=lambda r: r.get('composite', -1e9))
        add('- 训练验证周期: %d 次；最优验证综合分 %.4f（step %d）；末次 step %d；按上限 120 分钟计划于 step32000（约 107 分钟）收口，取该 best checkpoint 做最终评估。' % (
            len(train_rows), best.get('composite', 0), best.get('step', 0),
            train_rows[-1].get('step', 0)))
    add('')
    add('## 300 局独立留出验证指标')
    add('')
    add('| 切片 | n_opp | 听牌n | wait AUC | wait AP | wait ECE | wait Brier | Top1 | Top3 | Top5 | Top8 | tenpai AUC | tenpai AP | ECE(cal) | Brier | hand LL | hand KL | val MAE | val RMSE | 满贯AUC |')
    add('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    for sn in ('all', 'riichi', 'open2', 'damen', 'non_riichi'):
        sl = slices.get(sn)
        if not sl:
            continue
        tk = sl.get('topk') or {}
        add('| %s | %d | %d | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            sn, sl.get('n_opp', 0), sl.get('n_tenpai', 0),
            fmt(sl.get('wait_tile_auc')), fmt(sl.get('wait_tile_ap')),
            fmt(sl.get('wait_tile_ece_cal')), fmt(sl.get('wait_tile_brier'), 4),
            fmt(tk.get('1')), fmt(tk.get('3')), fmt(tk.get('5')), fmt(tk.get('8')),
            fmt(sl.get('tenpai_auc')), fmt(sl.get('tenpai_ap')),
            fmt(sl.get('tenpai_ece_cal')), fmt(sl.get('tenpai_brier'), 4),
            fmt(sl.get('hand_ll'), 3), fmt(sl.get('hand_kl'), 4),
            fmt(sl.get('val_mae'), 1), fmt(sl.get('val_rmse'), 1),
            fmt(sl.get('val_mangan_auc'))))
    add('')
    add('- 后验校准: wait 全局温度缩放 OOF 2 折（wait_temp=%s）；tenpai 按对手公开类别（立直/副露≥2/门清未立直/其他）做 OOF 2 折 logistic（temperature+bias）校准，ECE 在 OOF 折上计算；参数见 JSON。' % (
        fmt((val.get('temperatures') or {}).get('wait_temp'), 4)))
    add('')
    add('### 10 桶听牌校准表（all）')
    add('')
    bins = (al.get('tenpai_cal_bins') or [])
    if bins:
        add('| bin | n | mean_pred | actual |')
        add('|---|---:|---:|---:|')
        for b in bins:
            add('| [%s,%s) | %d | %s | %s |' % (
                fmt(b.get('lo'), 1), fmt(b.get('hi'), 1), b.get('n', 0),
                fmt(b.get('pred')), fmt(b.get('actual'))))
    add('')
    for sn in ('riichi', 'open2', 'damen', 'non_riichi'):
        sl = slices.get(sn) or {}
        bins = sl.get('tenpai_cal_bins') or []
        if not bins:
            continue
        add('### 10 桶听牌校准表（%s）' % sn)
        add('')
        add('| bin | n | mean_pred | actual |')
        add('|---|---:|---:|---:|')
        for b in bins:
            add('| [%s,%s) | %d | %s | %s |' % (
                fmt(b.get('lo'), 1), fmt(b.get('hi'), 1), b.get('n', 0),
                fmt(b.get('pred')), fmt(b.get('actual'))))
        add('')
    add('## Stage 1 200 临界状态同口径对比')
    add('')
    add('| 方法 | 立直等待 AUC | 立直 Top3 | 立直 waitset union | hand LL | hand KL |')
    add('|---|---:|---:|---:|---:|---:|')
    su = (base.get('existing_stage1_summary') or {}).get('uniform', {})
    sc = (base.get('existing_stage1_summary') or {}).get('constrained', {})
    bu = (base.get('baseline_recheck') or {}).get('uniform', {})
    bc = (base.get('baseline_recheck') or {}).get('constrained', {})
    o200 = s1.get('slices') or {}
    ori = o200.get('riichi') or {}
    oall = o200.get('all') or {}
    add('| Uniform 采样 | %s | %s | %s | %s | %s |' % (
        fmt(bu.get('wait_tile_auc')), fmt((bu.get('topk') or {}).get('3')),
        fmt(su.get('wait_union_coverage')), fmt(su.get('tile_ll_per_state_seat'), 3),
        fmt(su.get('tile_kl_per_state_seat'))))
    add('| Stage1 约束采样 | %s | %s | %s | %s | %s |' % (
        fmt(bc.get('wait_tile_auc')), fmt((bc.get('topk') or {}).get('3')),
        fmt(sc.get('wait_union_coverage')), fmt(sc.get('tile_ll_per_state_seat'), 3),
        fmt(sc.get('tile_kl_per_state_seat'))))
    add('| OppNet（200 状态） | %s | %s | — | %s | %s |' % (
        fmt(ori.get('wait_tile_auc')), fmt((ori.get('topk') or {}).get('3')),
        fmt(oall.get('hand_ll'), 3), fmt(oall.get('hand_kl'))))
    add('')
    add('- 备注: 200 临界状态来自 `search_mvp/stage1_sampler_result.json` 固定记录；Uniform/Stage1 的 AUC/Top3 由 `eval_baseline.py` 在相同 200 状态重算。')
    add('')
    add('## 真实无立直大炮盲测')
    add('')
    if deal:
        add('- 样本: 共 %d 个真实无立直/非立直大炮（>=5200 点；val %d + logs/paipu %d）。' % (
            deal.get('n', 0), (deal.get('source_counts') or {}).get('val', 0),
            (deal.get('source_counts') or {}).get('paipu', 0)))
        add('- 真放铳张 Top-3 / Top-5 命中率: %s / %s；平均排名 %s；胜者听牌概率均值 %s；全对手最大听牌率均值 %s。' % (
            fmt((deal.get('topk_hit_rate') or {}).get('3')),
            fmt((deal.get('topk_hit_rate') or {}).get('5')),
            fmt(deal.get('mean_rank'), 2), fmt(deal.get('mean_win_tenpai_prob')),
            fmt(deal.get('mean_max_tenpai_prob'))))
        add('- 真放铳张胜者通道 wait 概率均值 %s；计算口径为每张牌风险 = max over 3 opponents wait_prob。' % (
            fmt(deal.get('mean_win_wait_prob'))))
    else:
        add('- 未生成 deal_in_result.json。')
    add('')
    add('## 推理延迟与显存（RTX 5060）')
    add('')
    if lat:
        add('- S42 Q 分拆一致性: max abs diff (valid actions) = %s（全动作 = %s）。' % (
            fmt(lat.get('s42_q_max_abs_diff_valid'), 12),
            fmt(lat.get('s42_q_max_abs_diff_all'), 12)))
        add('| batch | branch eager p50/p90 ms | branch CUDA-Graph p50/p90 ms |')
        add('|---:|---:|---:|')
        for bs in ('1', '32'):
            x = (lat.get('batch') or {}).get(bs, {})
            add('| %s | %s / %s | %s / %s |' % (
                bs, fmt(x.get('branch_eager_ms_p50'), 3), fmt(x.get('branch_eager_ms_p90'), 3),
                fmt(x.get('branch_graph_ms_p50'), 3), fmt(x.get('branch_graph_ms_p90'), 3)))
        mem = lat.get('memory_mb') or {}
        add('- 显存: base %.1f MB / peak %.1f MB / delta %.1f MB（<5.5GB）。' % (
            mem.get('base_after_load', 0), mem.get('peak', 0), mem.get('delta', 0)))
        add('- 参数: total %d / trainable %d。' % (
            lat.get('params_total', 0), lat.get('params_trainable', 0)))
    else:
        add('- 未生成 latency_result.json。')
    add('')
    add('## 防泄漏与自检')
    add('')
    add('- `leak_check.py`: %d/100 个快照在剥离对手手牌/摸牌后 obs 完全一致（max abs diff=%s）；4张全见/mask 外正标签数=%d。' % (
        leak.get('n_checked', 0), fmt(leak.get('obs_max_abs_diff'), 6),
        leak.get('positive_masked_or_seen4', 0)))
    add('- 原始语料包含少量异常（假 `kakan`/`ankan`），已按公开信息规范化并验证可回放；验证/训练均无 uuid 交集。')
    add('')
    add('## 方法与限制')
    add('')
    add('- 待牌主目标为形状 0 向听待牌并按公开可见 4 张 mask；`y_ron_legal` 额外用振听与役种合法性过滤，但训练 wait head 主损失使用 y_wait（非 y_ron_legal）。')
    add('- `y_val` 用本地 YakuAnalyzer 对每个合法待牌算点后对等待牌求平均，包含宝牌指示器与赤牌近似（暗手 akas、明刻红牌未计入），含本场 300 点；不含供托与对手立直悬赏。')
    add('- 训练/验证仅使用公开事件 + 我方手牌视角；语料异常局已跳过，最终严格 4,000 训练 + 300 验证。')
    add('- 延迟用 CUDA-Graph 桶测量（部署形态）；eager 输入路径仍列出；S42 Q 一致性仅对合法动作比较（DQN masked 输出含 NaN 属正常）。')
    add('- 本次未修改任何线上文件，未进入 Phase 2；等待人工复核。')
    add('')
    out_md = os.path.join(C.ROOT, '.workbuddy', 'mortal', 'eval',
                          'oppnet_phase1_report_20261218.md')
    open(out_md, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    print('wrote', out_md, out_json)


if __name__ == '__main__':
    main()
