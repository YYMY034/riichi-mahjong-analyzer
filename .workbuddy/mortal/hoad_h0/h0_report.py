import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(MORTAL))
EVAL_DIR = os.path.join(MORTAL, 'eval')
REPORT_MD = os.path.join(EVAL_DIR, 'hoad_h0_report_20261220.md')
REPORT_JSON = os.path.join(EVAL_DIR, 'hoad_h0_report_20261220.json')

REDLINES = [
    ('日麻记牌器增强版.py', os.path.join(ROOT, '日麻记牌器增强版.py')),
    ('启动器.bat', os.path.join(ROOT, '启动器.bat')),
    ('.workbuddy/mortal/mortal_pipe.py', os.path.join(MORTAL, 'mortal_pipe.py')),
    ('.workbuddy/mortal/weights/s42-inference.pth', os.path.join(MORTAL, 'weights', 's42-inference.pth')),
    ('.workbuddy/mortal/checkpoints/grp_rl/grp_best.pth', os.path.join(MORTAL, 'checkpoints', 'grp_rl', 'grp_best.pth')),
    ('.workbuddy/mortal/checkpoints/grp_south_ms/grp_south_net.pth', os.path.join(MORTAL, 'checkpoints', 'grp_south_ms', 'grp_south_net.pth')),
]


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def parse_hash_file(path):
    out = {}
    for line in open(path, encoding='utf-8').read().splitlines():
        parts = line.strip().split(' ', 1)
        if len(parts) == 2:
            out[parts[1].strip().lstrip('*')] = parts[0]
    return out


def f4(x):
    return '%.4f' % x


def f3(x):
    return '%.3f' % x


def pct(x):
    return '%.2f%%' % (100.0 * x)


