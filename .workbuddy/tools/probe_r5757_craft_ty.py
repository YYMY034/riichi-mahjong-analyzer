# -*- coding: utf-8 -*-
"""r57.57 探针：做牌窗口「断幺九一步之遥」的语义前提是否成立。

背景（审计起源）
----------------
r56.91（2026-10-24 上线）在**无役听牌**时开"做牌窗口"：
    `_riichi_craft_window` 若发现 `_estimate_han_potential` 给出
    `'断幺九(接近)'`（判据：门清 且 幺九张数 <= 2，见 L19028），
    就返回 kinds 含 'ty'，于是
      ① `_evaluate_riichi` 判 ⚠️"先做一手（不急着立直）" ⇒ **不自动立直**
      ② 出牌链 L10311 定向覆盖：把某个幺九硬提到 Top1，
         放行条件 `shanten_change <= 1`（**允许退 1 向听**）

实盘作用面：`grep 做牌窗口定向覆盖 logs/auto_debug_*.log` 共 **73 次**。

要检验的命题 P
--------------
「门清听牌、幺九 <= 2 张 ⇒ 清掉 1-2 张幺九即成断幺九，值得退 1 向听」

两个可执行的子命题
------------------
  P1（代价）：从听牌形里打掉一个幺九，"保持听牌"是**常见**情况还是罕见情况？
      —— 若是罕见，则这条通道的默认后果就是"把活听拆成 1 向听"。
  P2（收益）：打掉**一个**幺九之后，手上还剩几个幺九？
      —— 若还 >=1，则这一手打完仍是**无役**，断幺九并没有更近，
         只是白白把立直机会用掉。这才是"一步一步之遥"能不能兑现的关键。

本探针的模型（★关键：别拿和牌形去减一张★）
------------------------------------------------
  · 听牌形 h13（13 张，shanten=0）；
  · 摸到一张**非和牌张** D（真实情形：摸到无关牌才需要决定打什么）；
  · h14 = h13 + D；对 h13 里的每个幺九 y：nx = h14 - y（13 张），算 shanten；
  · 代价 = shanten(nx) - 0。

  ⚠ 第一版探针错在这里：它用「和牌形减去那张待牌」得到 h13，再拿 h13
    加回**待牌**当 D ⇒ h14 就是和牌形 ⇒ 减掉任何一张都是"差一张和牌"
    ⇒ 100% 返回 0，得出"清零代价"的假结论。§纪律：夹具必须先证语义前提。

断言
----
  A  复现：夹具上手，`_riichi_craft_window` 确实开 ty 窗口
  B  结构：该夹具里两个幺九逐个拿掉，向听都变坏
  C  随机：代价分布中 change>=1 的占比（P1）
  D  收益：打掉 1 张后剩余幺九数（P2）—— 断言恒 >=1（k>=2 时）
  E  实盘：日志里 73 次覆盖的"退 N 向听"分布，退>=1 必须占绝大多数
  F  源码锚点：放行闸门确实是 `<= 1`

返回码：0 = 全部断言通过；1 = 有断言失败。
"""
import glob
import importlib
import os
import random
import re
import sys

FAILS = []
PASSES = []
WORKDIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

SUITS = ('man', 'pin', 'sou')
_TILE_CLS = None


def ok(name, cond, detail=''):
    if cond:
        PASSES.append(name)
        print('  PASS %s %s' % (name, detail))
    else:
        FAILS.append(name + ('  ' + detail if detail else ''))
        print('  FAIL %s %s' % (name, detail))


def build_instance(mod):
    cls = None
    for n in dir(mod):
        o = getattr(mod, n)
        if isinstance(o, type) and hasattr(o, '_riichi_craft_window'):
            cls = o
            break
    if cls is None:
        raise RuntimeError('找不到含 _riichi_craft_window 的类')
    return cls.__new__(cls)


def sh(inst, tiles):
    return inst._calculate_shanten_exact(list(tiles))


def key(t):
    return (t.suit, t.value)


def build_e2e_instance(mod, tk):
    """端到端夹具：够 `_evaluate_riichi` 跑完整决策树。"""
    inst = build_instance(mod)
    inst.root = tk.Tk()
    inst.root.withdraw()

    class MockTM:
        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    inst.turn_manager = MockTM()
    inst.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.round_wind_var = tk.StringVar(value='东')
    inst.player_wind_var = tk.StringVar(value='东')
    inst.is_dealer_var = tk.BooleanVar(value=False)
    inst.riichi_players = set()
    inst.is_sanma = False
    inst._my_zhenting = False
    inst._server_tingpais = []
    inst.current_dora_indicators = []
    inst._auto_play_enabled = False
    inst._craft_target = None
    inst._update_work_log = lambda *a, **k: None
    return inst


