# -*- coding: utf-8 -*-
"""r57.84 探针：「防守过头」两层修正

背景（2026-10-30 18:58:12，用户原话
      「你看打出1筒就听5筒了，还打出6筒干嘛，这完全是防的过头了」）
────────────────────────────────────────────────────────────────────────
手牌（14 张，日志原文 [HAND] 进张护栏手牌）：
    中 中 1筒 5筒 6筒 6筒 7筒 7筒 4条 4条 4条 5条 6条 7条
已听 5筒 8筒（18:58:03 [AUTO] 🎧 听牌 5筒 8筒）
候选（产品函数实算，见 T1）：
    1筒 ⇒ 打出后向听 0（听 5筒/8筒），危险 9   ← 唯一保听候选
    中  ⇒ 打出后向听 1，危险 0                  ← 守门选出的安全牌
    6筒 ⇒ 打出后向听 1，危险 8                  ← 进张护栏换上的牌
程序实际打出 6筒：既没保住听牌，也没真的安全 = 两头不讨好。

两层根因
────────────────────────────────────────────────────────────────────────
① 「否决向听优先」层（r57.56 回落档9）
   已听牌 + 局面高危 ⇒ 否决门槛从档10 回落档9 ⇒ 9≥9 ⇒ 丢掉唯一保听候选。
   ★但 r57.56 只改门槛没重算 EV★：按它自己引用的 12.0% 放铳率，
     打档9保听牌 = 0.12×(−3000)+0.88×0.20×3000 = **+168 点（正期望）**
     而"拆听牌"的 EV ≈ 0 ⇒ 回落没有账目支撑。
     临界点：p×3000 ≥ (1−p)×0.20×3000 ⇒ p ≥ 1/6 ≈ 16.7%
     实测档9 放铳率 7.9%（全场）/ 12.0%（高危）⇒ 都不到 16.7%。
   ⇒ 修法：保向听组**唯一**时禁止回落（门槛保持档10）。

② 「进张护栏」层（只比进张、不看 danger）
   守门刚把安全牌（中，危险0）顶到 Top1，护栏又换成超线牌（6筒，危险8）
   ⇒ 守门白做。3 天实测：可严格归因的 36 次换牌里 **20 次跨过守门线**。
   ⇒ 修法：跨过守门线（安全牌 → 超线牌）时拦下换牌。

本探针做什么
────────────────────────────────────────────────────────────────────────
T1 产品级复现 18:58:12 的逐候选（真调 _calculate_shanten_exact /
   _open_hand_shanten / _count_ukeire，不自己复算 —— 铁律）
T2 `_lift_veto_min_danger` 新口径：keep_unique=True 时不回落
T3 `_danger_lift_veto` 三条基本判据未被破坏（零回归）
T4 端到端：18:58:12 那手决策 ⇒ 必须打出 1筒（保听 5筒 8筒）
T5 源码在位

跑法：
  C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe \
      .workbuddy/tools/probe_r5784_overdefense.py
退出码：0 = 全 PASS；1 = 有 FAIL
"""
import importlib.util
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

FAILS = []
NPASS = [0]


def ck(name, cond, extra=''):
    if cond:
        NPASS[0] += 1
        print('  [PASS] %s' % name)
    else:
        FAILS.append(name)
        print('  [FAIL] %s  %s' % (name, extra))


def sec(t):
    print('\n' + '=' * 72)
    print(' ' + t)
    print('=' * 72)


def load_mod():
    spec = importlib.util.spec_from_file_location('mj_probe_r5784', SRC)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['mj_probe_r5784'] = mod
    spec.loader.exec_module(mod)
    return mod


