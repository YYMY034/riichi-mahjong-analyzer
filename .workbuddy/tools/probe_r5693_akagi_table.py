# -*- coding: utf-8 -*-
"""【r57.0】Akagi 统计表移植探针（上游 19 巡 × 19 档全保真版）

背景：r56.99 审计发现移植表有 3 列抄错（turn=12 col1↔col3 互换、col4
误用 NoSuji5），且分类只有 8 档（2/8 用 ±1、4/5/6 无半筋/双筋、字牌
一律 NoSuji19、巡目只有 6 个锚点插值）。r57.0 按用户拍板
"修表 + 上游分类全保真"重写为上游原值：
  · `_AKAGI_RISK` = 19 巡 × 19 档（与 mahjong-helper util/risk_data.go
    的 RiskRate 逐格一致，含注释里的单测锚点）
  · `_AKAGI_TTT` / `_AKAGI_HTT` = TileTypeTable / HonorTileType 原表
  · `_AKAGI_DORA_MULTI` = FixedDoraRiskRateMulti 原式 19 个
  · `_akagi_calc_low27` = calcLowRiskTiles27（现物 + 6 条断档推断）
  · `_akagi_visible34` = 我方暗手 + 全部河 + 全部副露
  · `_akagi_deal_in_rate` = CalculateRiskTiles34 base 循环（含 5断⇒37
    安牌筋、1/9 壁零化、doraMulti 乘方）；**未含** NC/DNC/早外/打点缩放

A 组  表数据完整性（19 巡 × 19 档，数值对齐上游 risk_data.go）
B 组  巡目取值（clamp[1,19]，**不插值**）
C 组  牌型判定（19 档：无筋/筋/半筋/双筋 ±3、字牌役/客×剩余、现物）
D 组  放铳率取值（多对手 max、分牌型宝牌乘方、现物归零、5断、1/9壁）
E 组  接入评分链（危险度兜底只在 danger_score<6 时生效，不抬 6）
F 组  源码结构

夹具纪律：`cls.__new__` 真实实例；隔离 auto_diag；argv[1] 支持变异。
"""
import ast as _ast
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

spec = importlib.util.spec_from_file_location('zsmj_cur_r570', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['zsmj_cur_r570'] = CUR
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


def parse(s):
    out = []
    for tok in s.split():
        suit = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}[tok[-1]]
        for c in tok[:-1]:
            out.append(MT(suit, int(c)))
    return out


CLS = CUR.CompleteMahjongRecordEnhancedGUI
src_text = io.open(SRC, encoding='utf-8').read()

# ================= A 组：表数据完整性 =================
print('===== A. 表数据（对齐上游 util/risk_data.go RiskRate）=====')
ck('A1 turn=9 NoSuji5 == 12.8（上游注释单测锚点）',
   abs(CLS._AKAGI_RISK[9][0] - 12.8) < 1e-9, CLS._AKAGI_RISK[9][0])
ck('A2 turn=9 Suji19 == 1.8（上游注释单测锚点）',
   abs(CLS._AKAGI_RISK[9][10] - 1.8) < 1e-9, CLS._AKAGI_RISK[9][10])
ck('A3 turn=18 NoSuji5 == 24.7',
   abs(CLS._AKAGI_RISK[18][0] - 24.7) < 1e-9, CLS._AKAGI_RISK[18][0])
ck('A4 19 档巡目齐全（1..19，取消 6 锚点插值）',
   sorted(CLS._AKAGI_RISK) == list(range(1, 20)), sorted(CLS._AKAGI_RISK))
ck('A4b turn=19 NoSuji5 == 27.5（原表最后一行）',
   abs(CLS._AKAGI_RISK[19][0] - 27.5) < 1e-9, CLS._AKAGI_RISK[19][0])
# 修表锚点：turn=12 col1↔col3 互换（旧表 col1=10.6 / col3=16.3）
ck('A5 修表：turn=12 NoSuji46 == 16.3（旧表误抄 10.6）',
   abs(CLS._AKAGI_RISK[12][1] - 16.3) < 1e-9, CLS._AKAGI_RISK[12][1])
