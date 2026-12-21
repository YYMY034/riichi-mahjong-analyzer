# -*- coding: utf-8 -*-
"""r58.44 探针：搅局档留字牌 + 三色同刻文案带依据。

## 用户原话（2026-11-04）

> 「我觉得选择搅屎棍挡位可以去多留点字牌和关键牌」
> 「为什么有123万了还把13万出了」（追问某手"可做三色同刻"的依据）

## 背景

`_chaos_meld_ok`（r58.38）只管"能不能无役副露"，**完全没管留什么牌**。
而引擎默认评分把孤张字牌判成"最该切"（`_evaluate_float_value` 给 9 分）。
⇒ 搅局档一边允许无役副露，一边把能成对的字牌全打光；等真要碰的时候
手里已经没有对子了。

## 本探针验什么

  A `chaos_keep_tiles` 纯函数：sprint/None 不留，chase/abandon 留
  B 只留"能碰的"：字牌对子、幺九对子优先；单张字牌最多 2 种
  C 上限 CHAOS_KEEP_MAX 生效，且超限时对子优先于单张
  D 短手牌（<11 张）不留（副露多了留牌没意义）
  E 开关 `ZSMJ_CHAOS_KEEP=0` 时一个都不留
  F 接入点：真实决策里 sprint 档 keep 为空、chase 档非空
  G 留牌只动 `float_value` 一项（源码断言：不碰 danger/向听/进张）
  H 三色同刻文案带依据（`三色同刻(3万2/3条2,缺筒1)`）
  I 三色同刻判定本身仍正确（两色各 >=2 才成立）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5844_chaos_keep.py
"""
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
MT = mod.MahjongTile

SU = {'万': 'man', '筒': 'pin', '条': 'sou'}
HON = '东南西北白发中'


def P(tok):
    ch = tok[-1]
    if ch in HON:
        return MT('honor', HON.index(ch) + 1)
    return MT(SU[ch], int(tok[:-1]))


# 散牌手：字牌 5 种（东南西北白）+ 数牌散张 ⇒ 6 向听
SCATTER = [P(x) for x in
           '1万 4万 7万 2筒 5筒 8筒 3条 6条 9条 东 南 西 北 白'.split()]
# 对子手：东东（字牌对）+ 1万1万（幺九对）+ 9筒9筒 + 散张
PAIRY = [P(x) for x in
         '1万 1万 9筒 9筒 4条 5条 6条 东 东 东 南 西 北'.split()]

print('[A] sprint / None 档一个都不留；chase / abandon 才留')
for _t in ('sprint', None, 'bogus'):
    _k, _r = mod.chaos_keep_tiles(SCATTER, _t)
    chk('A %s ⇒ 不留' % _t, not _k, '%d 张' % len(_k))
for _t in ('chase', 'abandon'):
    _k, _r = mod.chaos_keep_tiles(SCATTER, _t)
    chk('A %s ⇒ 留' % _t, bool(_k), '%s' % _r)

print('[B] 只留能碰的：对子优先，单张字牌最多 N 种')
_k, _r = mod.chaos_keep_tiles(PAIRY, 'chase')
_names = sorted(str(t) for t in _k)
chk('B1 字牌对子「东」被留', '东' in _names, _names)
chk('B2 幺九对子 1万 被留', '1万' in _names, _names)
chk('B3 幺九对子 9筒 被留', '9筒' in _names, _names)
_k2, _ = mod.chaos_keep_tiles(SCATTER, 'chase')
_hon_singles = [t for t in _k2 if t.suit == 'honor']
chk('B4 单张字牌不超过 CHAOS_KEEP_SINGLE_HONOR_MAX',
    len(_hon_singles) <= mod.CHAOS_KEEP_SINGLE_HONOR_MAX,
    '%d 种（上限 %d）' % (len(_hon_singles),
                         mod.CHAOS_KEEP_SINGLE_HONOR_MAX))

print('[C] 上限 CHAOS_KEEP_MAX 生效，超限时对子优先')
_k3, _ = mod.chaos_keep_tiles(PAIRY, 'chase')
chk('C1 留牌总数 <= CHAOS_KEEP_MAX',
    len(_k3) <= mod.CHAOS_KEEP_MAX,
    '%d 张（上限 %d）' % (len(_k3), mod.CHAOS_KEEP_MAX))
from collections import Counter as _C3
_c3 = _C3(PAIRY)
_n_pair = sum(1 for t in _k3 if _c3.get(t, 0) >= 2)
chk('C2 截断后仍以对子为主', _n_pair >= min(len(_k3), 2),
    '对子牌张 %d / 共 %d' % (_n_pair, len(_k3)))

