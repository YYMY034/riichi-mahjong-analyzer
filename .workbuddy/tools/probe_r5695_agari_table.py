# -*- coding: utf-8 -*-
"""【r56.95】Akagi 和了率表移植探针

来源：mahjong-helper `util/agari_rate.go` → Akagi `data/agari.rs`。
补给我们的能力：**绝对和率标度**（原来只有"和牌枚数"，而枚数 ≠ 和率：
同为 4 枚，无筋 1/9 与筋 5 差 3 倍以上）。

A 组  表数据（对齐 agari.rs 原值，含 Akagi 自带锚点）
B 组  牌型判定按**自家河**（与危险度按对手现物相反 —— 最容易搞错处）
C 组  单张和率（剩余枚数、字牌单骑/双碰、振听、宝牌、Suji19 空档退化）
D 组  整手平均和率（复合公式、两面折扣、已见张数影响）
E 组  接入立直链 ⑨（和率<15% 且枚数<=6 ⇒ 愚形；和率>=30% 不算愚形）
F 组  源码结构

夹具纪律：argv[1] 支持变异；`cls.__new__` 真实实例；隔离 auto_diag。
"""
import importlib.util
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')
_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
for _p in (ROOT, _SRC_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

spec = importlib.util.spec_from_file_location('zsmj_cur_r5695', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['zsmj_cur_r5695'] = CUR
spec.loader.exec_module(CUR)
CUR.auto_diag = lambda *a, **k: None

from mahjong_analyzer_complete import MahjongTile as MT

PASS = [0]
FAIL = [0]


def ck(name, cond, extra=''):
    if cond:
        PASS[0] += 1
        print('PASS  %s' % name)
    else:
        FAIL[0] += 1
        print('FAIL  %s   %s' % (name, extra))


CLS = CUR.CompleteMahjongRecordEnhancedGUI
g = CLS.__new__(CLS)

# ================= A 组：表数据 =================
print('===== A. 表数据（对齐 agari.rs）=====')
ck('A1 无筋5 四枚档 == 31.0',
   abs(CLS._AKAGI_AGARI[0][4] - 31.0) < 1e-9, CLS._AKAGI_AGARI[0][4])
ck('A2 无筋19 四枚档 == 54.0（原表峰值）',
   abs(CLS._AKAGI_AGARI[4][4] - 54.0) < 1e-9, CLS._AKAGI_AGARI[4][4])
ck('A3 筋19 四枚档 == 0.0（原表无数据）',
   abs(CLS._AKAGI_AGARI[10][4]) < 1e-9, CLS._AKAGI_AGARI[10][4])
ck('A4 筋19 三枚档 == 67.9',
   abs(CLS._AKAGI_AGARI[10][3] - 67.9) < 1e-9, CLS._AKAGI_AGARI[10][3])
ck('A5 字牌单骑 1 枚 == 47.5',
   abs(CLS._AKAGI_AGARI_HONOR_DANKI[1] - 47.5) < 1e-9)
ck('A6 字牌双碰 2 枚 == 52.0',
   abs(CLS._AKAGI_AGARI_HONOR_NON_DANKI[2] - 52.0) < 1e-9)
ck('A7 振听基准 == 5.9', abs(CLS._AKAGI_FURITEN_BASE - 5.9) < 1e-9)
ck('A8 两面折扣 == 0.91', abs(CLS._AKAGI_RYANMEN_MULTI - 0.91) < 1e-9)
ck('A9 13 个牌型档齐全',
   sorted(CLS._AKAGI_AGARI) == list(range(13)), sorted(CLS._AKAGI_AGARI))
# 单调性：同一牌型档，剩余越多和率越高
_mono = True
for _k, _arr in CLS._AKAGI_AGARI.items():
    for _i in range(1, len(_arr) - 1):
        if _arr[_i + 1] > 0 and _arr[_i] > 0 and _arr[_i + 1] < _arr[_i]:
            _mono = False
ck('A10 各档随剩余枚数单调递增', _mono)
# 核心事实：无筋 1/9 比筋 5 好和（这是"枚数≠和率"的证据）
ck('A11 无筋19 > 无筋5（同枚数下 1/9 更好和）',
   CLS._AKAGI_AGARI[4][4] > CLS._AKAGI_AGARI[0][4])

# ================= B 组：牌型判定按自家河 =================
print('===== B. 牌型判定（按自家河，与 risk 相反）=====')
for v, exp in ((1, 4), (2, 3), (3, 2), (4, 1), (5, 0), (6, 1),
               (7, 2), (8, 3), (9, 4)):
    ck('B1 %d万 空河 -> %d' % (v, exp),
       CLS._akagi_agari_type_by_river('man', v, set()) == exp)
ck('B2 自家打过6万 ⇒ 3万 变筋(8)',
   CLS._akagi_agari_type_by_river('man', 3, {6}) == 8)
ck('B2b 自家打过5万 ⇒ 2万 变筋(9)（r57.0 修 ±1 bug：筋伴是5不是1）',
   CLS._akagi_agari_type_by_river('man', 2, {5}) == 9)
ck('B2c 自家打过1万 ⇒ 2万 仍无筋(3)（旧 ±1 会误判成筋）',
   CLS._akagi_agari_type_by_river('man', 2, {1}) == 3)
ck('B2d 自家打过5万 ⇒ 8万 变筋(9)（±3 口径）',
   CLS._akagi_agari_type_by_river('man', 8, {5}) == 9)
ck('B2e 4万只打过1 ⇒ 半筋A(6)；只打过7 ⇒ 半筋B(7)（r57.0 A/B 精确）',
   CLS._akagi_agari_type_by_river('man', 4, {1}) == 6
   and CLS._akagi_agari_type_by_river('man', 4, {7}) == 7)
ck('B2f 6万只打过9 ⇒ 半筋A(6)；只打过3 ⇒ 半筋B(7)（与4万反向）',
   CLS._akagi_agari_type_by_river('man', 6, {9}) == 6
   and CLS._akagi_agari_type_by_river('man', 6, {3}) == 7)
ck('B3 自家打过6万 ⇒ 9万 变筋(10)',
   CLS._akagi_agari_type_by_river('man', 9, {6}) == 10)
ck('B4 自家打过2+8万 ⇒ 5万 两筋(11)',
   CLS._akagi_agari_type_by_river('man', 5, {2, 8}) == 11)
ck('B5 自家打过2万 ⇒ 5万 半筋(5)',
   CLS._akagi_agari_type_by_river('man', 5, {2}) == 5)
ck('B6 自家打过1+7万 ⇒ 4万 两筋(12)',
   CLS._akagi_agari_type_by_river('man', 4, {1, 7}) == 12)
ck('B7 自家打过4万 ⇒ 1万 变筋(10)',
   CLS._akagi_agari_type_by_river('man', 1, {4}) == 10)
# ★ 语义区分度：和率看自家河、危险度看对手现物 —— 同一张 3万，
# 我家河里有 6万 ⇒ 和率判筋(8)；但**对手现物**里没有 6万 ⇒ 危险度
# 仍判无筋(2)。若把自家河喂给危险度（v4 踩过的错）就会误判成筋。
_tt_agari = CLS._akagi_agari_type_by_river('man', 3, {6})
_tt_risk, _ = CLS._akagi_tile_type(MT('man', 3), [])
ck('B8 和率与危险度的判筋依据不同（语义区分度）',
   _tt_agari == 8 and _tt_risk == 2,
   'agari=%r risk=%r' % (_tt_agari, _tt_risk))

# ================= C 组：单张和率 =================
print('===== C. 单张和率 =====')
ck('C1 无筋5 剩1枚 == 11.8',
   abs(CLS._akagi_agari_of_tile(MT('man', 5), 1, 0) - 11.8) < 1e-9)
ck('C2 无筋5 剩4枚 == 31.0',
   abs(CLS._akagi_agari_of_tile(MT('man', 5), 4, 0) - 31.0) < 1e-9)
ck('C3 剩0枚 => 0.0',
   CLS._akagi_agari_of_tile(MT('man', 5), 0, 0) == 0.0)
ck('C4 筋19 剩4枚 ⇒ 退化到 67.9（不返回 0）',
   abs(CLS._akagi_agari_of_tile(MT('man', 1), 4, 10) - 67.9) < 1e-6,
   CLS._akagi_agari_of_tile(MT('man', 1), 4, 10))
ck('C5 字牌单骑 剩1枚 == 47.5',
   abs(CLS._akagi_agari_of_tile(MT('honor', 5), 1, 'danki') - 47.5) < 1e-9)
ck('C6 字牌双碰 剩2枚 == 52.0',
   abs(CLS._akagi_agari_of_tile(MT('honor', 5), 2, 'non_danki') - 52.0) < 1e-9)
# 振听：只看枚数，与牌型无关
_f1 = CLS._akagi_agari_of_tile(MT('man', 5), 2, 0, is_furiten=True)
_f2 = CLS._akagi_agari_of_tile(MT('man', 1), 2, 10, is_furiten=True)
ck('C7 振听和率与牌型无关（只看枚数）', abs(_f1 - _f2) < 1e-9,
   '%.4f vs %.4f' % (_f1, _f2))
_exp_f = 5.9 + 5.9 - 5.9 * 5.9 / 100.0
ck('C8 振听 2 枚复合 == %.4f' % _exp_f, abs(_f1 - _exp_f) < 1e-6, _f1)
# 宝牌乘数
_n = CLS._akagi_agari_of_tile(MT('man', 5), 2, 0)
_d = CLS._akagi_agari_of_tile(MT('man', 5), 2, 0, is_dora=True)
ck('C9 宝牌乘 26/38', abs(_d - _n * 26.0 / 38.0) < 1e-9,
   '%.4f vs %.4f' % (_d, _n * 26.0 / 38.0))

# ================= D 组：整手平均和率 =================
print('===== D. 整手平均和率 =====')
_r2 = g._akagi_agari_rate([MT('man', 3), MT('man', 6)])
ck('D1 两面 3万/6万 全活 > 嵌张单张', _r2 > 31.0, _r2)
# 复合公式：1-(1-r1)(1-r2)，再乘两面折扣
# ★ 两侧档位不同：3万=无筋37(type 2, 36.8)，6万=无筋46(type 1, 31.0)
_v3 = CLS._AKAGI_AGARI[2][4]     # 3万 无筋37
_v6 = CLS._AKAGI_AGARI[1][4]     # 6万 无筋46
_raw = _v3 + _v6 - _v3 * _v6 / 100.0
_exp = _raw * 0.91
ck('D2 两面复合公式 = 1-(1-r1)(1-r2) 再 ×0.91',
   abs(_r2 - _exp) < 1e-6, 'got=%.4f exp=%.4f' % (_r2, _exp))
# 已见 3 张 ⇒ 只剩 1 枚 ⇒ 和率降到 1 枚档
_r3 = g._akagi_agari_rate([MT('man', 3), MT('man', 6)],
                          known_ct={MT('man', 3): 3})
ck('D3 3万已见3张 ⇒ 和率下降', _r3 < _r2, 'full=%.2f seen3=%.2f' % (_r2, _r3))
# 跨花色双碰不乘两面折扣
_r4 = g._akagi_agari_rate([MT('man', 3), MT('pin', 3)])
_v = CLS._AKAGI_AGARI[2][4]
ck('D4 异色双碰无两面折扣', abs(_r4 - (_v + _v - _v * _v / 100.0)) < 1e-6,
   _r4)
ck('D5 空 waits => 0.0', g._akagi_agari_rate([]) == 0.0)
ck('D6 全空待牌(剩0枚) => 0.0',
   g._akagi_agari_rate([MT('man', 3)],
                       known_ct={MT('man', 3): 4}) == 0.0)

# ================= E 组：接入立直链 ⑨ =================
print('===== E. 立直链 ⑨ 双口径 =====')
_src = io.open(SRC, encoding='utf-8').read()
ck('E1 ⑨ 已接和率（_akagi_agari_rate 调用）',
   '_ar = self._akagi_agari_rate(' in _src)
# 【r58.29】消费点从 `_ar` 改为 `_ar_eff`（折价已撤回，两者相等；
# 但保留 `_ar_eff` 这个名字是为了将来加别的修正时不破坏下游）。
ck('E2 和率 <15 且枚数<=6 ⇒ 愚形',
   '_ar_eff < 15.0 and wc <= 6' in _src or '_ar < 15.0 and wc <= 6' in _src)
ck('E3 和率算不出时退回原 wc<=4',
   '_bad_shape = (wc <= 4)' in _src)
ck('E4 理由行含期望和率', '期望和率仅' in _src)
# ★ E5 单骑/双碰豁免：只有一种待牌形时仍走原 wc<=4 判据 ★
# 为什么必须有这条：字牌单骑 1 枚的和率是 47.5%（字牌好切），
# 若不豁免，单骑形会被判成"好形"而不给 ⚠️ —— 与 AE3 用例直接冲突，
# 也与"立直后改不了听"的实战认知相反。
ck('E5 单一待牌形（单骑）保留原 wc<=4 判据',
   '_n_wait_kinds <= 1' in _src and '_bad_shape = (wc <= 4)' in _src)

# ================= F 组：源码结构 =================
print('===== F. 源码结构 =====')
import ast as _ast
_tree = _ast.parse(_src)
_cls = next((n for n in _tree.body
             if isinstance(n, _ast.ClassDef)
             and n.name == 'CompleteMahjongRecordEnhancedGUI'), None)
_direct = set(x.name for x in (_cls.body if _cls else [])
              if isinstance(x, _ast.FunctionDef))
ck('F1 四个和率方法都是类直接子节点',
   {'_akagi_agari_type_by_river', '_akagi_agari_of_tile',
    '_akagi_agari_rate'} <= _direct,
   'missing=%r' % ({'_akagi_agari_type_by_river', '_akagi_agari_of_tile',
                    '_akagi_agari_rate'} - _direct,))
ck('F2 表是类常量 _AKAGI_AGARI',
   any(isinstance(x, _ast.Assign)
       and any(getattr(t, 'id', '') == '_AKAGI_AGARI'
               for t in x.targets)
       for x in (_cls.body if _cls else [])))

print()
print('===== 结果：%d PASS / %d FAIL =====' % (PASS[0], FAIL[0]))
sys.exit(1 if FAIL[0] else 0)