ck('A5b 修表：turn=12 NoSuji28 == 10.6（旧表误抄 16.3）',
   abs(CLS._AKAGI_RISK[12][3] - 10.6) < 1e-9, CLS._AKAGI_RISK[12][3])
ck('A5c 修表：turn=12 NoSuji19 == 9.4（旧表误抄 16.0）',
   abs(CLS._AKAGI_RISK[12][4] - 9.4) < 1e-9, CLS._AKAGI_RISK[12][4])
# 单调性：无筋 5 随巡目递增（表本身的物理约束）
_mono = all(CLS._AKAGI_RISK[a][0] < CLS._AKAGI_RISK[b][0]
            for a, b in zip(range(1, 19), range(2, 20)))
ck('A6 NoSuji5 随巡目单调递增', _mono)
# 同巡目内：无筋5 > 筋19（信息量核心）
ck('A7 同巡目 无筋 > 筋',
   all(v[0] > v[10] for v in CLS._AKAGI_RISK.values()),
   [v[0] - v[10] for v in CLS._AKAGI_RISK.values()])
# 每行 19 列（列数错位会静默错档）
ck('A8 每行恰 19 列', all(len(v) == 19 for v in CLS._AKAGI_RISK.values()),
   [len(v) for v in CLS._AKAGI_RISK.values()])
# 19 档乘数（上游 FixedDoraRiskRateMulti 原式 14.9/12.8*78/58 ...）
ck('A9 DORA_MULTI 19 档首值 = 1.5655（原式 14.9/12.8*78/58）',
   abs(CLS._AKAGI_DORA_MULTI[0] - 14.9 / 12.8 * 78 / 58) < 5e-5,
   CLS._AKAGI_DORA_MULTI[0])
ck('A10 DORA_MULTI 恰 19 个', len(CLS._AKAGI_DORA_MULTI) == 19,
   len(CLS._AKAGI_DORA_MULTI))
# TTT / HTT 原表（上游 TileTypeTable：1/2/3、7/8/9 行只有 2 列 —— 索引是
# 单比特 0/1；4/5/6 行 4 列 —— 索引是 ±3 两侧组合 0..3）
ck('A11 TTT 9 行，列数 2/2/2/4/4/4/2/2/2（上游原表结构）',
   [len(r) for r in CLS._AKAGI_TTT] == [2, 2, 2, 4, 4, 4, 2, 2, 2],
   [len(r) for r in CLS._AKAGI_TTT])
ck('A11b TTT 逐值 = 上游 tileType 编号',
   CLS._AKAGI_TTT == [[4, 10], [3, 9], [2, 8], [1, 7, 6, 12],
                      [0, 5, 5, 11], [1, 6, 7, 12], [2, 8], [3, 9],
                      [4, 10]],
   CLS._AKAGI_TTT)
ck('A12 HTT = [[18,17,16,16],[15,14,13,13]]（上游 HonorTileType）',
   CLS._AKAGI_HTT == [[18, 17, 16, 16], [15, 14, 13, 13]], CLS._AKAGI_HTT)

# ================= B 组：巡目取值（不插值） =================
print('===== B. 巡目取值（clamp[1,19]，取消插值）=====')
r1 = CLS._akagi_risk_row(1)
ck('B1 turn=1 取原值 5.7', abs(r1[0] - 5.7) < 1e-9, r1[0])
r0 = CLS._akagi_risk_row(0)
ck('B2 turn=0 clamp 到 1', abs(r0[0] - 5.7) < 1e-9, r0[0])
r99 = CLS._akagi_risk_row(99)
ck('B3 turn=99 clamp 到 19', abs(r99[0] - 27.5) < 1e-9, r99[0])
# ★ 区分度：直接调 `_akagi_risk_row` 内层 clamp。
# 外层 for 循环兜底对越界巡目也给第 19 档 ⇒ 行为无差异，只能靠
# "负数巡目与 turn=1 同值" + 源码级断言双保险。
r_neg = CLS._akagi_risk_row(-5)
ck('B2b turn=-5 与 turn=1 同值（负数也 clamp）',
   abs(r_neg[0] - r1[0]) < 1e-9, 'neg=%.4f vs 1=%.4f' % (r_neg[0], r1[0]))