def make_complete(rng):
    """随机造一个和牌形（4 面子 + 1 雀头 = 14 张）。"""
    tiles = []
    for _ in range(4):
        if rng.random() < 0.22:
            s = rng.choice(SUITS)
            v = rng.randint(1, 7)
            tiles += [_TILE_CLS(s, v), _TILE_CLS(s, v + 1), _TILE_CLS(s, v + 2)]
        else:
            s = rng.choice(SUITS)
            v = rng.randint(1, 9)
            tiles += [_TILE_CLS(s, v)] * 3
    s = rng.choice(SUITS)
    v = rng.randint(1, 9)
    tiles += [_TILE_CLS(s, v)] * 2
    return tiles


def main():
    global _TILE_CLS
    sys.path.insert(0, WORKDIR)
    os.chdir(WORKDIR)
    # ★变异体支持★：argv[1] 指向项目根里的变异副本（主程序靠同目录
    #   `from mahjong_analyzer_complete import ...` 解析，所以变异体必须
    #   落在项目根，不能丢 .workbuddy/tmp/）。
    _modname = '日麻记牌器增强版'
    _srcfile = '日麻记牌器增强版.py'
    if len(sys.argv) > 1:
        _p = sys.argv[1]
        _srcfile = _p
        _modname = os.path.basename(_p)
        if _modname.endswith('.py'):
            _modname = _modname[:-3]
    print('源: %s' % _srcfile)
    mod = importlib.import_module(_modname)
    from mahjong_analyzer_complete import MahjongTile
    _TILE_CLS = MahjongTile
    inst = build_instance(mod)
    try:
        mod.auto_diag = lambda *a, **k: None
    except Exception:
        pass
    T = MahjongTile

    # ---------- 夹具：门清无役听牌，幺九 2 张 ----------
    # 123m 555p 789s 44m 67s —— 听 5s/8s
    # 无役：555p 是三张 ⇒ 非平和；含 1m/9s ⇒ 非断幺；无役牌 ⇒ 真·无役
    h13 = [T('man', 1), T('man', 2), T('man', 3),
           T('pin', 5), T('pin', 5), T('pin', 5),
           T('sou', 7), T('sou', 8), T('sou', 9),
           T('man', 4), T('man', 4),
           T('sou', 6), T('sou', 7)]
    yao = [t for t in h13 if t.is_yaochu()]

    print('=' * 78)
    print('r57.57 做牌窗口「断幺九一步之遥」语义前提审计')
    print('=' * 78)
    print('\n夹具（门清无役听牌 13 张，听 5s/8s）:')
    print('  ', ' '.join(str(t) for t in h13), '  shanten=%d' % sh(inst, h13))
    print('   幺九:', ' '.join(str(t) for t in yao), '共 %d 张' % len(yao))

    # ---- A ----
    print('\n=== A 复现 + 新默认（双向钉住）===')
    _han, _parts = inst._estimate_han_potential(h13, False, dora_tiles=None,
                                                known_used=None)
    ok("A1 来源标签是 '断幺九(接近)'（不是真的断幺九）",
       any(p.startswith('断幺九(接近)') for p in _parts),
       '→ parts=%r' % (_parts,))

    # 老行为：RIICHI_CRAFT_TY=1 ⇒ 开 ty 窗口（保留下来做 A/B）
    inst.RIICHI_CRAFT_TY = True
    cw_on = inst._riichi_craft_window(h13, [], False, 70, None)
    ok("A2 [ty=ON] kinds 含 'ty'（旧行为，可 A/B 复现）",
       bool(cw_on) and 'ty' in cw_on.get('kinds', ()),
       '→ %r' % (cw_on,))
    ok('A3 [ty=ON] 报出的 yaochu 张数 == 实测 %d' % len(yao),
       bool(cw_on) and cw_on.get('yaochu') == len(yao),
       '→ %r' % (cw_on.get('yaochu') if cw_on else None,))

    # 新默认：RIICHI_CRAFT_TY=0 ⇒ 不开窗 ⇒ 立直裁决落到 ✅推荐立直
    inst.RIICHI_CRAFT_TY = False
    cw_off = inst._riichi_craft_window(h13, [], False, 70, None)
    ok('A4 ★[ty=OFF 新默认] 纯 ty 手不开做牌窗口（返回 None）★',
       cw_off is None, '→ %r' % (cw_off,))

    # 类属性默认值必须是关（防止有人改了源码默认值）
    _cls_attr = getattr(type(inst), 'RIICHI_CRAFT_TY', '<missing>')
    ok("A5 类属性默认值 == False（'ZSMJ_RIICHI_CRAFT_TY' 缺省关）",
       _cls_attr is False, '→ %r' % (_cls_attr,))

    # ---- B 结构：正确模型（摸无关牌再打幺九）----
    print('\n=== B 结构：摸到无关牌后打掉每个幺九的向听代价 ===')
    base = sh(inst, h13)
    junk = T('honor', 5)          # 白 —— 与夹具无任何关联
    for t in yao:
        h14 = list(h13) + [junk]
        nx = list(h14)
        for i, x in enumerate(nx):
            if key(x) == key(t):
                nx.pop(i)
                break
        s2 = sh(inst, nx)
        ok('B 打掉 %s 后向听变坏（%d → %d，代价 %+d）' % (t, base, s2, s2 - base),
           s2 > base, '')

    # ---- C/D 随机抽样（正确模型）----
    print('\n=== C/D 随机听牌形：打掉幺九的代价与残余幺九 ===')
    rng = random.Random(5757)
    all_pool = [T(s, v) for s in SUITS for v in range(1, 10)] + \
               [T('honor', v) for v in range(1, 8)]
    n_hands = 0
    n_cases = 0
    cost_hist = {}
    remain_ok = 0
    remain_cases = 0
    tried = 0
    while n_hands < 300 and tried < 60000:
        tried += 1
        full = make_complete(rng)
        if len(full) != 14:
            continue
        di = rng.randrange(14)
        win_tile = full[di]
        h13r = [full[i] for i in range(14) if i != di]
        if sh(inst, h13r) != 0:
            continue
        yao_r = [t for t in h13r if t.is_yaochu()]
        if not yao_r:
            continue
        # 摸一张**非和牌张**（换了它就不能直接和）
        D = rng.choice(all_pool)
        h14 = list(h13r) + [D]
        if sh(inst, h14) < 0:
            continue                       # 摸到就能和 ⇒ 不是决策点
        n_hands += 1
        # ★D 只在「幺九 >=2 张」时统计残余 —— 1 张的情形打掉后当然是 0 张，
        #   那是正常的"清了就干净"，不属于本条要证的"还剩一半"缺陷。
        _k = len(yao_r)
        for y in yao_r:
            nx = list(h14)
            for i, x in enumerate(nx):
                if key(x) == key(y):
                    nx.pop(i)
                    break
            if len(nx) != 13:
                continue
            c = sh(inst, nx) - 0
            n_cases += 1
            cost_hist[c] = cost_hist.get(c, 0) + 1
            if _k >= 2:
                remain_cases += 1
                if sum(1 for x in nx if x.is_yaochu()) >= 1:
                    remain_ok += 1

    tot = max(1, n_cases)
    bad = sum(v for k, v in cost_hist.items() if k >= 1)
    print('  听牌形样本 %d 个；幺九处置样本 %d 个' % (n_hands, n_cases))
    print('  向听代价分布 %r' % (dict(sorted(cost_hist.items())),))
    print('  代价 >=1（= 打掉后不再是听牌）占比 %.1f%%' % (100.0 * bad / tot))

    ok('C1 样本量 >= 200', n_cases >= 200, '→ %d' % n_cases)
    ok('C2 ★ 打掉幺九后"掉出听牌"的占比 >= 80% ★',
       bad / tot >= 0.80, '→ %.1f%%' % (100.0 * bad / tot))
    ok('C3 代价为 0（保持听牌）的情形确实存在、但不占多数',
       0 < cost_hist.get(0, 0) < n_cases * 0.5,
       '→ change0 = %d / %d' % (cost_hist.get(0, 0), n_cases))
    ok('D1 ★ 幺九>=2 张时，打掉一个后仍剩 >=1 张（这一手依旧无役）★',
       remain_cases > 0 and remain_ok == remain_cases,
       '→ %d / %d' % (remain_ok, remain_cases))

    # ---- E 实盘：73 次覆盖的退向听分布 ----
    print('\n=== E 实盘：做牌窗口定向覆盖的"退 N 向听"分布 ===')
    pat = re.compile(r'做牌窗口定向覆盖：Top1 改为 (\S+)（清幺九追断幺九，'
                     r'原 Top1=(\S+) 退 (\d+) 向听）')
    dist = {}
    n_hit = 0
    for fp in sorted(glob.glob(os.path.join(WORKDIR, 'logs',
                                            'auto_debug_*.log'))):
        with open(fp, 'r', encoding='utf-8', errors='replace') as fh:
            for ln in fh:
                m = pat.search(ln)
                if m:
                    n_hit += 1
                    d = int(m.group(3))
                    dist[d] = dist.get(d, 0) + 1
    print('  命中 %d 次；分布 %r' % (n_hit, dict(sorted(dist.items()))))
    ok('E1 实盘覆盖次数 >= 50', n_hit >= 50, '→ %d' % n_hit)
    n_ge1 = sum(v for k, v in dist.items() if k >= 1)
    ok('E2 ★ 退 >=1 向听占 >=90%（实际就是在拆听牌）★',
       n_ge1 >= 0.90 * max(1, n_hit),
       '→ %d / %d = %.1f%%' % (n_ge1, n_hit, 100.0 * n_ge1 / max(1, n_hit)))

    # ---- F 源码锚点 ----
    print('\n=== F 源码锚点 ===')
    with open(os.path.join(WORKDIR, _srcfile), 'r', encoding='utf-8') as fh:
        src = fh.read()
    ok("F1 定向覆盖放行条件是 `'shanten_change', 0) <= 1`",
       "'shanten_change', 0) <= 1" in src, '')
    ok('F2 覆盖入口读 `_ct_v` 且认 ty',
       "_ct_v.get('kinds', ())" in src and "'ty' in _ct_v" in src, '')

    # ---- G 端到端：无役听牌这一手，立直裁决应该给 ✅ ----
    print('\n=== G 端到端：_evaluate_riichi 的 verdict ===')
    try:
        import tkinter as tk
        full = build_e2e_instance(mod, tk)
        full.RIICHI_CRAFT_TY = False
        h14 = list(h13) + [T('honor', 5)]      # 摸到白，打白即听 5s/8s
        full._server_operations = {'types': [1, 7]}
        _r = full._evaluate_riichi(h14, [], False, 1, [])
        _v = str(_r.get('verdict', ''))
        print('  state=%r verdict=%r' % (_r.get('state'), _v))
        for _x in (_r.get('reasons') or [])[:3]:
            print('    -', str(_x)[:100])
        ok('G1 ★[ty=OFF] 无役听牌 ⇒ verdict 以 ✅ 开头（自动链会代点立直）★',
           _v.startswith('✅'), '→ %r' % (_v,))
        ok("G2 [ty=OFF] state 不是 'craft'",
           _r.get('state') != 'craft', '→ %r' % (_r.get('state'),))
        ok('G3 [ty=OFF] need_riichi 为真（立直是唯一荣和通路）',
           bool(_r.get('need_riichi')), '→ %r' % (_r.get('need_riichi'),))
        ok('G4 [ty=OFF] _craft_target 被清空', getattr(full, '_craft_target', 'x') is None)

        full.RIICHI_CRAFT_TY = True
        mod.KINGDOM_NOMI_FIRST = False   # 【r57.85】G5 测 ty 机制本身；nomi-first 行为由 r5691 E 组覆盖
        _r2 = full._evaluate_riichi(h14, [], False, 1, [])
        _v2 = str(_r2.get('verdict', ''))
        print('  [ty=ON] state=%r verdict=%r' % (_r2.get('state'), _v2))
        ok("G5 [ty=ON] 复现旧行为：state=='craft' 且 verdict 是 ⚠️",
           _r2.get('state') == 'craft' and _v2.startswith('⚠️'),
           '→ %r / %r' % (_r2.get('state'), _v2))
        try:
            full.root.destroy()
        except Exception:
            pass
    except Exception as _e:
        ok('G0 端到端夹具可建立', False,
           '→ %s: %s' % (type(_e).__name__, _e))

    # ---- 汇总 ----
    print('\n' + '=' * 78)
    print(' 汇总: %d 通过, %d 失败' % (len(PASSES), len(FAILS)))
    if FAILS:
        print(' FAIL LIST: %r' % (FAILS,))
    print('=' * 78)
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