# ══════════════════════════════════════════════════════════════════════
def t1_product(mod):
    sec('T1 产品级复现 18:58:12 逐候选（真调产品函数）')
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    T = mod.MahjongTile
    app = GUI.__new__(GUI)
    app._exact_shanten_cache = {}

    hand = [
        T('honor', 7), T('honor', 7),
        T('pin', 1), T('pin', 5), T('pin', 6), T('pin', 6),
        T('pin', 7), T('pin', 7),
        T('sou', 4), T('sou', 4), T('sou', 4),
        T('sou', 5), T('sou', 6), T('sou', 7),
    ]
    ck('T1.1 手牌 14 张', len(hand) == 14, repr(len(hand)))

    def drop_one(h, tile):
        rest = list(h)
        for i, x in enumerate(rest):
            if x == tile:
                del rest[i]
                return rest
        raise ValueError('no %s' % tile)

    def shanten(h):
        return app._calculate_shanten_exact(list(h))

    def waits(h13):
        base = shanten(h13)
        out = []
        for suit, v in ([('man', i) for i in range(1, 10)]
                         + [('pin', i) for i in range(1, 10)]
                         + [('sou', i) for i in range(1, 10)]
                         + [('honor', i) for i in range(1, 8)]):
            t = T(suit, v)
            if shanten(list(h13) + [t]) < base:
                out.append(str(t))
        return out

    ck('T1.2 14 张手牌 base_shanten = 0（已听牌）',
       shanten(hand) == 0, repr(shanten(hand)))

    s1 = shanten(drop_one(hand, T('pin', 1)))
    w1 = waits(drop_one(hand, T('pin', 1)))
    ck('T1.3 打 1筒 ⇒ 仍是向听 0（保住听牌）', s1 == 0, repr(s1))
    ck('T1.4 打 1筒 ⇒ 听 5筒/8筒（与日志 18:58:03 一致）',
       sorted(w1) == sorted(['5筒', '8筒']), repr(w1))

    s2 = shanten(drop_one(hand, T('honor', 7)))
    ck('T1.5 打 中 ⇒ 向听 1（退向听）', s2 == 1, repr(s2))

    s3 = shanten(drop_one(hand, T('pin', 6)))
    ck('T1.6 打 6筒 ⇒ 向听 1（退向听）', s3 == 1, repr(s3))

    uk1 = app._count_ukeire(drop_one(hand, T('pin', 1)))
    uk3 = app._count_ukeire(drop_one(hand, T('pin', 6)))
    ck('T1.7 进张：打 1筒 %d 张 / 打 6筒 %d 张（6筒 进张更多 ⇒ '
       '护栏会想换它）' % (uk1, uk3), uk3 > uk1, '%r/%r' % (uk1, uk3))
    return app, hand