# 取消插值后，中间巡目取**上游原值**（旧版 3 巡插值成 7.55，上游原值 7.7）
r3 = CLS._akagi_risk_row(3)
ck('B4 turn=3 取上游原值 7.7（不是插值 7.55）',
   abs(r3[0] - 7.7) < 1e-9, r3[0])
r7 = CLS._akagi_risk_row(7)
ck('B5 turn=7 取上游原值 11.0（不是插值 11.1）',
   abs(r7[0] - 11.0) < 1e-9, r7[0])
ck('B6 内层 clamp 表达式存在（min(19,...)，非 min(18,...)）',
   't = max(1, min(19, int(turn or 1)))' in src_text)
# 返回副本（调用方改行不能污染表）
_rb = CLS._akagi_risk_row(9)
_rb[0] = -999.0
ck('B7 返回 list 副本（改返回值不污染表）',
   abs(CLS._akagi_risk_row(9)[0] - 12.8) < 1e-9)

# ================= C 组：牌型判定（19 档） =================
print('===== C. 牌型判定（上游 TileTypeTable ±3）=====')
# 无现物 ⇒ 无筋列 0..4（前 5 列即 NoSuji5/46/37/28/19）
for v, expect in ((1, 4), (2, 3), (3, 2), (4, 1), (5, 0), (6, 1),
                  (7, 2), (8, 3), (9, 4)):
    tt, gb = CLS._akagi_tile_type(MT('man', v), [])
    ck('C1 %d万 无现物 -> type=%d' % (v, expect), tt == expect and not gb,
       'tt=%r gb=%r' % (tt, gb))

# ±3 筋语义（旧版 2/8 用 ±1 是 bug）：2/8 的筋伴牌是 5，不是 1/9
tt2a, _ = CLS._akagi_tile_type(MT('man', 2), [MT('man', 5)])
ck('C2a 2万：对手打过 5 ⇒ 筋2 Suji28(=9)', tt2a == 9, tt2a)
tt2b, _ = CLS._akagi_tile_type(MT('man', 2), [MT('man', 1)])
ck('C2b 2万：对手打过 1 ⇒ 仍无筋2(=3)（±1 bug 会误判成筋）',
   tt2b == 3, tt2b)
tt8a, _ = CLS._akagi_tile_type(MT('man', 8), [MT('man', 5)])
ck('C2c 8万：对手打过 5 ⇒ 筋8 Suji28(=9)', tt8a == 9, tt8a)
# 1/9 的筋是 4/6；3/7 的筋是 6/4
tt1a, _ = CLS._akagi_tile_type(MT('man', 1), [MT('man', 4)])
ck('C2d 1万：对手打过 4 ⇒ 筋1 Suji19(=10)', tt1a == 10, tt1a)
tt9a, _ = CLS._akagi_tile_type(MT('man', 9), [MT('man', 6)])
ck('C2e 9万：对手打过 6 ⇒ 筋9 Suji19(=10)', tt9a == 10, tt9a)
tt3a, _ = CLS._akagi_tile_type(MT('man', 3), [MT('man', 6)])
ck('C2f 3万：对手打过 6 ⇒ 筋3 Suji37(=8)', tt3a == 8, tt3a)
tt7a, _ = CLS._akagi_tile_type(MT('man', 7), [MT('man', 4)])
ck('C2g 7万：对手打过 4 ⇒ 筋7 Suji37(=8)', tt7a == 8, tt7a)

