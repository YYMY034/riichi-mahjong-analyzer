"""【r56.79 #83 探针】危险牌清单补全（立直对手的真和牌牌进读牌守门与重罚清单）

验证：
1. 立直对手（is_riichi=True）不再被 _opponent_wait_top_hits 跳过，其 Top 等待牌正常进入 hits 清单。
2. 立直对手不再被 _opponent_wait_read_guard 跳过，读牌信号正常进入 guard 字典。
3. 未立直、无副露且舍牌<4张的对手仍被降噪过滤（hits 为空），不引入早巡假警报。
4. 静态断言：源码中原两处跳过立直者的 continue 已彻底移除。
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_probe_r5679_hit', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5679_hit'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
if hasattr(CUR.CompleteMahjongRecordEnhancedGUI, '_update_work_log'):
    CUR.CompleteMahjongRecordEnhancedGUI._update_work_log = lambda *a, **k: None

from mahjong_analyzer_complete import MahjongTile as MT

FAILS = []
N_PASS = 0


def ck(name, cond, extra=''):
    global N_PASS
    if cond:
        N_PASS += 1
        print(f'  [PASS] {name}')
    else:
        FAILS.append(name)
        print(f'  [FAIL] {name} {extra}')


class _TM:
    def get_my_position(self):
        return 0
    wind_names = {0: '东', 1: '南', 2: '西', 3: '北'}


def mk_app(riichi_opp=True, early_opp=False):
    g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(CUR.CompleteMahjongRecordEnhancedGUI)
    g.turn_manager = _TM()
    g.is_sanma = False
    g.player_count = 4
    g.public_discards = {0: [], 1: [MT('man', 1), MT('man', 9)]}
    g.player_melds = {0: [], 1: []}
    g.current_dora_indicators = []
    g._get_known_used_counter = lambda p: {}
    g._all_tile_kinds = lambda: [MT('man', v) for v in range(1, 10)]
    g._mc_wait_show_threshold = lambda pos: 3

    if riichi_opp:
        # 下家(1)立直对手：舍牌2张但已宣告立直
        prof = {
            'pos': 1, 'n_discard': 2, 'meld_count': 0, 'is_riichi': True,
            'discards': [MT('man', 1), MT('man', 9)],
            'safe_tiles': {MT('man', 1), MT('man', 9)},
            'suit_ratio': {'man': 1.0, 'pin': 0, 'sou': 0},
            'meld_suits': set(), 'meld_types': {}, 'meld_tiles': [],
            'meld_honor': False, 'meld_yaochu': False,
            'meld_chow_turn': -1, 'meld_early': False, 'riichi_after': 0,
        }
    elif early_opp:
        # 下家未立直、0副露、舍牌仅2张（应被过滤）
        prof = {
            'pos': 1, 'n_discard': 2, 'meld_count': 0, 'is_riichi': False,
            'discards': [MT('man', 1), MT('man', 9)],
            'safe_tiles': {MT('man', 1), MT('man', 9)},
            'suit_ratio': {'man': 1.0, 'pin': 0, 'sou': 0},
            'meld_suits': set(), 'meld_types': {}, 'meld_tiles': [],
            'meld_honor': False, 'meld_yaochu': False,
            'meld_chow_turn': -1, 'meld_early': False, 'riichi_after': -1,
        }

    g._read_opponent_profile = lambda pos: prof
    # 模拟 5万 和 8万 危险度最高；null_prof 基线为 2
    def _fake_danger(t, p, known, use_mc=True):
        if p.get('pos') is None:
            return 2
        if t.suit == 'man' and t.value == 5:
            return 8
        if t.suit == 'man' and t.value == 8:
            return 6
        return 1

    g._danger_against = _fake_danger
    g._bayes_wait_dist = lambda prof: ({}, {})
    return g


print('=' * 66)
print(' A. 立直对手进入 _opponent_wait_top_hits')
print('=' * 66)

app_riichi = mk_app(riichi_opp=True)
hits = app_riichi._opponent_wait_top_hits()

ck('A1 立直对手的等待牌正常进入 _opponent_wait_top_hits', len(hits) > 0, str(hits))
t_5m = MT('man', 5)
ck('A2 最高危险度 5万 被识别为 Top1 (rank=0)',
   t_5m in hits and hits[t_5m][0] == 0, str(hits.get(t_5m)))
ck('A3 hits 正确记录了立直对手的座位',
   t_5m in hits and hits[t_5m][1] == 1, str(hits.get(t_5m)))


print('=' * 66)
print(' B. 立直对手进入 _opponent_wait_read_guard')
print('=' * 66)

guards = app_riichi._opponent_wait_read_guard()
ck('B1 立直对手的读牌信号正常进入 _opponent_wait_read_guard',
   len(guards) > 0, str(guards))
ck('B2 5万 获得了正向的危险读牌 raw 信号',
   t_5m in guards and guards[t_5m][0] > 0, str(guards.get(t_5m)))


print('=' * 66)
print(' C. 未立直早巡对手正常降噪过滤')
print('=' * 66)

app_early = mk_app(riichi_opp=False, early_opp=True)
hits_early = app_early._opponent_wait_top_hits()
guards_early = app_early._opponent_wait_read_guard()

ck('C1 未立直且舍牌<4的对手 hits 正常过滤为空', len(hits_early) == 0, str(hits_early))
ck('C2 未立直且舍牌<4的对手 guards 正常过滤为空', len(guards_early) == 0, str(guards_early))


print('=' * 66)
print(' D. 源码静态断言')
print('=' * 66)

with open(SRC, encoding='utf-8') as f:
    src_text = f.read()

# 检查 _opponent_wait_top_hits 内部不再有针对 is_riichi 的跳过
i_top = src_text.find('def _opponent_wait_top_hits')
seg_top = src_text[i_top:i_top + 1500] if i_top >= 0 else ''

i_guard = src_text.find('def _opponent_wait_read_guard')
seg_guard = src_text[i_guard:i_guard + 3000] if i_guard >= 0 else ''

ck('D1 _opponent_wait_top_hits 移除了 if prof.get(\'is_riichi\'): continue',
   'if prof.get(\'is_riichi\'):' not in seg_top)
ck('D2 _opponent_wait_top_hits 包含 not prof.get(\'is_riichi\') 条件',
   'not prof.get(\'is_riichi\')' in seg_top)
ck('D3 _opponent_wait_read_guard 移除了 if prof.get(\'is_riichi\'): continue',
   'if prof.get(\'is_riichi\'):' not in seg_guard)
ck('D4 _opponent_wait_read_guard 包含 not prof.get(\'is_riichi\') 条件',
   'not prof.get(\'is_riichi\')' in seg_guard)


print('=' * 66)
print(f' 汇总: {N_PASS} 通过, {len(FAILS)} 失败')
print('=' * 66)
if FAILS:
    print('FAIL LIST:', FAILS)
    sys.exit(1)
print('ALL PASS')
sys.exit(0)