# ══════════════════════════════════════════════════════════════════════
def t2_min_danger(mod):
    sec('T2 `_lift_veto_min_danger` 新口径（keep_unique）')
    G = mod.CompleteMahjongRecordEnhancedGUI
    f = G._lift_veto_min_danger

    # ── 原口径零回归：keep_unique 不传 / False ⇒ 与 r57.56 完全一致 ──
    #
    # 【r57.95】★T2.1/T2.3 的旧断言是「不传 keep_unique ⇒ 仍回落档9」★
    # 它编码的正是被推翻的前提（"保向听组多张时否决只是换牌"）。
    # 实测 12 天 78 次「否决向听优先」里，已听牌档 28 次 ⇒ 拆听牌 23 次，
    # 真"换另一张保向听牌"只有 1 次；代码上也必然如此
    # （`_d_keep = min(keep2)` ⇒ 否决时 keep2 每一张都超线 ⇒ 全被压队尾）。
    # ⇒ 回落档9 已整体停用（`VETO_TENPAI_STRICT`，默认开）。
    # 旧口径仍可复现，见 T2.1b / T2.3b（显式关掉开关）。
    ck('T2.1 ★r57.95：不传 keep_unique 且已听牌 thr=8 高危 ⇒ 档10（不再回落）',
       f(0, 8, 99.0, 27) == 10, repr(f(0, 8, 99.0, 27)))
    _o = G.VETO_TENPAI_STRICT
    G.VETO_TENPAI_STRICT = False
    try:
        _loose = f(0, 8, 99.0, 27)
        _loose2 = f(0, 8, 99.0, 27, keep_unique=False)
    finally:
        G.VETO_TENPAI_STRICT = _o
    ck('T2.1b 关掉 VETO_TENPAI_STRICT ⇒ 才回到旧口径档9（r57.56 零回归）',
       _loose == 9, repr(_loose))
    ck('T2.2 不传 keep_unique：已听牌 thr=8 平局(40%) ⇒ 档10（零回归）',
       f(0, 8, 40.0, 27) == 10, repr(f(0, 8, 40.0, 27)))
    ck('T2.3 keep_unique=False 显式传 ⇒ 与不传一致',
       f(0, 8, 99.0, 27, keep_unique=False) == f(0, 8, 99.0, 27),
       repr(f(0, 8, 99.0, 27, keep_unique=False)))
    ck('T2.3b 关掉开关后 keep_unique=False 显式传 ⇒ 也一致（都是档9）',
       _loose2 == _loose, repr(_loose2))
    ck('T2.4 未听牌 keep_unique=True ⇒ 仍档9（未听牌不受影响）',
       f(1, 8, 99.0, 27, keep_unique=True) == 9,
       repr(f(1, 8, 99.0, 27, keep_unique=True)))
    # 【r58.5 同步改断言】旧断言 `f(2, 6, ...) == 7` 钉的正是被推翻的前提：
    #   "阈值被收紧到 6 ⇒ 否决门槛也跟着降到 7"。
    # 实锤（2026-11-02 14:43:53，用户"为什么打出两个6万，不是有四五万吗"）：
    #   2 向听、阈值 6、保向听组最安全「白」危险 7 ⇒ 7>=7 命中否决
    #   ⇒ 打现物 6万 ⇒ 向听 2→3，456 顺子被拆。
    # 新口径：`base_shanten >= 2` 时门槛不低于 9（= 守门线 8 + 1）。
    ck('T2.5 ★2 向听 keep_unique=True thr=6 ⇒ 档9（r58.5：门槛不随阈值收紧漂）',
       f(2, 6, 99.0, 27, keep_unique=True) == 9,
       repr(f(2, 6, 99.0, 27, keep_unique=True)))
    ck('T2.5b 1 向听 thr=6 ⇒ 档7（r58.5 只管 >=2 向听，1→2 立论保留）',
       f(1, 6, 99.0, 27, keep_unique=True) == 7,
       repr(f(1, 6, 99.0, 27, keep_unique=True)))

    # ── 新口径：keep_unique=True ⇒ 不回落，仍要档10 ──
    ck('T2.6 ★keep_unique=True 已听牌 thr=8 高危 ⇒ 档10（不回落）',
       f(0, 8, 99.0, 27, keep_unique=True) == 10,
       repr(f(0, 8, 99.0, 27, keep_unique=True)))
    ck('T2.7 ★keep_unique=True 已听牌 thr=8 高危99% ⇒ 档10（18:58:12 现场）',
       f(0, 8, 96.0, 19, keep_unique=True) == 10,
       repr(f(0, 8, 96.0, 19, keep_unique=True)))
    ck('T2.8 ★keep_unique=True 已听牌 thr=6 高危 ⇒ 档10',
       f(0, 6, 99.0, 27, keep_unique=True) == 10,
       repr(f(0, 6, 99.0, 27, keep_unique=True)))
    ck('T2.9 keep_unique=True 已听牌 thr=10 ⇒ 档11（不被压低）',
       f(0, 10, 99.0, 27, keep_unique=True) == 11,
       repr(f(0, 10, 99.0, 27, keep_unique=True)))
    ck('T2.10 keep_unique=True 终盘（牌山10）⇒ 档10（本来就不回落）',
       f(0, 8, 99.0, 10, keep_unique=True) == 10,
       repr(f(0, 8, 99.0, 10, keep_unique=True)))
    ck('T2.11 thr=0 ⇒ None', f(0, 0, 99.0, 27, keep_unique=True) is None,
       repr(f(0, 0, 99.0, 27, keep_unique=True)))
    ck('T2.12 脏数据 opp=abc ⇒ 不抛，档10',
       f(0, 8, 'abc', 27, keep_unique=True) == 10,
       repr(f(0, 8, 'abc', 27, keep_unique=True)))