# 4/5/6 半筋与双筋（旧版 8 档完全没有的维度）
tt4a, _ = CLS._akagi_tile_type(MT('man', 4), [MT('man', 1)])
ck('C3a 4万：只打过 1 ⇒ 半筋46A(=6)', tt4a == 6, tt4a)
tt4b, _ = CLS._akagi_tile_type(MT('man', 4), [MT('man', 7)])
ck('C3b 4万：只打过 7 ⇒ 半筋46B(=7)', tt4b == 7, tt4b)
tt4c, _ = CLS._akagi_tile_type(MT('man', 4), [MT('man', 1), MT('man', 7)])
ck('C3c 4万：1和7都打过 ⇒ 双筋46(=12)', tt4c == 12, tt4c)
tt6a, _ = CLS._akagi_tile_type(MT('man', 6), [MT('man', 9)])
ck('C3d 6万：只打过 9 ⇒ 半筋46A(=6)（4/6 对称反向）', tt6a == 6, tt6a)
tt5a, _ = CLS._akagi_tile_type(MT('man', 5), [MT('man', 2)])
ck('C3e 5万：只打过 2 ⇒ 半筋5(=5)', tt5a == 5, tt5a)
tt5b, _ = CLS._akagi_tile_type(MT('man', 5), [MT('man', 2), MT('man', 8)])
ck('C3f 5万：2和8都打过 ⇒ 双筋5(=11)', tt5b == 11, tt5b)

# 字牌：役牌/客风 × 剩余张数（旧版一律 type=4 是错档）
_WHITE = MT('honor', 5)
tth4, gbh4 = CLS._akagi_tile_type(_WHITE, [], None, 2, 3)
ck('C4a 白（役牌）剩4 ⇒ YakuHaiL3(=13)',
   tth4 == 13 and not gbh4, 'tt=%r gb=%r' % (tth4, gbh4))
_lf2 = [4] * 34
_lf2[27 + 5 - 1] = 2
tth2, _ = CLS._akagi_tile_type(_WHITE, [], _lf2, 2, 3)
ck('C4b 白剩2 ⇒ YakuHaiL2(=14)', tth2 == 14, tth2)
_lf1 = [4] * 34
_lf1[27 + 5 - 1] = 1
tth1, _ = CLS._akagi_tile_type(_WHITE, [], _lf1, 2, 3)
ck('C4c 白剩1 ⇒ YakuHaiL1(=15)', tth1 == 15, tth1)
_lf0 = [4] * 34
_lf0[27 + 5 - 1] = 0
tth0, gbh0 = CLS._akagi_tile_type(_WHITE, [], _lf0, 2, 3)
ck('C4d 白4张全可见 ⇒ (None, True) 零风险',
   tth0 is None and gbh0 is True, 'tt=%r gb=%r' % (tth0, gbh0))
# 场风/自风判定
ttE1, _ = CLS._akagi_tile_type(MT('honor', 1), [], None, 2, 3)
ck('C4e 东：场风南+自风西 ⇒ 客风 OtakazeL3(=16)', ttE1 == 16, ttE1)
ttE2, _ = CLS._akagi_tile_type(MT('honor', 1), [], None, 1, 3)
ck('C4f 东：场风就是东 ⇒ 役牌 YakuHaiL3(=13)', ttE2 == 13, ttE2)
ttE3, _ = CLS._akagi_tile_type(MT('honor', 3), [], None, 2, 3)
ck('C4g 西：就是对家自风 ⇒ 役牌(=13)', ttE3 == 13, ttE3)
ttE4, _ = CLS._akagi_tile_type(MT('honor', 4), [], None, 1, 2)
ck('C4h 北：非场风非自风 ⇒ 客风(=16)（三麻路径）', ttE4 == 16, ttE4)

# 现物本身 ⇒ (None, True)
tt6, gb6 = CLS._akagi_tile_type(MT('man', 6), [MT('man', 6)])
ck('C5 对手现物 ⇒ (None, True)', tt6 is None and gb6 is True,
   'tt=%r gb=%r' % (tt6, gb6))

# ★ 语义区分度：必须只看**对手现物**，不能看我方河 ★
# 若把"我方河"当输入（v4 踩过的错），6万 在我河时 3万 会被误判成筋。
tt3b, _ = CLS._akagi_tile_type(MT('man', 3), [])
ck('C6 无对手现物时 3万 不得判筋（语义区分度）', tt3b == 2, tt3b)

# ================= D 组：放铳率取值 =================
print('===== D. 放铳率取值 =====')