print('[D] 短手牌（<11 张）不留')
_short = PAIRY[:9]
_k4, _r4 = mod.chaos_keep_tiles(_short, 'chase')
chk('D1 9 张手牌 ⇒ 不留', not _k4, _r4 or '(空)')
_k5, _r5 = mod.chaos_keep_tiles(PAIRY[:11], 'chase')
chk('D2 11 张手牌 ⇒ 留（边界在 11）', bool(_k5),
    '%d 张' % len(_k5))

print('[E] 开关 ZSMJ_CHAOS_KEEP=0 ⇒ 一个都不留')
_old = mod.CHAOS_KEEP_ON
try:
    mod.CHAOS_KEEP_ON = False
    _k6, _r6 = mod.chaos_keep_tiles(PAIRY, 'chase')
    chk('E1 关闭时不留', not _k6, _r6 or '(空)')
finally:
    mod.CHAOS_KEEP_ON = _old

print('[F] 接入点：真实决策里 sprint 空 / chase 非空（子进程各跑一次）')
import subprocess                                       # noqa: E402

_CHILD = r'''
import os,sys,threading
sys.path.insert(0, r"%s")
sys.path.insert(0, r"%s")
import bb_sim2
mod = bb_sim2.load_mod(None)
mod.START_TIER_ON = True   # 探针测机制，产品默认 False（政策位）
MT = mod.MahjongTile
SU = {'万':'man','筒':'pin','条':'sou'}
HON = '东南西北白发中'
def P(t):
    c = t[-1]
    if c in HON: return MT('honor', HON.index(c)+1)
    return MT(SU[c], int(t[:-1]))
box = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
app = box.app; app.root.withdraw()
for fn in ('_maybe_auto_play','_bump_rec_streak','_update_work_log',
           '_stop_meld_flash','_stop_analysis_loading',
           '_stop_mini_meld_flash','_render_meld_alert'):
    if hasattr(app, fn): setattr(app, fn, lambda *a, **k: None)
h = [P(x) for x in '1万 4万 7万 2筒 5筒 8筒 3条 6条 9条 东 南 西 北 白'.split()]
rv = {k: [] for k in ('east','south','west','north')}
tier = int(os.environ['TIER'])
def work():
    box._setup_seat('east', list(h), dict(rv), {'east': []}, None, (),
                    False, '东')
    app._round_start_shanten = tier
    app.tiles_left = 50
    app._smart_discard_analysis_core()
th = threading.Thread(target=work, daemon=True); th.start()
def w():
    if th.is_alive(): app.root.after(120, w)
    else: app.root.quit()
app.root.after(120, w); app.root.mainloop(); th.join(120)
tk = getattr(app, '_chaos_keep_cache', None) or {}
print('@@KEEP@@' + str(len(tk.get('keep') or ())))
'''


def _run_child(tier):
    env = dict(os.environ)
    env['ZSMJ_NO_LOCK'] = '1'
    env['TIER'] = str(tier)
    r = subprocess.run([sys.executable, '-X', 'utf8', '-c',
                        _CHILD % (ROOT, os.path.dirname(
                            os.path.abspath(__file__)))],
                       capture_output=True, text=True, encoding='utf-8',
                       errors='replace', env=env, cwd=ROOT, timeout=300)
    out = (r.stdout or '') + (r.stderr or '')
    m = re.search(r'@@KEEP@@(\d+)', out)
    return int(m.group(1)) if m else -1


_n_sprint = _run_child(3)
_n_chase = _run_child(5)
chk('F1 sprint 档真实决策 keep 为空', _n_sprint == 0, 'keep=%d' % _n_sprint)
chk('F2 chase 档真实决策 keep 非空', _n_chase > 0, 'keep=%d' % _n_chase)

print('[G] 源码：留牌只动 float_value，不碰危险度/向听/进张')
src = open(SRC, encoding='utf-8').read()
seg = src[src.find('# 【r58.44】搅局档留字牌'):
          src.find("float_value = float_value * 0.5")]
chk('G1 接入段存在', bool(seg))
chk('G2 只改 float_value（无 danger/shanten/ukeire 赋值）',
    ('danger_score =' not in seg and 'shanten_change =' not in seg
     and 'new_ukeire =' not in seg),
    '污染项：%s' % [w for w in ('danger_score =', 'shanten_change =',
                                'new_ukeire =') if w in seg])
chk('G3 缓存键含手牌指纹（不是只看张数）',
    "'hk'" in seg and 'hash(tuple(sorted' in seg)

print('[H] 三色同刻文案带依据')
_ty = [P(x) for x in '2万 2万 3万 3万 7筒 8筒 3条 3条 4条 4条 6条 7条'.split()]
_sc, _rt = mod.CompleteMahjongRecordEnhancedGUI._evaluate_big_yaku_strength(
    type('X', (), {})(), _ty, False, None) if False else (0, [])
