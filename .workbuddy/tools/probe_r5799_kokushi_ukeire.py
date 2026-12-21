# -*- coding: utf-8 -*-
"""r57.99 探针：国士無双 不许污染「进张」

实盘（`auto_debug_20261101.log` 23:12:24，用户原话「为什么这么多字牌不出，
要把条都出了」）：

    手牌 `东 南南 西 白 发 中中 1万2万4万 1筒5筒5条`（8 张字牌、14 张）
    引擎连打 5条、2条 —— 把仅有的两张条子全扔了。

根因（引擎自己的函数，同一手牌）：

    打哪张           国士参与(旧)   国士屏蔽(反事实)
    2万/4万/5筒/5条      47              27
    东/西/白/发          27              27

那 +20 张正是缺的 5 种幺九（9万/9筒/1条/9条/北 各 4 枚）。
`_calculate_shanten_exact` 取 min(标准形,七对子,国士)，8 种幺九 ⇒ 国士 4 向听
⇒ 每摸一种缺的幺九都被算成"进张"，字牌被系统性高估。

断言：
  A 实盘那手：打 5条 不再是 47；数字牌与字牌打平
  B 开关关掉 ⇒ 回到旧口径（打 5条 = 47）—— 证明开关真的接线
  C 真国士（国士严格最快）⇒ 国士摸新种**仍要**计入（别把功能砍死）
  D 国士慢 >=1 档的普通手 ⇒ 开关开/关结果**逐项相同**（零副作用）
  E 破对（打南/打中）会让国士成为唯一最快路线 ⇒ 走 C 分支而不是 A 分支
"""
import importlib
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, PROJ)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  PASS %s' % name)
    else:
        print('  FAIL %s  %s' % (name, detail))
        FAILS.append(name)


def load(env_val=None):
    """重新导入模块，可覆盖 ZSMJ_KOKUSHI_UKEIRE。"""
    if env_val is None:
        os.environ.pop('ZSMJ_KOKUSHI_UKEIRE', None)
    else:
        os.environ['ZSMJ_KOKUSHI_UKEIRE'] = str(env_val)
    for k in [k for k in list(sys.modules) if '日麻记牌器' in k]:
        del sys.modules[k]
    mod = importlib.import_module('日麻记牌器增强版')
    cls = None
    for n in dir(mod):
        o = getattr(mod, n)
        if isinstance(o, type) and hasattr(o, '_count_ukeire'):
            cls = o
            break
    return mod, cls.__new__(cls)


SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def hand(mod, spec):
    out = []
    for tok in spec.split():
        suit = SUIT[tok[-1]]
        for ch in tok[:-1]:
            out.append(mod.MahjongTile(suit, int(ch) or 5))
    return out


SUIT_BACK = {'man': 'm', 'pin': 'p', 'sou': 's', 'honor': 'z'}


def tkey(tile):
    """MahjongTile -> '5s' / '1z'（与夹具 spec 同一套写法）"""
    return '%d%s' % (tile.value, SUIT_BACK[tile.suit])


def table(inst, h14, mod):
    """{打出牌: (向听, 进张)}"""
    res = {}
    seen = set()
    for i, d in enumerate(h14):
        k = tkey(d)
        if k in seen:
            continue
        seen.add(k)
        h13 = list(h14)
        h13.pop(i)
        res[k] = (inst._calculate_shanten_exact(list(h13)),
                  inst._count_ukeire(list(h13)))
    return res


print('=' * 74)
print('r57.99 国士無双 不许污染「进张」')
print('=' * 74)

mod, inst = load(None)
ck('A0 KOKUSHI_UKEIRE_STRICT 默认开', mod.KOKUSHI_UKEIRE_STRICT is True,
   'got=%r' % (mod.KOKUSHI_UKEIRE_STRICT,))

print('\nA 实盘那手（东 南南 西 白 发 中中 1万2万4万 1筒5筒5条）')
H = hand(mod, '1z 2z 2z 3z 5z 6z 7z 7z 1m 2m 4m 1p 5p 5s')
t = table(inst, H, mod)
for k in ('5s', '2m', '4m', '5p', '3z', '1z', '5z', '6z'):
    ck('A1 打%-4s 进张 = 27（旧口径 47 的那批已回落）' % k,
       t[k][1] == 27, 'got=%r' % (t[k],))
ck('A2 打5条 与 打西 现在打平（不再被国士拉开 20 张）',
   t['5s'][1] == t['3z'][1], '5s=%r 3z=%r' % (t['5s'], t['3z']))
_flat = [k for k, v in t.items() if v[1] == 27]
ck('A3 至少 8 个候选打平 27（旧口径下只有 4 个能到 47）',
   len(_flat) >= 8, 'flat=%r' % (_flat,))
ck('A4 打5条 向听仍 4（本改动只动进张，不动向听）',
   t['5s'][0] == 4, 'got=%r' % (t['5s'],))

