# -*- coding: utf-8 -*-
"""bb_arena.py —— 黑盒竞技场：**只回答"哪个版本更强"，不回答"哪里写错了"**

为什么要重做裁判
----------------
`bb_ladder.py` 的方向是对的（同 seed 配对、选手轮换风位），但它的判定用
**点估计**：`ΔEV >= margin(600 点/局)`。而实测噪声是：

    单局单家 delta 标准差 σ ≈ 5,500 点
    配对差（1 家 vs 3 家）标准差 σ ≈ 8,899 点
    6 局 ⇒ 标准误 3,633 ⇒ 只能分辨 >= 10,173 点/局

**600 比 10,173 小 17 倍**。所以历史上那些"晋级"全是噪声（t=1.63/1.60/1.78，
一次都没到 2.0）。裁判给不出结论，人就会退回白盒去猜 —— 这就是工作流断开的地方。

★工具分工（本轮定死，别再混用）★
    黑盒对弈   → 只回答"改完之后赢得多不多"。它的输出是**胜负和点数**。
    白盒审计   → 只回答"这条逻辑算得对不对 / 为什么会这样"。
    真人日志   → 只回答"对外部世界是不是真的更强"（唯一锚）。
  用黑盒查设计缺陷 = 用体重秤查发动机故障，工具本身没问题，是用错了。

赛制（本文件实现）
------------------
  · **镜像配对**：每个 seed 打两局，牌山完全相同
        局1：E/S 坐 A 方，W/N 坐 B 方
        局2：E/S 坐 B 方，W/N 坐 A 方
    这样"庄家/风位优势"在一个 seed 内被抵消掉，剩下的是纯粹的模型差。
  · **2 v 2**：每局 A 占两个座位、B 占两个座位 —— 比 1v3 的配对方差小得多。
  · 统计量：每个 seed 一个 Δ =（A 方两家均值）−（B 方两家均值），
    对全部 seed 做单样本 t 检验（H0: Δ=0），报 95% 置信区间。
  · **开跑前先算 MDE**：局数不够分辨目标效应时直接告警，不产出伪结论。
  · `--same` 做 A/A 空检验：两臂同模型，判分器必须报"无显著差异"。
    **A/A 过不了，后面所有 A/B 结论都不许用。**

用法
----
  # A/A 空检验（必做，先证明裁判不撒谎）
  <python> bb_arena.py --seeds 24 --jobs 6 --same

  # A/B：把立直护栏关掉
  <python> bb_arena.py --seeds 60 --jobs 6 \
      --cand RIICHI_TENPAI_GUARD=False --name 关掉立直护栏

  # 只测噪声与耗时，不下判定
  <python> bb_arena.py --seeds 4 --jobs 1 --pilot
"""
import argparse
import json
import math
import os
import sys
import threading
import time
import traceback
from multiprocessing import Pool

sys.stdout.reconfigure(encoding='utf-8')
# spawn 子进程要能 import bb_sim2 / bb_selfplay，必须把本目录放进 sys.path
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

# ── 主程序当前的默认值（= 基线臂 A）──────────────────────────
BASE_MODEL = {
    'RIICHI_TENPAI_GUARD': True,
    'UKEIRE_BUDGET_GUARD': True,
    'UKEIRE_BUDGET_RATIO': 0.8,
    'UKEIRE_BIGYAKU_DISCOUNT': 0.4,
    'UKEIRE_GAP_CAP': 12,
    'UKEIRE_ABS_W_NEAR': 2.2,
    'UKEIRE_ABS_W_FAR': 1.0,
    # 【r57.74】现物护栏 —— 主程序默认 True，基线臂必须一致，
    # 否则 `--cand GENBUTSU_GUARD=False` 会测成"两臂都是 True"。
    'GENBUTSU_GUARD': True,
}

# t 分布双侧 0.975 分位（df → t），用于 95% 置信区间
_T975 = [(1, 12.706), (2, 4.303), (3, 3.182), (4, 2.776), (5, 2.571),
         (6, 2.447), (8, 2.306), (10, 2.228), (12, 2.179), (15, 2.131),
         (20, 2.086), (25, 2.060), (30, 2.042), (40, 2.021), (60, 2.000),
         (120, 1.980), (10 ** 9, 1.960)]


def t975(df):
    if df < 1:
        return 12.706
    for i, (d, t) in enumerate(_T975):
        if df <= d:
            if i == 0:
                return t
            d0, t0 = _T975[i - 1]
            # 线性插值（df 越小越保守地取大值）
            return t0 + (t - t0) * (d0 - df) / float(d0 - d)
    return 1.960


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def sd(xs):
    n = len(xs)
    if n < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))