class _TM:
    def __init__(self, me=3):
        self._me = me

    def get_my_position(self):
        return self._me


def mkinst(profiles, dora=None, me=3, rw='东', dealer=0):
    """profiles: {pos: {'n_discard': n, 'safe_tiles': [...]}}"""
    g = CLS.__new__(CLS)
    g.turn_manager = _TM(me)
    g.player_hands = {0: [], 1: [], 2: [], 3: []}
    g.player_melds = {0: [], 1: [], 2: [], 3: []}
    g.public_discards = {p: [] for p in (0, 1, 2, 3)}
    g.riichi_players = set()
    g.is_sanma = False
    g.current_dora_indicators = dora or []
    g._mc_cache = None
    g._mc_hold = {}
    g._mc_promoted = {}
    g._read_opponent_profile = lambda pos: profiles.get(
        pos, {'n_discard': 0, 'safe_tiles': []})
    g._get_current_dora_tiles = lambda: list(dora or [])
    g._update_work_log = lambda *a, **k: None
    g.round_wind_var = _TM(rw)
    g._dealer_seat = dealer
    g._seat_wind_cn = lambda p: {0: '东', 1: '南', 2: '西', 3: '北'}[p]
    return g


# 三个对手都是 9 巡、无现物 ⇒ 无筋5 = 12.8
g1 = mkinst({0: {'n_discard': 9, 'safe_tiles': []},
             1: {'n_discard': 9, 'safe_tiles': []},
             2: {'n_discard': 9, 'safe_tiles': []}})
rate = g1._akagi_deal_in_rate(MT('man', 5))
ck('D1 9巡无现物 5万 ⇒ 12.8', rate is not None and abs(rate - 12.8) < 1e-6,
   rate)

# 对手 0 有 5万现物 ⇒ 5万 对他 0 风险，但取 max ⇒ 仍 12.8（另两家）
g2 = mkinst({0: {'n_discard': 9, 'safe_tiles': [MT('man', 5)]},
             1: {'n_discard': 9, 'safe_tiles': []},
             2: {'n_discard': 9, 'safe_tiles': []}})
rate2 = g2._akagi_deal_in_rate(MT('man', 5))
ck('D2 一家现物但另两家无 ⇒ 仍取 max 12.8',
   rate2 is not None and abs(rate2 - 12.8) < 1e-6, rate2)

# 三家全是现物 ⇒ 0.0（确定安全，注意是 0.0 不是 None）
g3 = mkinst({p: {'n_discard': 9, 'safe_tiles': [MT('man', 5)]}
             for p in (0, 1, 2)})
rate3 = g3._akagi_deal_in_rate(MT('man', 5))
ck('D3 三家全现物 ⇒ 0.0（非 None）',
   rate3 is not None and abs(rate3) < 1e-9, rate3)

# 分牌型宝牌乘数（旧版平乘 1.5）：5万=无筋5 ⇒ DORA_MULTI[0]
g4 = mkinst({p: {'n_discard': 9, 'safe_tiles': []} for p in (0, 1, 2)},
            dora=[MT('man', 5)])
rate4 = g4._akagi_deal_in_rate(MT('man', 5))
ck('D4 5万是宝牌 ⇒ 12.8 × DORA_MULTI[0] = 20.0384（不是 ×1.5）',
   rate4 is not None
   and abs(rate4 - 12.8 * CLS._AKAGI_DORA_MULTI[0]) < 1e-3
   and abs(rate4 - 12.8 * 1.5) > 1e-3, rate4)

# 双宝牌（同一牌两个指示牌）⇒ 乘方（上游 doraMulti 循环乘）
g4b = mkinst({p: {'n_discard': 9, 'safe_tiles': []} for p in (0, 1, 2)},
             dora=[MT('man', 5), MT('man', 5)])
rate4b = g4b._akagi_deal_in_rate(MT('man', 5))
ck('D4b 双宝牌 ⇒ 乘方（12.8 × DORA_MULTI[0]^2 = 31.37）',
   rate4b is not None
   and abs(rate4b - 12.8 * CLS._AKAGI_DORA_MULTI[0] ** 2) < 1e-3, rate4b)