# ══════════════════════════════════════════════════════════════════════
def t3_veto_basic(mod):
    sec('T3 `_danger_lift_veto` 三条基本判据零回归')
    G = mod.CompleteMahjongRecordEnhancedGUI
    v = G._danger_lift_veto
    ck('T3.1 (9,0,8) ⇒ True（保向听超线 + 退向听有安全牌 + 差距足够）',
       v(9, 0, 8) is True, repr(v(9, 0, 8)))
    ck('T3.2 (8,0,8) ⇒ False（未超线）', v(8, 0, 8) is False,
       repr(v(8, 0, 8)))
    ck('T3.3 (9,7,8) ⇒ False（退向听没有安全牌）', v(9, 7, 8) is False,
       repr(v(9, 7, 8)))
    ck('T3.4 (9,3,8) ⇒ True（差距 9−3=6 ≥ _LIFT_VETO_GAP(6)，成立）',
       v(9, 3, 8) is True, repr(v(9, 3, 8)))
    ck('T3.4b (9,4,8) ⇒ False（差距 5 < 6，未达门槛）', v(9, 4, 8) is False,
       repr(v(9, 4, 8)))
    ck('T3.5 (10,0,8) ⇒ True（档10 更该否决）', v(10, 0, 8) is True,
       repr(v(10, 0, 8)))