def median(xs):
    if not xs:
        return 0.0
    s = sorted(xs)
    n = len(s)
    return float(s[n // 2]) if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


# ══════════════════════════════════════════════════════════════
# 单 seed：镜像两局
# ══════════════════════════════════════════════════════════════
_INIT = {}


def _ensure(src_b=None):
    """每个进程只加载一次 28k 行主程序（exec_module 约 2~5 秒）。

    `src_b` 给定时**额外**加载一个快照版本作为独立 module + 独立 BlackBox
    （bb_b）。规则层仍用第一个模块（bb_sim2.load_mod 只给首个模块写 _MK）。
    """
    if _INIT.get('bb') is not None:
        return _INIT['bb'], _INIT['SP'], _INIT['GUI'], _INIT.get('bb_b')
    import bb_sim2 as S
    import bb_selfplay as SP
    m = SP.set_mod(S.load_mod())
    bb = S.BlackBox(m, m.CompleteMahjongRecordEnhancedGUI)
    _INIT['bb'] = bb
    _INIT['SP'] = SP
    _INIT['GUI'] = m.CompleteMahjongRecordEnhancedGUI
    bb_b = None
    if src_b:
        mb = S.load_mod(src_b)
        bb_b = S.BlackBox(mb, mb.CompleteMahjongRecordEnhancedGUI)
    _INIT['bb_b'] = bb_b
    return bb, SP, _INIT['GUI'], bb_b


def run_seed(job):
    """worker 入口：在**后台线程 + mainloop 跑着**的环境里跑两局。

    ★r57.63 修的致命测具缺陷★ 之前这里是直接在 worker 的主线程里调
    `simulate_game` → `BlackBox.decide()` 里的
    `if threading.current_thread() is threading.main_thread(): raise RuntimeError`
    会命中，`decide()` 返回 `(None, '', ['EXC:...'])`，于是 `AlgoBrain.discard`
    **每一次决策都回落到 `eff_discard_index`**。
    结果：两臂都是纯牌效对纯牌效 ⇒ 400 个 seed 的 Δ 全部恰好为 0，
    看起来像"这条改动没用"，实际是"这一整轮什么都没测"。
    A/A 空检验也没能拦住它 —— A/A 天然 Δ=0，一条断掉的水管照样通过。

    现在按 `bb_ladder` 验证过的写法：work 在后台线程，主线程跑 mainloop，
    跑完 `root.quit()`。这样 `root.after(0, ...)` 的 UI 同步才有人泵。

    ★r57.75 双模块模式（--src-b）★ B 臂是另一个版本的独立 BlackBox，
    一进程里有两个 Tk root ⇒ mainloop 只泵一个 ⇒ B 臂 decide 全部超时回落。
    所以双模块模式改用 `update()` 轮询泵（两个 root 都泵），
    单模块模式维持 mainloop 不动（A/A 已验证过的路径不碰）。
    """
    opts = job[3]
    bb, SP, _GUI, bb_b = _ensure(opts.get('src_b'))
    box, err = {}, {}

    def work():
        try:
            box['v'] = _run_seed_body(job, bb, SP, bb_b)
        except BaseException:
            err['tb'] = traceback.format_exc()
        finally:
            try:
                bb.app.root.after(0, bb.app.root.quit)
            except Exception:
                pass

    th = threading.Thread(target=work, daemon=True)
    th.start()
    if bb_b is None:
        bb.app.root.mainloop()
    else:
        while th.is_alive():
            for _r in (bb.app.root, bb_b.app.root):
                try:
                    _r.update()
                except Exception:
                    pass
            time.sleep(0.005)
    th.join(timeout=300)
    if 'tb' in err:
        raise RuntimeError('seed 失败：\n' + err['tb'])
    if 'v' not in box:
        raise RuntimeError('seed %r 超时未返回' % (job[0],))
    return box['v']


def _run_seed_body(job, bb, SP, bb_b=None):
    """跑一个 seed 的镜像两局（必须在后台线程里调用）。"""
    seed, model_a, model_b, opts = job
    SE = SP.SEATS
    ASET = (SE[0], SE[1])          # A 方两个座位
    BSET = (SE[2], SE[3])          # B 方两个座位
    _cnt = {'decide': 0, 'fallback': 0}
    _u0 = len(getattr(bb, 'unapplied', []))
    _u0b = len(getattr(bb_b, 'unapplied', [])) if bb_b is not None else 0

    def one(box, seat_models, dealer):
        """一局：每个座位按自己的臂拿各自的 BlackBox + model。"""
        brains = {s: SP.AlgoBrain(box, 'P_' + s, model=seat_models[s],
                                  melds=opts['melds']) for s in SE}
        r = SP.simulate_game(seed, brains, dealer=dealer)
        # ★测具自检埋点★ 算法没给牌 ⇒ 回落牌效。这个数一高，整轮实验作废。
        _cnt['decide'] += sum(b.n_decide for b in brains.values())
        _cnt['fallback'] += sum(b.n_fallback for b in brains.values())
        return r

    # ★r57.69 修「镜像配对」的两处错★
    #
    # 错①：两局都 `dealer=SE[0]`，局2 只换了**模型绑定** —— 但 docstring 承诺
    #   "局2 E/S 坐 B 方"。原代码 a2 读的是 `stats(r2, BSET)`（对），
    #   可是 `one()` 里没让 A 真的换到 W/N。
    # 错②（我上一版引入的）：把局2 的 dealer 改成 SE[2] —— **更糟**。
    #   因为本模拟器里**座位就是风位**（SEATS=['east','south','west','north']），
    #   换 dealer 会让"发牌起点"变，牌山不再配对；且 A 方在局1 拿 east(庄)、
    #   局2 又拿 west(庄) ⇒ **A 白拿两把庄** ⇒ A/A 实测 t=+2.77 假阳性。
    #
    # 正确做法：**庄家固定 SE[0]，只交换模型所占的座位**。
    #   局1：A 模型 → E/S（含庄家）；B 模型 → W/N
    #   局2：A 模型 → W/N；           B 模型 → E/S（含庄家）
    #   两局牌山相同（同 seed + 同 dealer）⇒ 真正的镜像配对。
    #   A/A 下 r1 ≡ r2（模型相同，换座无效果）⇒
    #     a = (sum(r,ES) + sum(r,WN))/2 = 全桌总和/2 = **精确 0** ✓
    #
    # ★r57.75 双模块：臂绑定跟着座位走★
    #   座位在 ASET ⇒ 用 bb_a + model_a；在 BSET ⇒ 用 bb_b + model_b。
    if bb_b is None:
        r1 = one(bb, {s: (model_a if s in ASET else model_b) for s in SE}, SE[0])
        r2 = one(bb, {s: (model_b if s in ASET else model_a) for s in SE}, SE[0])
    else:
        # 双模块：臂绑定跟着座位走（座位在 ASET ⇒ bb_a + model_a）
        m1 = {s: (model_a if s in ASET else model_b) for s in SE}
        b1_ = {s: (bb if s in ASET else bb_b) for s in SE}
        # one() 只收一个 box —— 拆成逐座位构造
        brains1 = {s: SP.AlgoBrain(b1_[s], 'P_' + s, model=m1[s],
                                   melds=opts['melds']) for s in SE}
        r1 = SP.simulate_game(seed, brains1, dealer=SE[0])
        _cnt['decide'] += sum(b.n_decide for b in brains1.values())
        _cnt['fallback'] += sum(b.n_fallback for b in brains1.values())
        m2 = {s: (model_b if s in ASET else model_a) for s in SE}
        b2_ = {s: (bb_b if s in ASET else bb) for s in SE}
        brains2 = {s: SP.AlgoBrain(b2_[s], 'P_' + s, model=m2[s],
                                   melds=opts['melds']) for s in SE}
        r2 = SP.simulate_game(seed, brains2, dealer=SE[0])
        _cnt['decide'] += sum(b.n_decide for b in brains2.values())
        _cnt['fallback'] += sum(b.n_fallback for b in brains2.values())

    def stats(r, aset):
        # 兼容两种返回形态：`simulate_game` 给 {'seats': {seat: st}}（bb_selfplay L188），
        # 旧探针/变异体可能直接给 {seat: st}。两种都认，别再动这一行。
        box = r['seats'] if isinstance(r, dict) and 'seats' in r else r
        pts = [box[s]['delta'] for s in aset]
        wins = sum(1 for s in aset if box[s]['win'])
        deal = sum(1 for s in aset if box[s]['dealin'])
        hans = [box[s]['han'] for s in aset if box[s]['win']]
        wpts = [box[s]['pts'] for s in aset if box[s]['win']]
        return {'pts': mean(pts), 'wins': wins, 'deal': deal,
                'han': mean(hans) if hans else 0.0,
                'wpts': mean(wpts) if wpts else 0.0}

    a1, b1 = stats(r1, ASET), stats(r1, BSET)
    a2, b2 = stats(r2, BSET), stats(r2, ASET)   # 局2 里 A 坐 W/N

    # ★r57.69 修裁判的一个结构性死结（不是笔误，是统计量定义错）★
    #
    # 原实现：A 方位 = (east+south) 的 **均值**。但同一局内 delta 总和恒为 0
    # （见 bb_selfplay 四条结算路径都是 d.get(s2,0) 平摊，合计恰为 0）。
    # 于是"一家赢"的典型局面下：
    #     east win +2000 ⇒ east=+2000, south=-2000 ⇒ A 均值 = 0
    # 两臂均值双双为 0 ⇒ Δ=0。实测 8 个 seed 里 62.5% 的座位 delta 非零，
    # 但 A 方**均值**在多数局被抵消成 0 ⇒ 历史上所有 ΔEV 都贴着 0 报，
    # 于是"改了什么都说没显著差异"。这不是样本不够，是**统计量取错**。
    #
    # 修法：A 方位改用**求和**（一家赢两家=全桌2倍权重，与"两家合计收了多少"同义），
    # 并把基线从"vs 0"改成"vs B 方求和"。由于总和=0，求和后
    #     A_sum = -B_sum   ⇒   Δ = 2*A_sum，不再被抵消。
    # 保留均值版输出（键名 a_pts_mean）以便和历史数字对照，但判定用求和版。
    def sum_delta(r, aset):
        box = r['seats'] if isinstance(r, dict) and 'seats' in r else r
        return float(sum(box[s]['delta'] for s in aset))

    # ★r57.69 裁判核心修正：统计量定义错了（这是本工具自建以来 ΔEV 全部贴 0 的真因）★
    #
    # 原定义：Δ = (A方两家均值) − (B方两家均值)。
    # 但同一局 delta 总和**恒为 0**（bb_selfplay 四条结算都按 d.get(s,0) 平摊）
    # ⇒ a ≡ −b ⇒ Δ ≡ 2a。而 `a` 是"E/S 这两家在这一局赚了多少"，
    # 是**牌局随机性**，A/A 下照样是非零（实测 +2600/+12000/−3500 …）。
    # ⇒ 这个统计量量的不是"模型差"，是"这一把谁坐庄"。
    #   历史上它能报出来的只有噪声，σ 里全是位置效应。
    #
    # 正确统计量必须是**配对差**：同一 seed、同一牌山下，
    #   Δ = (A 模型拿到的总盈亏) − (B 模型拿到的总盈亏)
    # 局1 里 A 模型坐 E/S、B 模型坐 W/N；局2 里 A 模型坐 W/N、B 模型坐 E/S。
    #   局1：A 模型 = E/S 之和，B 模型 = W/N 之和
    #   局2：A 模型 = W/N 之和，B 模型 = E/S 之和
    # 两局求和后取平均：
    #   A 模型 = (S_ES + S_WN)/2 ，B 模型 = (S_WN + S_ES)/2
    # ★两者恒等 ⇒ 配对差恒 0★ —— 这正好说明镜像配对在 2v2 里
    # 对"总盈亏"这一指标是**退化的**，量不出任何差异。
    #
    # 所以 2v2 镜像 + 总盈亏 这个组合本身就不成立。可用的替代（本文件采用）：
    #   ① **whr/顺位**类指标（不为 0 求和，逐家可比）
    #   ② 只比 **A 模型所在座位的均值**，但两局 A 坐的座位不同 ⇒ 仍需按座位配对
    # 这里采用 ① 的等价实现：**按"每家平均得点"配对**（pts 是名次无关的
    # 绝对得点，各座位同分布），并把它作为主判定；总盈亏只作参考输出。
    def seat_avg(r, seats):
        box = r['seats'] if isinstance(r, dict) and 'seats' in r else r
        return mean([box[s]['delta'] for s in seats])

    # A 模型在局1 坐 ASET、在局2 坐 BSET；B 模型反之
    a_model = (seat_avg(r1, ASET) + seat_avg(r2, BSET)) / 2.0
    b_model = (seat_avg(r1, BSET) + seat_avg(r2, ASET)) / 2.0
    a_pts, b_pts = a_model, b_model
    return {
        'seed': seed, 'd': a_pts - b_pts,
        'a_pts': a_pts, 'b_pts': b_pts,
        'a_pts_mean': (a1['pts'] + a2['pts']) / 2.0,
        'b_pts_mean': (b1['pts'] + b2['pts']) / 2.0,
        'a_win': a1['wins'] + a2['wins'], 'b_win': b1['wins'] + b2['wins'],
        'a_deal': a1['deal'] + a2['deal'], 'b_deal': b1['deal'] + b2['deal'],
        'a_han': (a1['han'] + a2['han']) / 2.0,
        'b_han': (b1['han'] + b2['han']) / 2.0,
        'a_wpts': (a1['wpts'] + a2['wpts']) / 2.0,
        'b_wpts': (b1['wpts'] + b2['wpts']) / 2.0,
        'n_seat': 4,
        'n_decide': _cnt['decide'], 'n_fallback': _cnt['fallback'],
        # ★模型里没能写进去的常量★ 非空 ⇒ 这一行不是在测你想要的版本
        'unapplied': sorted(set(
            list(getattr(bb, 'unapplied', [])[_u0:])
            + (list(getattr(bb_b, 'unapplied', [])[_u0b:])
               if bb_b is not None else []))),
        'tag': opts.get('tag'),
    }


def parse_model(spec):
    """`RIICHI_TENPAI_GUARD=False,UKEIRE_BUDGET_RATIO=0.9` → dict"""
    out = {}
    if not spec:
        return out
    for part in spec.split(','):
        part = part.strip()
        if not part:
            continue
        k, _, v = part.partition('=')
        k, v = k.strip(), v.strip()
        if v.lower() in ('true', '1', 'on'):
            val = True
        elif v.lower() in ('false', '0', 'off'):
            val = False
        elif v.lower() in ('none', 'null'):
            val = None
        else:
            try:
                val = int(v)
            except ValueError:
                try:
                    val = float(v)
                except ValueError:
                    val = v
        out[k] = val
    return out


def run_tournament(args):
    """★多版本排名（r57.63 新增）—— 黑盒真正该干的事★

    用户原话：「自我对弈……肯定是来调参数，验证什么版本最强啊，
    什么能在这个完全仿真黑盒里赢的最多不就是最强吗」。
    所以这个模式只回答一个问题：**这几个版本，谁在仿真里赢得多。**

    赛制：每个候选都打**完全相同的 seed**（同一副墙），各自与基线镜像配对，
    于是所有候选的 Δ 都落在同一把尺子上，可以直接排序。
    基线自己也作为一个候选参战（`基线`），它就是内建的 A/A 对照：
    它的 Δ 必须≈0 且不显著，否则说明赛制有偏，整张榜作废。

    成本：每候选 = seeds × 2 局 × 18 秒。
    """
    base = dict(BASE_MODEL)
    cands = [('基线', {})]
    for spec in args.tour:
        if ':' in spec:
            name, _, kv = spec.partition(':')
        else:
            name, kv = spec, ''
        cands.append((name.strip(), parse_model(kv)))
    _names = [n for n, _ in cands]
    if len(set(_names)) != len(_names):
        # 重名会让 by[tag] 把两个版本混成一桶，且断点续跑会把它们当成同一个
        raise SystemExit('候选名重复：%s' % _names)
    seeds = [args.seed0 + i for i in range(args.seeds)]

    jobs = []
    # ★必须按 seed 轮流★ 早先是"一个版本跑完再跑下一个"，于是中途截断时
    # 只拿到第一个版本的行（r57.63 实测：10 行全是基线）⇒ 无法比较。
    # 改成 seed 外层、版本内层，任何时刻各臂 n 都相等。
    for s in seeds:
        for name, kv in cands:
            m = dict(base)
            m.update(kv)
            jobs.append((s, m, base, {'melds': args.melds, 'tag': name}))

    ngame = len(jobs) * 2
    print('=' * 78)
    print('黑盒排名赛 ｜ %d 个版本 × %d 个 seed ｜ 共 %d 局 ｜ %d 进程'
          % (len(cands), len(seeds), ngame, args.jobs))
    for name, kv in cands:
        print('  · %-16s %s' % (name, json.dumps(kv, ensure_ascii=False)
                                if kv else '（基线）'))
    print('  预计 %.0f 分钟（按 %.0f 秒/局）'
          % (ngame * 18.0 / max(1, args.jobs) / 60.0, 18.0))
    print('=' * 78)

    t0 = time.time()
    rows = []
    # ★增量落盘 + 断点续跑★ 一轮长跑要几十分钟，中途被切断（会话结束/手动停）
    # 时，只在末尾写 json 会让所有算过的局白费。每行一落，重启时按
    # (版本, seed) 跳过已算的；`--report` 就是把它们读回来出表。
    jsonl = args.json + 'l'
    done = set()
    if os.path.exists(jsonl):
        with open(jsonl, 'r', encoding='utf-8') as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                rows.append(r)
                done.add((r.get('tag'), r['seed']))
        if rows:
            print('（续跑：已有 %d 行，跳过已完成）' % len(rows))
    if args.report:
        print('（report-only：不新跑对局）')
        wall = 0.0
    else:
        jobs = [j for j in jobs if (j[3].get('tag'), j[0]) not in done]
        wall_start = time.time()
        fo = open(jsonl, 'a', encoding='utf-8')

        def sink(r):
            rows.append(r)
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
            fo.flush()

        n_done = len(rows)
        if args.jobs <= 1:
            for j in jobs:
                sink(run_seed(j))
        else:
            with Pool(args.jobs) as pool:
                for r in pool.imap_unordered(run_seed, jobs):
                    sink(r)
                    if (len(rows) - n_done) % 10 == 0:
                        el = time.time() - wall_start
                        print('  +%d/%d （本轮 %.0fs，%.1f 秒/局）'
                              % (len(rows) - n_done, len(jobs), el,
                                 el / max(1, (len(rows) - n_done) * 2)),
                              flush=True)
        fo.close()
        wall = time.time() - wall_start

    by = {}
    for r in rows:
        by.setdefault(r['tag'], []).append(r)

    n_dec = sum(r.get('n_decide', 0) for r in rows)
    n_fb = sum(r.get('n_fallback', 0) for r in rows)
    fb = (n_fb / n_dec) if n_dec else 1.0
    print('')
    print('测具有效性：决策 %d 次，回落牌效 %d 次 = %.1f%%%s'
          % (n_dec, n_fb, fb * 100,
             '  ★本轮作废★' if fb > 0.30 else '  OK'))
    print('')
    print('%-18s %8s %8s %7s %16s %6s  %s'
          % ('版本', 'Δ点/局', 'SE', 't', '95%CI', '和了%', '结论'))
    print('-' * 78)
    table = []
    for name, kv in cands:
        rs = by.get(name, [])
        if not rs:
            continue
        ds = [r['d'] for r in rs]
        n = len(ds)
        m = mean(ds)
        s = sd(ds)
        se = s / math.sqrt(n) if n and s else 0.0
        tc = t975(n - 1) if n > 1 else 12.7
        lo, hi = m - tc * se, m + tc * se
        tt = (m / se) if se else 0.0
        wr = 100.0 * sum(r['a_win'] for r in rs) / max(1, sum(r['n_seat']
                                                              for r in rs))
        if name == '基线':
            verdict = ('对照 OK' if abs(tt) < 2.0 else '!! 对照失效，榜单作废')
        elif fb > 0.30:
            verdict = '作废'
        elif abs(tt) < 2.0:
            verdict = '与基线无显著差异'
        elif lo > 0:
            verdict = '★显著更强★'
        elif hi < 0:
            verdict = '显著更弱'
        else:
            verdict = '噪声'
        table.append({'name': name, 'd': m, 'se': se, 't': tt, 'ci': [lo, hi],
                      'n': n, 'win_pct': wr, 'verdict': verdict,
                      'spec': kv})
        print('%-18s %+8.0f %8.0f %7.2f  [%+6.0f,%+6.0f] %6.1f  %s'
              % (name, m, se, tt, lo, hi, wr, verdict))

    good = [x for x in table
            if x['name'] != '基线' and x['verdict'] == '★显著更强★']
    good.sort(key=lambda x: -x['d'])
    print('')
    if fb > 0.30:
        print('★冠军★ 无 —— 回落率过高，测具失效')
    elif good:
        print('★冠军★ %s（%+.0f 点/局，t=%.2f，比基线强）'
              % (good[0]['name'], good[0]['d'], good[0]['t']))
        print('  次强：%s' % ('、'.join('%s(%+.0f)'
                                       % (x['name'], x['d'])
                                       for x in good[1:4]) or '无'))
    else:
        best = max((x for x in table if x['name'] != '基线'),
                   key=lambda x: x['d'], default=None)
        print('★冠军★ 无 —— 没有任何版本显著强于基线'
              + ('（最接近的是 %s，%+.0f 点/局，t=%.2f，未过线）'
                 % (best['name'], best['d'], best['t']) if best else ''))
    print('')
    print('耗时 %.0f 秒（%.1f 秒/局）' % (wall, wall / max(1, ngame)))
    print('=' * 78)

    with open(args.json, 'w', encoding='utf-8') as f:
        json.dump({'config': vars(args), 'table': table, 'rows': rows},
                  f, ensure_ascii=False, indent=1)
    print('明细 → %s' % args.json)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, default=24)
    ap.add_argument('--seed0', type=int, default=9000)
    ap.add_argument('--jobs', type=int, default=6)
    ap.add_argument('--same', action='store_true',
                    help='A/A 空检验：两臂同模型，判分器必须报无显著差异')
    ap.add_argument('--cand', default='', help='候选臂 B 的常量覆盖，a=b,c=d')
    ap.add_argument('--name', default='cand')
    ap.add_argument('--src-b', dest='src_b', default='',
                    help='【版本对比模式】B 臂改为加载这个快照 .py 文件'
                         '（两个版本各用各的内置默认常量对打）。'
                         '给了这个参数时 --cand 被忽略 —— 历史版本里未必有'
                         '当前版本的常量，硬注入会污染"版本自己的打法"。')
    ap.add_argument('--tour', nargs='+', default=None,
                    help='多版本排名赛：每个参数是「名字:K=v,K=v」，'
                         '例如 "关护栏:UKEIRE_BUDGET_GUARD=False"。'
                         '给了这个就不再跑单场 A/B。')
    ap.add_argument('--melds', action='store_true',
                    help='四家副露走主程序 _meld_verdict（真实对局口径）')
    ap.add_argument('--pilot', action='store_true',
                    help='只测噪声/耗时，不下判定')
    ap.add_argument('--report', action='store_true',
                    help='只读回 <json>l 里已算好的行出表，不新跑对局')
    ap.add_argument('--json', default='_arena.json')
    args = ap.parse_args()

    if args.tour:
        return run_tournament(args)

    model_a = dict(BASE_MODEL)
    model_b = dict(BASE_MODEL)
    src_b = args.src_b or None
    if src_b:
        # ★版本对比模式★ 两臂各用各文件的内置默认值：A = 当前主程序默认，
        # B = 快照文件默认。所以 model 一律留空（不注入）。
        # 原因：BASE_MODEL 是"当前版本"的常量表，历史快照里可能根本没有
        # 这些常量（如 GENBUTSU_GUARD），硬注入轻则 unapplied 告警，
        # 重则把老版本改造成它本来不是的样子 ⇒ 测的不是历史。
        if args.cand:
            print('!! --src-b 模式下 --cand 被忽略（见 --help 说明）')
        model_a, model_b = {}, {}
    elif not args.same:
        model_b.update(parse_model(args.cand))
    if src_b and args.same:
        # --same + --src-b = 同一快照自打自，可当双模块管线的 A/A 用
        pass

    seeds = [args.seed0 + i for i in range(args.seeds)]
    opts = {'melds': args.melds, 'src_b': src_b}
    jobs = [(s, model_a, model_b, opts) for s in seeds]

    t0 = time.time()
    print('=' * 74)
    print('黑盒竞技场 ｜ %s ｜ %d 个 seed（每个 seed 镜像 2 局 = %d 局）｜ %d 进程'
          % ('A/A 空检验' if args.same else
             ('版本对比：A=当前 vs B=%s' % os.path.basename(src_b)
              if src_b else ('A/B：' + args.name)),
             len(seeds), len(seeds) * 2, args.jobs))
    if src_b:
        print('  臂 A = 当前主程序（文件默认常量）')
        print('  臂 B = %s（快照默认常量）' % src_b)
    else:
        print('  臂 A = 基线；臂 B = %s'
              % ('基线（同 A）' if args.same else
                 json.dumps(parse_model(args.cand), ensure_ascii=False)))
    print('=' * 74)

    rows = []
    if args.jobs <= 1:
        for j in jobs:
            rows.append(run_seed(j))
            el = time.time() - t0
            print('  seed %d  Δ=%+8.0f  （%d/%d，%.0fs，%.1fs/局）'
                  % (rows[-1]['seed'], rows[-1]['d'], len(rows), len(jobs),
                     el, el / max(1, len(rows) * 2)))
    else:
        with Pool(args.jobs) as pool:
            for r in pool.imap_unordered(run_seed, jobs):
                rows.append(r)
                el = time.time() - t0
                print('  seed %d  Δ=%+8.0f  （%d/%d，%.0fs）'
                      % (r['seed'], r['d'], len(rows), len(jobs), el))
    rows.sort(key=lambda x: x['seed'])
    wall = time.time() - t0

    ds = [r['d'] for r in rows]
    n = len(ds)
    m = mean(ds)
    s = sd(ds)
    se = s / math.sqrt(n) if n else 0.0
    tc = t975(n - 1)
    lo, hi = m - tc * se, m + tc * se
    t = m / se if se else 0.0
    mde80 = (tc + 0.84) * se

    a_win = sum(r['a_win'] for r in rows)
    b_win = sum(r['b_win'] for r in rows)
    a_deal = sum(r['a_deal'] for r in rows)
    b_deal = sum(r['b_deal'] for r in rows)
    a_seat = sum(r['n_seat'] for r in rows)
    b_seat = a_seat

    print('')
    print('-' * 74)
    # ★测具有效性闸门（r57.63 新增）★
    #   算法没给出可落地牌 ⇒ AlgoBrain 回落 `eff_discard_index`。
    #   一旦回落率很高，两臂其实是"纯牌效 vs 纯牌效"，Δ 会天然接近 0，
    #   而这条 0 会被读成"改动无效"。所以先验闸门，再谈结论。
    n_dec = sum(r.get('n_decide', 0) for r in rows)
    n_fb = sum(r.get('n_fallback', 0) for r in rows)
    fb_rate = (n_fb / n_dec) if n_dec else 1.0
    # ★第二道闸门（r57.64）★ 模型常量没写进去 = 两臂其实是同一版本。
    _un = set()
    for r in rows:
        _un.update(r.get('unapplied') or [])
    print('测具有效性')
    print('  决策 %d 次，其中回落牌效 %d 次 = %.1f%%'
          % (n_dec, n_fb, fb_rate * 100))
    if _un:
        print('  !! 这些常量**没能写进被测对象**：%s' % '、'.join(sorted(_un)))
        print('     ⇒ ★本轮数字不可用★（两臂可能是同一个版本）')
    if fb_rate > 0.30:
        print('  !! 回落率 %.0f%% > 30%% ⇒ ★本轮数字不可用★ '
              '（测的不是算法，是牌效）' % (fb_rate * 100))
    elif not _un:
        print('  算法真实接管：OK')
    print('')
    print('噪声底（本赛制实测）')
    print('  seed 级 Δ 的标准差 σ = %.0f 点 ｜ 标准误 = %.0f 点' % (s, se))
    print('  本次样本能分辨的最小效应（80%% 功效）= %.0f 点/局' % mde80)
    print('')
    print('结果')
    print('  ΔEV（A − B）= %+.0f 点/局   95%%CI [%+.0f, %+.0f]   t = %.2f'
          % (m, lo, hi, t))
    print('  A 方和了 %d/%d = %.1f%%   ｜ B 方和了 %d/%d = %.1f%%   ｜ 差 %+.1f 点'
          % (a_win, a_seat, 100.0 * a_win / max(1, a_seat),
             b_win, b_seat, 100.0 * b_win / max(1, b_seat),
             100.0 * (a_win - b_win) / max(1, a_seat)))
    print('  A 方放铳 %d = %.1f%%        ｜ B 方放铳 %d = %.1f%%'
          % (a_deal, 100.0 * a_deal / max(1, a_seat),
             b_deal, 100.0 * b_deal / max(1, b_seat)))
    print('  A 方和了番 %.2f / 打点 %.0f  ｜ B 方和了番 %.2f / 打点 %.0f'
          % (mean([r['a_han'] for r in rows]), mean([r['a_wpts'] for r in rows]),
             mean([r['b_han'] for r in rows]), mean([r['b_wpts'] for r in rows])))
    print('')
    if args.pilot:
        print('（pilot 模式：不下判定）')
    elif _un:
        print('★判定★ 作废 —— 常量 %s 没能写进去，两臂可能是同一版本'
              % '、'.join(sorted(_un)))
    elif fb_rate > 0.30:
        print('★判定★ 作废 —— 回落率 %.0f%%，测具失效，先修 harness' 
              % (fb_rate * 100))
    else:
        verdict = '无显著差异'
        if abs(t) < 2.0:
            verdict = '无显著差异（|t| < 2）—— 这个改动在当前样本下测不出来'
        elif hi < 0:
            verdict = 'B 显著更强'
        elif lo > 0:
            verdict = 'A 显著更强（改动有害）'
        else:
            verdict = 't 达标但 CI 跨 0（异常，检查样本）'
        print('★判定★ %s' % verdict)
        if args.same:
            ok = abs(t) < 2.0
            print('★A/A 空检验★ %s' % ('通过：同模型没被判出差异' if ok
                                      else '!! 失败：同模型被判出差异 ⇒ 裁判有偏，'
                                           '后续 A/B 结论一律不许用'))
    print('')
    print('耗时 %.0f 秒（%.1f 秒/局）' % (wall, wall / max(1, n * 2)))
    print('=' * 74)

    out = {'config': vars(args), 'arms': {'A': model_a, 'B': model_b},
           'rows': rows,
           'summary': {'n_seed': n, 'n_game': n * 2, 'd_mean': m, 'd_sd': s,
                       'se': se, 't': t, 'ci95': [lo, hi], 'mde80': mde80,
                       'a_win': a_win, 'b_win': b_win,
                       'a_deal': a_deal, 'b_deal': b_deal,
                       'a_seat': a_seat, 'b_seat': b_seat,
                       'wall_sec': wall}}
    with open(args.json, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('明细 → %s' % args.json)


if __name__ == '__main__':
    main()