# 巡目影响：3 巡 ⇒ 上游原值 7.7（旧版插值 7.55）
g5 = mkinst({p: {'n_discard': 3, 'safe_tiles': []} for p in (0, 1, 2)})
rate5 = g5._akagi_deal_in_rate(MT('man', 5))
ck('D5 3巡 ⇒ 7.7（早巡更安全；取消插值后取原值）',
   rate5 is not None and abs(rate5 - 7.7) < 1e-6, rate5)

# 19 巡上限（旧版 clamp 到 18 ⇒ 19.9）
g5b = mkinst({p: {'n_discard': 25, 'safe_tiles': []} for p in (0, 1, 2)})
rate5b = g5b._akagi_deal_in_rate(MT('man', 5))
ck('D5b 25巡 clamp 到 19 ⇒ 27.5',
   rate5b is not None and abs(rate5b - 27.5) < 1e-6, rate5b)

# 无对手信息 ⇒ 不崩
g6 = mkinst({})
rate6 = g6._akagi_deal_in_rate(MT('man', 5))
ck('D6 无对手画像 ⇒ 不崩（返回 None 或数值）',
   rate6 is None or isinstance(rate6, float), rate6)

# 风位端到端：场风东、庄家0 ⇒ 座位1自风南、座位2自风西
g7 = mkinst({p: {'n_discard': 9, 'safe_tiles': []} for p in (0, 1, 2)},
            rw='东', dealer=0)
rE = g7._akagi_deal_in_rate(MT('honor', 1))
ck('D7 东：场风就是东 ⇒ 对三家都是役牌 YakuHaiL3 = 4.6',
   rE is not None and abs(rE - 4.6) < 1e-9, rE)
rN = g7._akagi_deal_in_rate(MT('honor', 4))
ck('D8 北：对三家都是客风 OtakazeL3 = 4.0',
   rN is not None and abs(rN - 4.0) < 1e-9, rN)

# 上游 base 规则①：5 断 ⇒ 3/7 视作安牌筋（Suji37 = 5.5）
g8 = mkinst({p: {'n_discard': 9, 'safe_tiles': []} for p in (0, 1, 2)})
for _p in (1, 2):
    g8.public_discards[_p] = [MT('man', 5), MT('man', 5)]
r8 = g8._akagi_deal_in_rate(MT('man', 3))
ck('D9 5万4张全可见 ⇒ 3万 降为 Suji37 = 5.5（无此规则是 9.5）',
   r8 is not None and abs(r8 - 5.5) < 1e-9, r8)
r8b = g8._akagi_deal_in_rate(MT('man', 7))
ck('D9b 5万4张全可见 ⇒ 7万 同样降为 5.5',
   r8b is not None and abs(r8b - 5.5) < 1e-9, r8b)

# 上游 base 规则②：1/9 壁（4张全可见 + 对侧筋牌现物）⇒ 0
g9 = mkinst({0: {'n_discard': 9, 'safe_tiles': [MT('man', 4)]},
             1: {'n_discard': 9, 'safe_tiles': [MT('man', 1)]},
             2: {'n_discard': 9, 'safe_tiles': []}})
g9.player_hands[3] = [MT('man', 1), MT('man', 1)]   # 我方攥 2 张
g9.public_discards[1] = [MT('man', 1), MT('man', 1)]  # 对家河 2 张 ⇒ 全见
r9a = g9._akagi_deal_in_rate(MT('man', 1), pos=0)
ck('D10 1万4张全见 + 下家打过4 ⇒ 壁零化 0.0',
   r9a is not None and abs(r9a) < 1e-9, r9a)
r9b = g9._akagi_deal_in_rate(MT('man', 1), pos=2)
ck('D10b 1万4张全见但座位2没打过4 ⇒ 不零化 NoSuji19 = 7.4',
   r9b is not None and abs(r9b - 7.4) < 1e-9, r9b)
r9c = g9._akagi_deal_in_rate(MT('man', 1))
ck('D10c 三家 max ⇒ 7.4（零化只免一家）',
   r9c is not None and abs(r9c - 7.4) < 1e-9, r9c)