# ══════════════════════════════════════════════════════════════════════
def t4_e2e(mod):
    sec('T4 端到端：18:58:12 那手 ⇒ 必须打出 1筒（保听 5筒 8筒）')
    import threading
    import bb_sim2 as S
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
    T = mod.MahjongTile

    hand = [
        T('honor', 7), T('honor', 7),
        T('pin', 1), T('pin', 5), T('pin', 6), T('pin', 6),
        T('pin', 7), T('pin', 7),
        T('sou', 4), T('sou', 4), T('sou', 4),
        T('sou', 5), T('sou', 6), T('sou', 7),
    ]
    box = {}

    def worker():
        try:
            box['r'] = bb.decide(
                concealed=list(hand),
                public_discards={s: [] for s in ('east', 'south',
                                                 'west', 'north')},
                melds={s: [] for s in ('east', 'south', 'west', 'north')},
                dora_ind=T('honor', 1), riichi_players=[],
                is_dealer=False, round_wind='东', seat='south',
                model={})
        except Exception as e:
            box['r'] = (None, '', ['EXC:%r' % (e,)])

    th = threading.Thread(target=worker, daemon=True)
    th.start()

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()

    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    r = box.get('r')
    if not r:
        ck('T4.0 管线跑出决策', False, 'no result')
        return
    tile = r[0]
    diag = r[2] if len(r) > 2 else []
    print('    决策结果：%s' % (tile,))
    for x in (diag or [])[-6:]:
        print('      · %s' % str(x)[:160])
    ck('T4.1 打出的是 1筒（保住听牌 5筒 8筒），不是 6筒',
       str(tile) == '1筒', 'got=%r' % (tile,))

    # ★T4.2 的观测通道必须是候选的 `reasons` 字段，不是 auto_diag★
    # 「保向听」文案是浮窗理由，写进 result dict 的 reasons[0]；
    # `decide()` 的第 3 个返回值是 auto_diag 诊断流（BlackBox 把
    # `_update_work_log` 打成空函数），两者不是同一条通道。
    # 早期版本在这里查 diag ⇒ 假失败（"测具失效"族：观测通道选错）。
    # 口径：`self._last_candidates` 就是最终顺序（stash 后 `results`
    # 从未被重新绑定），Top1 即 [0]。
    cands = getattr(bb.app, '_last_candidates', None) or []
    top1 = cands[0] if cands else None
    reasons = list((top1 or {}).get('reasons') or [])
    print('    —— Top1(%s) reasons ——' % ((top1 or {}).get('tile'),))
    for x in reasons[:8]:
        print('      · %s' % str(x)[:160])
    ck('T4.1b _last_candidates[0] 就是打出的那张（Top1 与决策一致）',
       bool(top1) and str((top1 or {}).get('tile')) == str(tile),
       'top1=%r tile=%r' % ((top1 or {}).get('tile'), tile))
    ck('T4.2 理由里出现「保向听」或听牌保留的说明',
       any(('保向听' in str(x)) or ('听牌' in str(x)) for x in reasons),
       repr([str(x)[:60] for x in reasons][:5]))
    ck('T4.2b ★「保向听」必须在 reasons[0]★（reasons[0] 被浮窗/工作日志/量化行三处消费）',
       bool(reasons) and '保向听' in str(reasons[0]),
       repr(str(reasons[0])[:80] if reasons else 'no reasons'))
    ck('T4.2c 待牌写的是 5筒/8筒',
       bool(reasons) and ('5筒' in str(reasons[0])) and ('8筒' in str(reasons[0])),
       repr(str(reasons[0])[:90] if reasons else 'no reasons'))

    # T4.3 辅助函数本身：保听的候选有标签，拆听的候选必须是空表
    try:
        wl1 = bb.app._wait_labels_after_discard(hand, mod.MahjongTile('pin', 1))
        wl6 = bb.app._wait_labels_after_discard(hand, mod.MahjongTile('pin', 6))
    except Exception as e:
        wl1, wl6 = ['EXC:%r' % (e,)], ['EXC']
    print('    _wait_labels_after_discard: 1筒→%r 6筒→%r' % (wl1, wl6))
    ck('T4.3a 打 1筒（保听）⇒ 待牌含 5筒 与 8筒',
       any('5筒' in x for x in wl1) and any('8筒' in x for x in wl1), repr(wl1))
    ck('T4.3b 打 6筒（退向听）⇒ 空表（不得给假待牌）',
       wl6 == [], repr(wl6))

    # ★T4.4/T4.5【r57.84 收尾】用**真实现场参数**直接断言目标函数★
    #
    # 局限声明（T4.1 的边界）：bb 场景里 danger_score 恒 0（无 MC 表、无读牌榜、
    # 无副露）⇒ 守门阈值算不出 8 ⇒ 整段「保向听组全是危险牌」分支**永不进入**
    # ⇒ T4.1 只证明"最终行为正确"，**不能**证明 keep_unique 守卫真被触发过
    # （早期版本这里曾是假绿灯：改前源码在同一 bb 场景下决策也是 1筒）。
    # 所以补白盒断言：把 18:58:12 真实日志里那条 DEFENSE 行的参数原样代入
    # `_lift_veto_min_danger` —— base_shanten=0（已听牌）、thr=8、
    # opp_tenpai=96.0（「最高对手听牌率96%」）、tiles_left=22（18:58:11 剩余牌:22）、
    # keep_unique=True（保向听组只有 1筒）。
    sec('T4.4/T4.5 用 18:58:12 真实现场参数直接断言守门函数')
    f_new = mod.CompleteMahjongRecordEnhancedGUI._lift_veto_min_danger

    # ── 改后（r57.84）：keep_unique=True ⇒ 不回落，仍要档10 ──
    r_now = f_new(0, 8, 96.0, 22, keep_unique=True)
    print('    改后 _lift_veto_min_danger(0, 8, 96.0, 22, keep_unique=True) = %r'
          % (r_now,))
    ck('T4.4a ★改后：保向听组唯一 + 已听牌 + 高危 ⇒ 档10（不回落）',
       r_now == 10, repr(r_now))
    # 同一函数、同一参数，只是把"唯一"翻成"有多张"
    #
    # 【r57.95】★这条断言原来写的是「keep_unique=False ⇒ 档9（回落，零回归）」★
    # 它钉的正是被数据推翻的那个前提。实测
    # （`.workbuddy/tools/_veto_tenpai_audit.py`，12 天全量 78 次「否决向听优先」）：
    #   已听牌档 28 次 ⇒ 拆掉听牌 23 / 真"换另一张保向听牌" 1 / 未取到推荐行 4。
    # 代码上也讲不通：调用点是
    #   `_d_keep = min(_danger_of_result(r) for r in _keep2)`
    # 否决条件 `_d_keep >= _min_keep`（>= thr+1）⇒ keep2 **每一张**都超线
    # ⇒ 全被守门压到队尾，而否决分支又不重分区 ⇒ Top1 必是 drop2 = 拆听牌。
    # 所以「否决」和「拆听牌」是同一件事，跟组里有几张无关。
    # 修法：已听牌时回落档9 整体停用（`VETO_TENPAI_STRICT`，默认开）；
    # 旧口径保留在 `ZSMJ_VETO_TENPAI_STRICT=0` 下。
    r_now2 = f_new(0, 8, 96.0, 22, keep_unique=False)
    print('    改后 _lift_veto_min_danger(0, 8, 96.0, 22, keep_unique=False) = %r'
          % (r_now2,))
    ck('T4.4b ★r57.95：keep_unique=False 也要求档10（回落已整体停用）',
       r_now2 == 10, repr(r_now2))
    _o_strict = mod.CompleteMahjongRecordEnhancedGUI.VETO_TENPAI_STRICT
    mod.CompleteMahjongRecordEnhancedGUI.VETO_TENPAI_STRICT = False
    try:
        r_loose = f_new(0, 8, 96.0, 22, keep_unique=False)
    finally:
        mod.CompleteMahjongRecordEnhancedGUI.VETO_TENPAI_STRICT = _o_strict
    print('    关掉 VETO_TENPAI_STRICT 后 = %r' % (r_loose,))
    ck('T4.4c 只有显式关掉 VETO_TENPAI_STRICT 才回到旧口径档9',
       r_loose == 9, repr(r_loose))

    # ── 改前（r57.56 口径，无 keep_unique 守卫）：应回落档9 ⇒ 9>=9 ⇒ 否决 ──
    # 在探针里动态复现 r57.56 的旧实现，**不改源文件**，避免污染被测对象。
    class _Before(mod.CompleteMahjongRecordEnhancedGUI):
        @classmethod
        def _lift_veto_min_danger(cls, base_shanten, thr, opp_tenpai=None,
                                  tiles_left=0):
            try:
                _b = int(base_shanten); _t = int(thr or 0)
            except Exception:
                return None
            if _t <= 0:
                return None
            if _b <= 0:
                _need = max(_t + cls._LIFT_VETO_OVER, cls._EXTREME_VETO)
                try:
                    if (opp_tenpai is not None
                            and float(opp_tenpai) >= 80.0
                            and int(tiles_left) >= 15):
                        _need = min(_need, _t + cls._LIFT_VETO_OVER)
                except Exception:
                    pass
                return _need
            return _t + cls._LIFT_VETO_OVER

    r_before = _Before._lift_veto_min_danger(0, 8, 96.0, 22)
    print('    改前 _lift_veto_min_danger(0, 8, 96.0, 22) = %r' % (r_before,))
    ck('T4.5a ★改前（r57.56 口径，无 keep_unique 守卫）⇒ 档9（会回落）',
       r_before == 9, repr(r_before))
    ck('T4.5b ★改前 9 >= 门槛9 ⇒ 会否决向听优先 ⇒ 丢掉唯一保听候选 1筒'
       ' ⇒ 打退向听组（中/6筒）—— 正是用户投诉的"防过头"',
       r_before == 9, repr(r_before))
    ck('T4.5c 改前/改后在 18:58:12 现场参数上**结果不同**（档9 vs 档10）',
       r_before != r_now, 'before=%r after=%r' % (r_before, r_now))