# 用实例调用（需要 self 的其它方法），退化为直接检查源码里的格式
chk('H1 源码里三色同刻 route 带 detail',
    "_detail = '(%s,缺%s1)'" in src)
chk('H2 有降级路径（异常时 detail 为空串）',
    "routes.append('三色同刻' + _detail)" in src
    and '_detail = \'\'' in src)

print('[I] 三色同刻判定仍要求两色各 >=2')
chk('I1 判据 `pair_suits >= 2` 保留', 'if pair_suits >= 2:' in src)
_ty2 = [P(x) for x in '2万 2万 3万 3万 7筒 8筒 3条 3条 4条 4条 6条 7条'.split()]
app2 = mod.CompleteMahjongRecordEnhancedGUI.__new__(
    mod.CompleteMahjongRecordEnhancedGUI)
_s2, _r2 = app2._evaluate_big_yaku_strength(_ty2, False, None)
chk('I2 3万2/3条2 ⇒ 报三色同刻且带依据',
    any('三色同刻' in x and '3万2' in x and '3条2' in x for x in (_r2 or [])),
    _r2)
_ty3 = [P(x) for x in '2万 2万 3万 3万 7筒 8筒 3条 4条 5条 6条 7条 8条'.split()]
_s3, _r3 = app2._evaluate_big_yaku_strength(_ty3, False, None)
chk('I3 只有一色成块 ⇒ 不报三色同刻',
    not any('三色同刻' in x for x in (_r3 or [])), _r3)


print('[J] 动态档位 _dyn_tier')
# 【探针适配】产品 START_TIER_ON 默认 False（政策关闭）。J 段测 _dyn_tier
# 机制（它依赖 _start_tier()）⇒ 测期内 patch 开，汇总前还原。
_mod_st44 = mod.START_TIER_ON
mod.START_TIER_ON = True
_g = mod.CompleteMahjongRecordEnhancedGUI.__new__(
    mod.CompleteMahjongRecordEnhancedGUI)


def _dt(s0, sh, uk, wall):
    _g._round_start_shanten = s0
    _g._last_base_shanten = sh
    _g._last_base_ukeire = uk
    _g.tiles_left = wall
    return _g._dyn_tier()


chk('J1 起手5/当前5/进张40 ⇒ chase（不变）', _dt(5, 5, 40, 50) == 'chase')
chk('J2 起手5/当前1向听 ⇒ sprint（上调）', _dt(5, 1, 30, 50) == 'sprint')
chk('J3 起手5/当前5/进张6 ⇒ abandon（下沉）', _dt(5, 5, 6, 50) == 'abandon')
chk('J4 进张6 但牌山只剩10 ⇒ 不下沉', _dt(5, 5, 6, 10) == 'chase')
chk('J5 起手6/当前2向听 ⇒ chase（改善2档，不再 abandon）',
    _dt(6, 2, 30, 50) == 'chase')
chk('J6 起手6/当前4向听 ⇒ chase（改善2档）', _dt(6, 4, 30, 50) == 'chase')
chk('J7 起手3/进张6 ⇒ chase（下沉一档，不是 abandon）',
    _dt(3, 3, 6, 50) == 'chase')
chk('J8 起手未知(None) ⇒ 返回 None',
    _dt(None, 3, 30, 50) is None)
chk('J9 下沉最多一档（起手3 不会直接到 abandon）',
    _dt(3, 3, 0, 50) != 'abandon')
_oldd = mod.DYN_TIER_ON
try:
    mod.DYN_TIER_ON = False
    chk('J10 关掉 DYN_TIER ⇒ 退回起手档', _dt(5, 1, 30, 50) == 'chase')
finally:
    mod.DYN_TIER_ON = _oldd
chk('J11 源码：留牌消费点调 _dyn_tier',
    src.count('self._dyn_tier(') >= 1,
    '%d 处' % src.count('self._dyn_tier('))
# ★`_chaos_meld_ok` 必须用**起手档**，不许用 `_dyn_tier`★
# 否则"起手6、当前3"会被上调成 chase ⇒ 一手做不出来的牌被允许
# 无役副露（probe_r5838 E7 实锤）。这条守着那个边界。
_ck_seg = src[src.find('def _chaos_meld_ok'):
              src.find('def _chaos_meld_ok') + 6000]
chk('J12 `_chaos_meld_ok` 用起手档，不用 _dyn_tier',
    'tier = self._start_tier()' in _ck_seg
    and 'tier = self._dyn_tier' not in _ck_seg,
    'dyn 出现 %d 次' % _ck_seg.count('_dyn_tier('))

mod.START_TIER_ON = _mod_st44   # 还原产品真值
print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
