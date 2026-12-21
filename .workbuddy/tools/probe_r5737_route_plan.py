# -*- coding: utf-8 -*-
"""【r57.37】中大番路线识别 + 照着走 + 要有役。

## 用户原话（2026-10-27 第二轮）
    "要，但是算法也得去识别一些中大番的路线，然后照着走，而且要有役啊"

上一轮已经答过两问的"现状"（对字牌不提速 / 大番路线只算不用），
这一轮把三件事落地：

## ① 识别（`_plan_yaku_routes`）
按 (步数, 番数) 给出**结构化计划**：路线名 / 几番 / 还差几步 / 缺哪几张
具体牌 / 那些牌场上还剩几张 / 怎么走。只列**真役种**（`yaku=True`）。

## ② 照着走（决策侧）
- `_evaluate_big_yaku_strength` 新增「役牌」route：对子 2.0 / 刻子 3.0，
  活张门与 `_open_hand_yaku_routes` 同口径。该函数是在**打后**手牌上算的
  ⇒ 打掉役牌对子当场掉分（这就是"照着走"在字牌上的落地）。
- `craft_term` 的役牌对子 +4 保护**放开到副露手**：副露手最缺役，
  役牌对子往往就是唯一役源（旧代码 `if _ct and not is_open_hand` 把它挡在门外）。

## ③ 要有役
- 每条路线都带 `yaku=True`，一条都没有时显示
  "⚠️ 做不出任何役 —— 必须先补一条役路"；
- 门清手兜底给「立直」（立直本身就是役），**不许**把门清手报成"无役"；
- 役牌对子按第 3 张活张把门（已绝尽 ⇒ 不列，别画饼）。

## 断言
A. 实盘 16:00 那手：主线给「役牌·东 差1张（东剩2）」
B. 主线排序偏向中大番：3 番染手 差2步 要排在 1 番役牌 差1步 前面
C. 三色/一气：缺牌是真牌名 + 活张数（不是"差N张"糊过去）
D. 活张门：第 3 张已绝尽的役牌对**不许**进计划
E. 门清无其它路线 ⇒ 立直兜底，绝不报"做不出任何役"
F. 副露手真无役 ⇒ 明确报"做不出任何役"
G. 决策：打掉役牌对子比打别的牌 big_yaku 低（照着走）
H. 显示行进得了小浮窗（🧭 前缀被 `_shorten_route_plan` 认领，≤46 字符）
I. 决策：副露手也不许拆役牌对子（craft_term +4）

用法：python probe_r5737_route_plan.py [源码路径]
"""

import importlib.util
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
if os.path.dirname(os.path.abspath(SRC)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))