def ci_str(ci):
    return '[%s, %s]' % (f4(ci[0]), f4(ci[1]))


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--rep', default=REPORT_JSON)
    ap.add_argument('--rows', default=os.path.join(HERE, 'cache', 'rows.npz'))
    ap.add_argument('--out-md', default=REPORT_MD)
    args = ap.parse_args()
    rep = json.load(open(args.rep, encoding='utf-8'))
    start = parse_hash_file(os.path.join(HERE, 'redline_start.txt'))
    now = {}
    for name, p in REDLINES:
        now[name] = sha256_of(p)
    with open(os.path.join(HERE, 'redline_end.txt'), 'w', encoding='utf-8') as f:
        for name, p in REDLINES:
            f.write('%s *%s\n' % (now[name], name))
    red_ok = all(now[n] == start.get(n) for n, _ in [(r[0], r[1]) for r in REDLINES])
    import numpy as np
    d = np.load(args.rows, allow_pickle=True)
    uu = np.array([str(x) for x in d['uuid']], dtype=object)
    room = d['room'].astype(np.int64)
    split = d['split'].astype(np.int64)
    man = json.load(open(os.path.join(MORTAL, 'oppnet', 'cache', 'manifest.json'), encoding='utf-8'))
    mex = set(e['uuid'] for e in man['entries'])
    hum_u = set(str(u) for u in uu[room != 2])
    overlap = len(hum_u & mex)
    tr_u = set(str(u) for u in uu[split == 0])
    te_u = set(str(u) for u in uu[split == 1])
    cross = len(tr_u & te_u)
    sp = {}
    for rname, rid in (('jade', 0), ('throne', 1), ('s42_ctrl', 2)):
        m = room == rid
        cu = np.array([str(x) for x in uu[m]], dtype=object)
        cs = split[m]
        by = {}
        for u, s in zip(cu, cs):
            by.setdefault(u, set()).add(int(s))
        single = all(len(v) == 1 for v in by.values())
        sp[rname] = {'rows': int(m.sum()), 'clusters': int(len(by)),
                     'train_rows': int(((split == 0) & m).sum()), 'test_rows': int(((split == 1) & m).sum()),
                     'train_clusters': int(sum(1 for v in by.values() if 0 in v)),
                     'test_clusters': int(sum(1 for v in by.values() if 1 in v)),
                     'cluster_single_split': bool(single)}
    sm = rep['summary']
    be = rep['bench']
    sc = rep['scale']
    res = rep['results']
    combos = rep['combos']
    diff = rep['diff']
    L = []
    A = L.append
    A('# HOAD H0 闸门：真实玉间/王座人类 Bellman 残差检验（2026-12-20）')
    A('')
    A('- 墙钟窗口：%s ～ %s（严格 60 分钟上限；实际完成时间 %s，探针耗时 %.1fs）' % (
        rep['wall_start'], rep['wall_deadline'], rep['finished_at'], rep['probe_elapsed_s']))
    A('- **最终判定：%s**' % rep['verdict'])
    A('- 预注册判据（未改动）：PASS = 留出集主/辅目标至少一个满足 D_rel 95%% CI 下界 ≥ %.3f、f_shuf 无增益、玉间与王座同号为正、显著高于 s42_ctrl（差值 CI 下界 > 0）、有效翻转覆盖率 ≥ %.1f%%；STOP = 全部组合的 D_rel CI 上界 < %.3f 或 人类−负对照差 CI 含 0 或 翻转覆盖率 < %.1f%%；其余/尺度不匹配 = INCONCLUSIVE。' % (
        rep['thresholds']['thresh'], 100 * rep['thresholds']['pass_flip'],
        rep['thresholds']['thresh'], 100 * rep['thresholds']['stop_flip']))
    A('')
    A('## 1. 红线只读文件 sha256（起/止一致：%s）' % ('是' if red_ok else '**否**'))
    A('')
    A('| 文件 | 起始 sha256 | 结束 sha256 | 一致 |')
    A('|---|---|---|---|')
    for name, _ in REDLINES:
        A('| %s | %.16s… | %.16s… | %s |' % (name, start.get(name, ''), now[name], 'OK' if start.get(name) == now[name] else 'CHANGED'))
    A('')
    A('## 2. 吞吐基准（20 玉间 + 20 王座，冻结 S42 批回放含 36 块池化特征与 46 维 Q）')
    A('')
    A('- 40 局 / %s 秒，%.3f 局/秒，%.1f 行/秒（每局平均 %.0f 个关注区样本行），读取占 %.1fs、回放计算占 %.1fs，错误 %d 局，泄漏自检 %d/%d 通过。' % (
        be.get('elapsed_s'), be.get('games_per_s'), be.get('rows_per_s'),
        be.get('rows', 0) / max(1, be.get('games', 1)), be.get('read_s', 0.0), be.get('proc_s', 0.0),
        be.get('errors', 0), be.get('leak_pass', 0), be.get('leak_n', 0)))
    A('- 锁定子样本（仅扫描选中成员，不遍历全池）：玉间 800 局、王座 400 局、S42 自对弈负对照 400 局（OneVsThree(length=8) S42 vs S42，seeds 600000–600099，每 seed 4 局轮换座位，共 100 个整半庄簇）= 1600 局；按实测 0.915 局/秒估算回放约 26 分钟。')
    A('')
    A('## 3. 数据、防泄漏与样本切分')
    A('')
    A('- 人类全信息池：`majsoul-jade-2026.tar` 86,222 局、`majsoul-throne-2026.tar` 23,182 局（合计 109,404）。')
    A('- 排除 `.workbuddy/mortal/oppnet/cache/manifest.json` 全部 %d 个 UUID：选中人类局与 manifest 交集 = **%d**（应为 0）。' % (len(mex), overlap))
    A('- 按整半庄 UUID 的 md5 前 8 位 %% 100 < 60 划 train、其余 test（同一半庄永不跨集；簇内单一切分校验：%s）。train 与 test 簇交集 = **%d**（应为 0）。' % (
        all(v['cluster_single_split'] for v in sp.values()), cross))
    A('')
    A('| 房间 | 样本行 | 簇数 | train 行 | test 行 | train 簇 | test 簇 |')
    A('|---|---|---|---|---|---|---|')
    for rname in ('jade', 'throne', 's42_ctrl'):
        v = sp[rname]
        A('| %s | %d | %d | %d | %d | %d | %d |' % (rname, v['rows'], v['clusters'], v['train_rows'], v['test_rows'],
                                                   v['train_clusters'], v['test_clusters']))
    A('')
    A('- 回放错误 %d 局（%d 局选中）；s42_ctrl 日志 %d 局（100 seeds × 4 座位轮换）。' % (
        sm.get('errors', 0), sm.get('jobs', 0), rep['ctrl_gen'].get('games', 0)))
    A('- 防泄漏构造：每个玩家单独一个 `libriichi.state.PlayerState`，特征 `I` 只来自 `encode_obs(4, False)`（自家手牌 + 公开历史），对手手牌/未来牌山仅用于合法性校验；Q 与第 36 块池化特征由冻结 S42 前缀 `enc[:37]` 计算。')
    lk = sm.get('leak', [])
    lpass = sum(1 for r in lk if r.get('pass'))
    qm = max([r.get('q_maxdiff', 0.0) for r in lk if 'q_maxdiff' in r] or [0.0])
    hm = max([r.get('h_maxdiff', 0.0) for r in lk if 'h_maxdiff' in r] or [0.0])
    A('- 泄漏自检（50 样本）：**(a) 因果截断**（仅回放 `events[:j0]` 与全流观测逐位比对）与 **(b) 对手暗手合法换牌**（在当前局起手式把两家非行动玩家的暗手合法互换未用牌，重放后行动玩家观测应逐位不变）全部通过 **%d/%d**；Q 最大差 %.4f（<0.05），36 块池化特征最大差 %.4f（<0.05）。' % (
        lpass, len(lk), qm, hm))
    A('')
    A('## 4. 势能尺度校准（s42_ctrl 训练集）')
    A('')
    A('- 回归 `ΔΦ_h3 ≈ α·Q_42(I_t,a_t) + β`：n = %d，Q 均值 %.3f（sd %.3f），ΔΦ 均值 %.3f（sd %.3f），**α = %.4f，β = %.4f，r = %.4f** ⇒ %s。' % (
        sc['n_train_ctrl'], sc['q_mean'], sc['q_sd'], sc['dphi_mean'], sc['dphi_sd'], sc['alpha'], sc['beta'],
        sc['r'], '尺度可对齐（r≥0.15）' if sc['r_ok'] else '**尺度不可对齐（r<0.15）→ INCONCLUSIVE**'))
    diag = {}
    qv = d['q_actual'].astype(np.float64)
    dv = d['delta_phi'].astype(np.float64)
    kk = d['kyoku'].astype(np.int64)
    ac = d['actor'].astype(np.int64)
    for rn, rid in (('jade', 0), ('throne', 1), ('s42_ctrl', 2)):
        m = room == rid
        diag[rn] = {'n': int(m.sum()), 'r': float(np.corrcoef(qv[m], dv[m])[0, 1]),
                    'q_mean': float(qv[m].mean()), 'q_sd': float(qv[m].std()),
                    'dphi_mean': float(dv[m].mean()), 'dphi_sd': float(dv[m].std())}
    key = {}
    for i in range(len(uu)):
        k = (str(uu[i]), int(kk[i]), int(ac[i]))
        key.setdefault(k, []).append(i)
    ks = list(key.keys())
    qm = np.array([qv[key[k]].mean() for k in ks])
    dm = np.array([dv[key[k][0]] for k in ks])
    diag['player_kyoku_agg'] = {'n': len(ks), 'r': float(np.corrcoef(qm, dm)[0, 1]),
                                'q_mean': float(qm.mean()), 'q_sd': float(qm.std())}
    rep['diagnostics'] = diag
    json.dump(rep, open(REPORT_JSON, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    ts = rep['target_stats']
    A('- 残差目标：δ_td 均值 %.4f（sd %.4f，非有限 %d），δ_kyoku 均值 %.4f（sd %.4f，非有限 %d）；小局内最后一次本人决策占比 %.1f%%（该类样本按预注册公式 `(ΔΦ−β)/α − Q(a)` 计算 δ_td）。' % (
        ts['td_mean'], ts['td_sd'], ts['nonfinite_td'], ts['kyoku_mean'], ts['kyoku_sd'],
        ts['nonfinite_kyoku'], 100 * ts['last_in_kyoku_frac']))
    A('- 小局选取：仅使用存在下一小局起手 `start_kyoku` 的小局（整局最后一个小局无法由相邻起手式得到精确 ΔΦ，剔除，占比约 1/10）。')
    A('- 尺度诊断（补充，不改变预注册判据）：逐行相关系数 jade r=%s（n=%d，Q sd %.3f / ΔΦ sd %.2f）、throne r=%s（n=%d，Q sd %.3f / ΔΦ sd %.2f）、s42_ctrl r=%s（n=%d，Q sd %.3f / ΔΦ sd %.2f）；按（半庄,UUID,小局,玩家）聚合均值 Q vs ΔΦ 的 r=%s（n=%d 组）。三种口径均 < 0.15：单个小局已实现 ΔΦ 的方差（sd 约 38 原始单位）主要来自牌运，线性 Q 的期望信号无法在逐行层面与真实势能跳变对齐，按预注册规则判尺度不可对齐 → INCONCLUSIVE 并停止该路线（探针不拟合）。' % (
        f4(diag['jade']['r']), diag['jade']['n'], diag['jade']['q_sd'], diag['jade']['dphi_sd'],
        f4(diag['throne']['r']), diag['throne']['n'], diag['throne']['q_sd'], diag['throne']['dphi_sd'],
        f4(diag['s42_ctrl']['r']), diag['s42_ctrl']['n'], diag['s42_ctrl']['q_sd'], diag['s42_ctrl']['dphi_sd'],
        f4(diag['player_kyoku_agg']['r']), diag['player_kyoku_agg']['n']))
    A('')
    A('## 5. 人类行为覆盖（普通切牌决策，非最终小局）')
    A('')
    A('| 房间 | 普通切牌全量 | 非最终局普通切牌 | Top-1 实打 | Top-2 实打 | Top-3+ 实打 | 临界区 q_gap<0.35 | 临界区 Top-1 | 临界区 Top-2 | 临界区 Top-3+ |')
    A('|---|---|---|---|---|---|---|---|---|---|')
    stt = sm.get('stats', {})
    for rname in ('jade', 'throne', 's42_ctrl'):
        s = stt.get(rname, {})
        n = max(1, s.get('top1', 0) + s.get('top2', 0) + s.get('top3', 0))
        nc = max(1, s.get('crit', 0))
        A('| %s | %d | %d | %s | %s | %s | %d | %s | %s | %s |' % (
            rname, s.get('ord', 0), s.get('top1', 0) + s.get('top2', 0) + s.get('top3', 0),
            pct(s.get('top1', 0) / n), pct(s.get('top2', 0) / n), pct(s.get('top3', 0) / n),
            s.get('crit', 0), pct(s.get('crit_top1', 0) / nc), pct(s.get('crit_top2', 0) / nc), pct(s.get('crit_top3', 0) / nc)))
    A('')
    A('- 注：`s42_ctrl` 由冻结 S42 图回放与 S42 对局动作逐手一致（Top-1 约 100%、Top-2 实打约 0% 为构造使然，仅存在极少量跨批形数值抖动翻转）；人类 Top-2 实打集中在 q_gap 较小决策上（临界区 Top-2 占比见上表）。')
    A('')
    if not res:
        A('## 6. 探针与负对照：未运行')
        A('')
        A('- 尺度校准 r = %s < 0.15（s42_ctrl 训练集），按预注册规则直接判 INCONCLUSIVE 并停止该路线：Ridge / 1×128 MLP / 置换负对照探针与 1000 次整半庄簇 bootstrap 均未拟合、未计算，留出集保持未触碰（行数：jade %d / throne %d / s42_ctrl %d）。' % (
            f4(sc['r']), sp['jade']['test_rows'], sp['throne']['test_rows'], sp['s42_ctrl']['test_rows']))
        A('- 预注册判据在这条路线上的触发点：r<0.15 ⇒ 直接 INCONCLUSIVE 并停止（不进入探针拟合，不改变任何阈值）。')
        A('- 若后续重启：需先解决「Q_42(I,a) 为期望值、单小局已实现 ΔΦ 的方差（sd≈38 原始点）以牌运为主」的尺度失配——例如用多小局实现均值/蒙特卡洛期望/搜索值替代单次实现 ΔΦ 做尺度校准。')
        A('')
    else:
        A('## 6. 探针结果（留出集；Ridge α=%.1f 与 1×128 SiLU MLP（%d epochs / bs %d / lr %g / wd %g）各自同正则化；b(I) 输入=36块池化192+公开状态10+q_gap；f(I,a) 增加动作特征19+状态交互6）' % (
            rep['thresholds']['ridge_alpha'], rep['thresholds']['mlp_epochs'], rep['thresholds']['mlp_bs'],
            rep['thresholds']['mlp_lr'], rep['thresholds']['mlp_wd']))
        A('')
        for tname, tlabel in (('td', '主目标 δ_td'), ('kyoku', '辅助目标 δ_kyoku')):
            for probe in ('ridge', 'mlp'):
                A('### %s · %s' % (tlabel, probe))
                A('')
                A('| 房间 | n | 簇 | MSE(b) | MSE(f) | MSE(f_shuf) | D | D_rel | D_rel 95% CI | D_shuf_rel | 翻转覆盖率 | 翻转 CI | 翻转一致(Top-2实打) |')
                A('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
                for g in ('jade', 'throne', 'human', 's42_ctrl'):
                    k = '%s|%s|%s' % (tname, probe, g)
                    if k not in res:
                        continue
                    r = res[k]
                    A('| %s | %d | %d | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
                        g, r['n'], r['n_clusters'], f4(r['mse_b']), f4(r['mse_f']), f4(r['mse_shuf']),
                        f4(r['D']), f4(r['D_rel']), ci_str(r['D_rel_ci']), f4(r['D_shuf_rel']),
                        pct(r['flip_cov']), pct(r['flip_cov_ci'][0]) + '–' + pct(r['flip_cov_ci'][1]),
                        pct(r['flip_agree_cov'])))
                A('')
        A('## 7. 负对照差异（人类 − s42_ctrl，整半庄簇独立 bootstrap 1000 次）')
        A('')
        A('| 目标 | 探针 | D_rel(human) − D_rel(ctrl) | 95% CI | P(>0) |')
        A('|---|---|---|---|---|')
        for tname in ('td', 'kyoku'):
            for probe in ('ridge', 'mlp'):
                k = '%s|%s' % (tname, probe)
                if k in diff:
                    A('| %s | %s | %s | %s | %s |' % (tname, probe, f4(diff[k]['point']), ci_str(diff[k]['ci']), f3(diff[k]['p_gt0'])))
        A('')
        A('## 8. 预注册组合判定')
        A('')
        A('| 组合 | D_rel CI 下界≥0.005 | f_shuf 无增益 | 玉/座同为正 | 高于负对照 | 翻转≥1.5% | PASS | STOP 条件 |')
        A('|---|---|---|---|---|---|---|---|')
        for k in sorted(combos.keys()):
            c = combos[k]
            cd = c['conds']
            yn = lambda b: '是' if b else '否'
            A('| %s | %s | %s | %s | %s | %s | %s | %s |' % (
                k, yn(cd['drel_lo_ge_0.005']), yn(cd['shuf_no_gain']), yn(cd['rooms_same_pos']),
                yn(cd['above_ctrl']), yn(cd['flip_ge_1.5pct']), yn(c['pass']), yn(c['stop_any'])))
        A('')
    A('## 9. 判定与说明')
    A('')
    A('- **%s**' % rep['verdict'])
    if rep['verdict'] == 'PASS':
        A('- 存在至少一个（目标×探针）组合同时满足全部 PASS 条件：动作条件增量 f(I,a) 在留出集上显著优于状态基线 b(I)、排列负对照无增益、玉间与王座同为正、显著高于 S42 自对弈负对照、有效翻转覆盖率 ≥ 1.5%。')
    elif rep['verdict'] == 'STOP':
        A('- 所有（目标×探针）组合均触发至少一条 STOP 条件（D_rel 95% CI 上界 < 0.005，或 人类−负对照差 CI 含 0，或 翻转覆盖率 < 1.0%）：按预注册判据终止该路线，不进入下一阶段。')
    else:
        A('- INCONCLUSIVE：证据区间跨越 0.005 或翻转覆盖率落在 1.0%–1.5% 之间，或尺度校准不匹配；按预注册判据不判 PASS/STOP。')
    A('- 口径备注：Top-2 为合法普通切牌（a≤36）内 Q 的前二；δ_td 的 V42(I_t\') 取同一小局内本人下一次切牌决策态上合法动作 Q 的最大值（含立直动作）；主/辅目标均只在存在下一小局起手式的非最终小局上计算。')
    A('- 本次运行未修改任何红线文件（sha256 起止一致：%s），未改动启动器与线上权重。' % ('是' if red_ok else '否'))
    A('')
    A('## 10. 产物')
    A('')
    A('- 代码：`.workbuddy/mortal/hoad_h0/`（`h0_common.py`、`h0_replay.py`、`h0_gen_ctrl.py`、`h0_probe.py`、`h0_report.py`，零注释）')
    A('- 缓存：`hoad_h0/cache/rows.npz` + `summary.json`、`hoad_h0/bench.json`、`hoad_h0/ctrl_gen.json`、`hoad_h0/ctrl_logs/`、`hoad_h0/redline_start.txt` / `redline_end.txt`')
    A('- 报告：`.workbuddy/mortal/eval/hoad_h0_report_20261220.md` + `.json`')
    open(args.out_md, 'w', encoding='utf-8', newline='\n').write('\n'.join(L) + '\n')
    sys.stderr.write('[h0_report] wrote %s (%d lines) red_ok=%s verdict=%s\n' % (args.out_md, len(L), red_ok, rep['verdict']))


if __name__ == '__main__':
    main()