# ================= E 组：接入评分链 =================
print('===== E. 危险度兜底接入 =====')
ck('E1 兜底判据是 danger_score < 6（不覆盖引擎判断）',
   'if danger_score < 6:' in src_text)
ck('E2 16% 档抬到 8', '_ak >= 16.0' in src_text
   and 'danger_score = 8' in src_text)
ck('E3 12% 档抬到 7', '_ak >= 12.0' in src_text)
# ★ E4 必须**不**抬到 6：抬 6 会击穿 r56.48 守门（有效危险度<6=安全），
# 让整批安全牌变成"不安全" ⇒ 守门自我否决（实测 r5648 六条红）。
ck('E4 不抬到 6（9% 档不动，保护守门契约）',
   'danger_score = 6' not in src_text,
   '发现 danger_score = 6 赋值')
ck('E5 9% 档判据已删除', '_ak >= 9.0' not in src_text)

# 端到端：危险度地板生效（15 巡无筋5 = 19.9 ≥ 16 ⇒ 会抬到 8）
gE = mkinst({p: {'n_discard': 15, 'safe_tiles': []} for p in (0, 1, 2)})
gE._all_tile_kinds = lambda: parse('123456789m 123456789p 123456789s 1234567z')
gE._danger_against = lambda t, prof, kc=None, use_mc=True: 0
gE._evaluate_tile_danger_by_opponent = lambda t, kc=None: {0: 0, 1: 0, 2: 0}
_ak15 = gE._akagi_deal_in_rate(MT('man', 5))
ck('E6 15巡无筋5 = 19.9（≥16 ⇒ 会抬到 8）',
   _ak15 is not None and abs(_ak15 - 19.9) < 1e-9, _ak15)

# ================= F 组：源码结构 =================
print('===== F. 源码结构 =====')
ck('F1 _AKAGI_RISK 表存在', '_AKAGI_RISK = {' in src_text)
ck('F2 _akagi_risk_row 存在', 'def _akagi_risk_row(' in src_text)
ck('F3 _akagi_tile_type 存在', 'def _akagi_tile_type(' in src_text)
ck('F4 _akagi_deal_in_rate 存在', 'def _akagi_deal_in_rate(' in src_text)
ck('F4b _akagi_calc_low27 存在', 'def _akagi_calc_low27(' in src_text)
ck('F4c _akagi_visible34 存在', 'def _akagi_visible34(' in src_text)
_tree = _ast.parse(src_text)
_cls_node = None
for _n in _tree.body:
    if isinstance(_n, _ast.ClassDef) and _n.name == 'CompleteMahjongRecordEnhancedGUI':
        _cls_node = _n
        break
_direct = ([x.name for x in _cls_node.body
            if isinstance(x, _ast.FunctionDef)] if _cls_node else [])
ck('F5 六个方法都是类直接子节点（不是嵌套/死代码）',
   {'_akagi_risk_row', '_akagi_tile_type', '_akagi_deal_in_rate',
    '_akagi_calc_low27', '_akagi_visible34',
    '_mc_wait_show_threshold'} <= set(_direct),
   'missing=%r' % ({'_akagi_risk_row', '_akagi_tile_type',
                    '_akagi_deal_in_rate', '_akagi_calc_low27',
                    '_akagi_visible34', '_mc_wait_show_threshold'}
                   - set(_direct),))
ck('F6 不替换 _danger_against（只做独立通道）',
   'source: Akagi' in src_text or 'Akagi/mahjong-helper' in src_text)
# r57.0 上游 base 循环两条规则的源码级钉子（行为级见 D9/D10）
ck('F7 5断⇒37安牌筋 规则在位',
   '_v in (3, 7) and _left34[_si * 9 + 4] == 0' in src_text)
ck('F8 1/9 壁零化 规则在位',
   "_v == 1 and MahjongTile(tile.suit, 4) in _gb" in src_text)

print()
print('===== 结果：%d PASS / %d FAIL =====' % (PASS[0], FAIL[0]))
sys.exit(1 if FAIL[0] else 0)