spec = importlib.util.spec_from_file_location('mj_rp37', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['mj_rp37'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None

G = MOD.CompleteMahjongRecordEnhancedGUI
T = MOD.MahjongTile

P = F = 0
FAILS = []


def chk(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s' % name)
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, extra))


_S = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def mk(txt):
    out, cur = [], []
    for ch in txt:
        if ch.isdigit():
            cur.append(int(ch))
        elif ch in _S:
            for v in cur:
                out.append(T(_S[ch], v))
            cur = []
    return out


class _V:
    def __init__(self, v):
        self._v = v

    def get(self):
        return self._v


def gui(seat='南', rnd='东'):
    g = G.__new__(G)
    g.round_wind_var = _V(rnd)      # 场风东
    g.player_wind_var = _V(seat)    # 自风南 ⇒ 役牌 = 东(场风) / 南(自风) / 白发中
    return g


def meld(txt, kind='chi'):
    return {'tiles': mk(txt), 'type': kind, 'is_ankan': False}


def names(plans):
    return [p['name'] for p in plans]


print('=' * 74)
print(' r57.37 中大番路线识别 · 照着走 · 要有役')
print('=' * 74)

g = gui()

# ---------------- A: 实盘那一手 ----------------
print('\n[A] 实盘 16:00：2334p 2345678s 11z（门清 13 张）')
_h = mk('2334p 2345678s 11z')
_p = g._plan_yaku_routes(_h, [], Counter(), False)
for x in _p[:4]:
    print('    %s %d番 差%d步 need=%s' % (x['name'], x['han'], x['steps'],
                                          x['need']))
chk('A1 列出「役牌·东」', any('役牌·东' in n for n in names(_p)), names(_p))
_yp = [x for x in _p if '役牌·东' in x['name']]
chk('A2 差1张 + 缺牌写着"东"和剩余张数',
    bool(_yp) and _yp[0]['steps'] == 1
    and any(n == '东' and l == 2 for n, l in _yp[0]['need']),
    _yp[0] if _yp else None)
chk('A3 每条路线都是真役（yaku=True）',
    all(x.get('yaku') for x in _p), [x.get('yaku') for x in _p])

# ---------------- B: 主线必须偏向中大番 ----------------
print('\n[B] 排序：混一色(3番,差2步) vs 役牌(1番,差1步)')
_hb = mk('123456789m 55z 3s 7s')
_pb = g._plan_yaku_routes(_hb, [], Counter(), False)
for x in _pb[:4]:
    print('    %s %d番 差%d步' % (x['name'], x['han'], x['steps']))
chk('B1 3 番路线排在 1 番役牌前面',
    names(_pb)[0] in ('混一色', '清一色'), names(_pb))
chk('B2 役牌·白 仍在列表里（不是被删掉）',
    any('役牌' in n for n in names(_pb)), names(_pb))

# ---------------- C: 三色/一气的缺牌是真牌名 ----------------
print('\n[C] 一气差一段：123m 456m 789p 12s 5s → 需要 7万/8万/9万')
_hc = mk('123m 456m 789p 12s 5s')
_pc = g._plan_yaku_routes(_hc, [], Counter(), False)
_ikki = [x for x in _pc if x['name'] == '一气通顺']
print('    一气 need=%s' % (_ikki[0]['need'] if _ikki else None))
chk('C1 缺牌点名到张（7万/8万/9万）',
    bool(_ikki) and {n for n, _l in _ikki[0]['need']} == {'7万', '8万', '9万'},
    _ikki[0]['need'] if _ikki else None)
chk('C2 活张数进计划（都是 4 张没见）',
    bool(_ikki) and all(l == 4 for _n, l in _ikki[0]['need']),
    _ikki[0]['need'] if _ikki else None)

# ---------------- D: 活张门 ----------------
print('\n[D] 役牌第 3 张已绝尽 ⇒ 不许进计划')
_hd = mk('234m 567m 23p 55z')
_kc = Counter({T('honor', 5): 2})     # 白已见 2 张 ⇒ 活张 = 4-2-2 = 0
_pd = g._plan_yaku_routes(_hd, [], _kc, False)
print('    plans=%s' % names(_pd))
chk('D1 白的活张 0 ⇒ 不列役牌·白',
    not any('役牌·白' in n for n in names(_pd)), names(_pd))
_pd2 = g._plan_yaku_routes(_hd, [], Counter(), False)
chk('D2 对照：已知为 0 时列出来', any('役牌·白' in n for n in names(_pd2)),
    names(_pd2))

# ---------------- E: 门清兜底（不许报无役）----------------
print('\n[E] 门清无其它路线 ⇒ 立直兜底')
_he = mk('123m 123p 45s 67s 9s')
_pe = g._plan_yaku_routes(_he, [], Counter(), False)
print('    plans=%s' % names(_pe))
chk('E1 列出「立直」（立直本身就是役）', '立直' in names(_pe), names(_pe))
_le = g._build_route_plan_lines(_he, [], Counter(), False)
print('    行=%r' % _le.strip())
chk('E2 门清手绝不显示"做不出任何役"',
    '做不出任何役' not in _le, _le)

# ---------------- F: 副露手真无役 ----------------
print('\n[F] 副露手真无役：22p 45p 78s + 碰北(444z) + 456m')
_hf = mk('22p 45p 78s')
_mf = [meld('444z', 'pon'), meld('456m')]
_pf = g._plan_yaku_routes(_hf, _mf, Counter(), True)
_lf = g._build_route_plan_lines(_hf, _mf, Counter(), True)
print('    plans=%s' % names(_pf))
print('    行=%r' % _lf.strip())
chk('F1 副露手真无役 ⇒ 明确警告"做不出任何役"',
    (not _pf) and '做不出任何役' in _lf, _lf)

print('\n[F2] 副露里有幺九/中张 ⇒ 断幺九/全带整条作废（不许画饼）')
_hf2 = mk('22p 45p 78s')
_pf2 = g._plan_yaku_routes(_hf2, [meld('123m'), meld('456m')], Counter(), True)
print('    plans=%s' % names(_pf2))
chk('F2a 副露 123m 有幺九 ⇒ 不列断幺九',
    not any('断幺九' in n for n in names(_pf2)), names(_pf2))
chk('F2b 副露 456m 有中张 ⇒ 不列全带',
    not any('全带' in n for n in names(_pf2)), names(_pf2))

# ---------------- G: 决策 —— 拆役牌对子要掉分 ----------------
print('\n[G] 决策：打掉役牌对子 vs 打别的（big_yaku 方向分）')
_hg = mk('234m 567m 23p 55z 8s')
_sc_drop = _sc_keep = None
_r_drop = _r_keep = None
for _tk in ('白', '2筒'):
    _rest = list(_hg)
    for _t in _rest:
        if str(_t) == _tk:
            _rest.remove(_t)
            break
    _s2, _r2 = g._evaluate_big_yaku_strength(_rest, False,
                                             known_used=Counter())
    if _tk == '白':
        _sc_drop, _r_drop = _s2, _r2
    else:
        _sc_keep, _r_keep = _s2, _r2
print('    打白(拆对)=%.1f  打2筒(留对)=%.1f' % (_sc_drop, _sc_keep))
print('    留对 routes=%s' % (_r_keep,))
chk('G1 拆役牌对子的方向分更低（= 照着走）',
    _sc_drop < _sc_keep, '%s vs %s' % (_sc_drop, _sc_keep))
# 光靠总分差可能是别的项凑出来的 ⇒ 必须核实「役牌(白)」真的进了 routes。
chk('G2 留白对时 routes 里有「役牌(白)」',
    any('役牌' in str(x) and '白' in str(x) for x in (_r_keep or [])),
    _r_keep)
chk('G3 拆掉白对后 routes 里没有「役牌(白)」',
    not any('役牌' in str(x) and '白' in str(x) for x in (_r_drop or [])),
    _r_drop)

# ---------------- H: 小浮窗必须收得到 ----------------
print('\n[H] 小浮窗（🧭 前缀 + 压缩到 ≤46 字符）')
_line = g._build_route_plan_lines(_hb, [], Counter(), False)


def _short_via(line, cls=None):
    """压缩失败要**变成断言失败**，不许把探针整个打断。

    变异体把压缩函数挪走后，原写法在 H 组就 AttributeError 退出 ⇒
    后面 J 组（结构断言）根本没机会跑，读起来像"变异没被杀"。
    """
    try:
        return (cls or G)._shorten_route_plan(line)
    except Exception as _e:
        return 'EXC:%r' % (_e,)


_short = _short_via(_line.strip())
print('    全文=%r' % _line.strip())
print('    浮窗=%r (len=%d)' % (_short, len(_short)))
chk('H1 压缩后仍带 🧭 前缀（白名单按前缀放行）',
    _short.startswith('🧭'), _short)
chk('H2 压缩后 ≤46 字符（浮窗约 46 宽）', len(_short) <= 46, len(_short))
chk('H3 保住"主线"和缺牌信息',
    '主线' in _short and ('剩' in _short), _short)
chk('H5 只留主线，备选被砍掉（浮窗放不下两条）',
    '备选' not in _short, _short)
chk('H4 空计划也压得动（不抛）',
    _short_via('🧭 路线: ⚠️ 做不出任何役').startswith('🧭'), '')

# ---------------- I: 副露手也保役牌对子 ----------------
print('\n[I] 副露手拆役牌对子时 craft_term 必须 +4')
import inspect
_src_i = inspect.getsource(G._analyze_hand_impl) if hasattr(
    G, '_analyze_hand_impl') else None
print('    （源码级校验：craft_term 段不再限定 not is_open_hand）')
try:
    _all_src = inspect.getsource(G)
except Exception:
    _all_src = ''
_i1 = _all_src.find("craft_term = 0.0")
_seg = _all_src[_i1:_i1 + 2200] if _i1 >= 0 else ''
chk('I1 役牌 +4 引导不限门清',
    'craft_term += 4.0' in _seg and 'if _ct and not is_open_hand' not in _seg,
    '段首=%r' % _seg[:60])

# ---------------- J: ★小浮窗那条路真的走得到★ ----------------
# r57.37 第一版把 `_shorten_route_plan` 只写在 GUI 类上，而 `_simplify`
# 属于 `MajsoulMiniOverlay`（**两个类没有继承关系**）⇒ 生产里一出现 🧭
# 行，小浮窗刷新直接 AttributeError。全量回归里只有 r5650（端到端把报告
# 喂给 _simplify）能抓到，A~I 全绿也照样漏 ⇒ 这里补端到端断言。
print('\n[J] 小浮窗类自己必须认领 🧭（防"函数长在隔壁类上"）')
_OV = getattr(MOD, 'MajsoulMiniOverlay', None)
chk('J1 MajsoulMiniOverlay 类上有 _shorten_route_plan',
    _OV is not None and '_shorten_route_plan' in vars(_OV),
    '定义在 GUI 类上 ⇒ 浮窗 AttributeError')
try:
    _ov = _OV.__new__(_OV)
    _ov_out = _ov._simplify(_line.strip())
    _ov_ok = True
except Exception as _e:
    _ov_out = 'EXC: %r' % (_e,)
    _ov_ok = False
print('    浮窗输出=%r' % (_ov_out,))
chk('J2 浮窗 _simplify 喂 🧭 行不抛且收得下',
    _ov_ok and any('🧭' in str(x) for x in (_ov_out or [])), _ov_out)
chk('J3 主窗口与浮窗压缩结果逐字节一致（同源，防两份漂移）',
    _ov_ok and _short_via(_line.strip()) == _ov._shorten_route_plan(
        _line.strip()), 'GUI=%r' % (_short_via(_line.strip()),))

print('\n' + '=' * 74)
print(' 合计 %d PASS / %d FAIL' % (P, F))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 74)
sys.exit(0 if F == 0 else 1)