# ══════════════════════════════════════════════════════════════════════
def t5_source(mod):
    sec('T5 源码在位')
    src = io.open(SRC, encoding='utf-8').read()
    ck('T5.1 `_lift_veto_min_danger` 签名含 keep_unique',
       'def _lift_veto_min_danger(cls, base_shanten, thr, opp_tenpai=None,'
       in src.replace('\r\n', '\n') and 'keep_unique=False' in src,
       '签名未改')
    ck('T5.2 回落条件加了 `not keep_unique` 守卫',
       'if (not keep_unique' in src.replace('\r\n', '\n'),
       '守卫缺失')
    ck('T5.3 调用点传了 keep_unique=(len(_keep2) == 1)',
       'keep_unique=(len(_keep2) == 1)' in src,
       '调用点未接线')
    ck('T5.4 进张护栏有跨守门线判定',
       '_g_crossed' in src and '拦下跨守门线候选' in src,
       '跨线判定缺失')
    ck('T5.5 跨线判定用 _danger_of_result（与守门同源）',
       '_d_old = int(self._danger_of_result(' in src
       and '_d_new = int(self._danger_of_result(' in src,
       '口径不一致')
    ck('T5.6 跨线时换牌被拦下（else 分支才执行 remove/insert）',
       'if _g_crossed:' in src, '结构缺失')


def main():
    print('r57.84 探针：「防守过头」两层修正')
    mod = load_mod()
    t1_product(mod)
    t2_min_danger(mod)
    t3_veto_basic(mod)
    t4_e2e(mod)
    t5_source(mod)
    print('\n' + '=' * 72)
    print(' 结果：%d PASS / %d FAIL' % (NPASS[0], len(FAILS)))
    for f in FAILS:
        print('   FAIL: %s' % f)
    print('=' * 72)
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