print('\nB 开关关掉 ⇒ 回旧口径（证明开关真的接线）')
mod_old, inst_old = load(0)
ck('B0 KOKUSHI_UKEIRE_STRICT=False', mod_old.KOKUSHI_UKEIRE_STRICT is False,
   'got=%r' % (mod_old.KOKUSHI_UKEIRE_STRICT,))
H_old = hand(mod_old, '1z 2z 2z 3z 5z 6z 7z 7z 1m 2m 4m 1p 5p 5s')
t_old = table(inst_old, H_old, mod_old)
ck('B1 旧口径下 打5条 = 47（国士虚高的原样）', t_old['5s'][1] == 47,
   'got=%r' % (t_old['5s'],))
ck('B2 旧口径下 打西 = 27（国士不参与那一侧）', t_old['3z'][1] == 27,
   'got=%r' % (t_old['3z'],))

print('\nC 真国士：国士严格最快时，摸新种必须照旧计入')
mod2, inst2 = load(None)
# 10 种幺九 + 3 张废牌 ⇒ 国士 3 向听，标准形/七对子都更远
H2 = hand(mod2, '1z 2z 3z 5z 6z 7z 1m 9m 1p 9p 2m 4m 6m')
_c = inst2._hand_to_counts(H2)
_kok2 = inst2._calc_kokushi_shanten(_c, len(H2))
_std2 = inst2._calc_standard_shanten_exact(_c)
_chi2 = 6 - sum(1 for x in _c if x >= 2) + max(0, 7 - sum(1 for x in _c if x >= 1))
ck('C1 夹具确实由国士主导（国士 %d < min(标准 %d, 七对 %d)）'
   % (_kok2, _std2, _chi2), _kok2 < min(_std2, _chi2),
   'kok=%d std=%d chi=%d' % (_kok2, _std2, _chi2))
_uk2 = inst2._count_ukeire(list(H2))
ck('C2 国士主导时进张 > 0（没被误杀成 0）', _uk2 > 0, 'got=%d' % _uk2)
# 关掉开关后应当一模一样（这条分支根本不该被 STRICT 影响）
mod3, inst3 = load(0)
H3 = hand(mod3, '1z 2z 3z 5z 6z 7z 1m 9m 1p 9p 2m 4m 6m')
_uk3 = inst3._count_ukeire(list(H3))
ck('C3 国士主导时，开关开/关结果相同（STRICT 不该动这条路线）',
   _uk2 == _uk3, 'strict=%d old=%d' % (_uk2, _uk3))

print('\nD 普通手零副作用（国士慢 >=1 档 ⇒ 不进细查分支）')
CASES = [
    '123m 456m 789m 123p 55s 9s',        # 14 张、标准形 0
    '1m 2m 4m 5m 7m 8m 3p 4p 6p 7p 2s 5s 8s 9s',
    '2m 3m 5m 6m 8m 2p 3p 5p 6p 8p 3s 5s 7s 9s',
]
_same = True
_detail = []
for spec in CASES:
    ha = hand(mod2, spec)
    hb = hand(mod3, spec)
    ra = table(inst2, ha, mod2)
    rb = table(inst3, hb, mod3)
    if ra != rb:
        _same = False
        _detail.append((spec, ra, rb))
ck('D1 三手普通牌，开关开/关 逐项相同（向听+进张）', _same, '%r' % (_detail,))

print('\nE 破对 ⇒ 国士成为唯一最快路线（走 C 分支，不是 A 分支）')
# 打南 会拆掉南南对子：标准形/七对子退到 5，国士仍 4 ⇒ 国士严格最快
_h13 = hand(mod2, '1z 2z 3z 5z 6z 7z 7z 1m 2m 4m 1p 5p 5s')
_c = inst2._hand_to_counts(_h13)
_kok = inst2._calc_kokushi_shanten(_c, len(_h13))
_std = inst2._calc_standard_shanten_exact(_c)
_chi = 6 - sum(1 for x in _c if x >= 2) + max(0, 7 - sum(1 for x in _c if x >= 1))
ck('E1 打南后 国士(%d) 严格快于 min(标准%d,七对%d)' % (_kok, _std, _chi),
   _kok < min(_std, _chi), 'kok=%d std=%d chi=%d' % (_kok, _std, _chi))
ck('E2 该手进张 = 旧口径（国士摸新种照算）',
   inst2._count_ukeire(list(_h13)) == inst3._count_ukeire(list(_h13)),
   'strict=%d old=%d' % (inst2._count_ukeire(list(_h13)),
                         inst3._count_ukeire(list(_h13))))

print('\n' + '=' * 74)
if FAILS:
    print('❌ %d 项失败：%s' % (len(FAILS), FAILS))
    sys.exit(1)
print('✅ ALL PASS')
