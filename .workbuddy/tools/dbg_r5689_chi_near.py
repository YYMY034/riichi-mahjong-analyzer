"""【r56.89 dbg】复现 2026-10-24 00:58:55 吃 6万 误判 ❌ 现场

实盘现场（第5局，logs/mahjong_session_20261024_010123_on_close.json）：
  手牌 13张 2378m 67889p 2244s（0 副露），东家出 6万
  吃 6万7万8万 ⇒ 暗手 23m 67889p 2244s（含幺九 9p）+ 678m
  程序输出：✅吃提速向听2→1 + ✅吃后仍有役可做【断幺九】（暗手剩1张幺九，
  打掉即成）+ ❌吃后没有成立役路（上面都是远景）⇒ 裁决 ❌不推荐
  同型还有 00:59:18 吃 4万（2万3万4万）。

本脚本打印：_sh_b/_sh_a/_pot_near/_pot_near2/_near_yakuhai_ok + tips + verdict，
分落后追分/领先保分两种场况。另附 00:58:35 碰 8筒 同型诊断。
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_dbg_r5689', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_dbg_r5689'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
if hasattr(CUR.CompleteMahjongRecordEnhancedGUI, '_update_work_log'):
    CUR.CompleteMahjongRecordEnhancedGUI._update_work_log = lambda *a, **k: None

from mahjong_analyzer_complete import MahjongTile as MT


def parse(s):
    out = []
    for tok in s.split():
        if tok[-1] == 'm':
            out += [MT('man', int(c)) for c in tok[:-1]]
        elif tok[-1] == 'p':
            out += [MT('pin', int(c)) for c in tok[:-1]]
        elif tok[-1] == 's':
            out += [MT('sou', int(c)) for c in tok[:-1]]
        elif tok[-1] == 'z':
            out += [MT('honor', int(c)) for c in tok[:-1]]
    return out


class _TM:
    def get_my_position(self):
        return 0
    wind_names = {0: '东'}


def mk(scores, tiles_left=44):
    g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(CUR.CompleteMahjongRecordEnhancedGUI)
    g.is_sanma = False
    g.turn_manager = _TM()
    g.public_discards = {0: []}
    g.player_melds = {0: [], 1: [], 2: [], 3: []}
    g.tiles_left = tiles_left
    g.game_scores = list(scores)
    g.game_chang = 0
    g.game_ju = 0
    g.majsoul_game_state = None
    return g


def diag(g, hand, melds, tile, action, chi_tiles, label):
    print('=' * 70)
    print(f' {label}')
    print('=' * 70)
    # 模拟副露（与 _meld_yaku_tips 内部同构）
    sim_hand = list(hand)
    sim_melds = [dict(m) for m in melds]
    if action == 'chi':
        for ct in chi_tiles:
            sim_hand.remove(ct)
        sim_melds.append({'tiles': sorted(list(chi_tiles) + [tile],
                                          key=lambda t: (t.suit, t.value)),
                          'type': 'chi', 'is_ankan': False})
    elif action == 'pon':
        sim_hand.remove(tile)
        sim_hand.remove(tile)
        sim_melds.append({'tiles': [tile, tile, tile],
                          'type': 'pon', 'is_ankan': False})
    before = g._open_hand_yaku_routes(hand, melds, known_used=None)
    after = g._open_hand_yaku_routes(sim_hand, sim_melds, known_used=None)
    print(f"  before: shanten={before.get('shanten')} routes={before.get('routes')} "
          f"potential={before.get('potential')}")
    print(f"  after : shanten={after.get('shanten')} routes={after.get('routes')} "
          f"potential={after.get('potential')} dead={after.get('dead')}")
    # 复刻 _pot_near/_pot_near2 判定
    pot_near = pot_near2 = False
    for n, d in after.get('potential', []):
        is_step1 = ('打掉即成' in d) or ('差1张成刻' in d)
        is_step2 = (not is_step1) and ('两巡内可成' in d)
        if not (is_step1 or is_step2):
            continue
        if '非幺九' in d:
            rm = [t for t in sim_hand
                  if not (t.suit == 'honor' or t.value in (1, 2, 3, 7, 8, 9))]
        elif '另色' in d:
            import collections
            cnt_s = collections.Counter(t.suit for t in sim_hand)
            main_s = max(cnt_s, key=lambda c: cnt_s[c])
            rm = [t for t in sim_hand if t.suit != main_s]
        elif '差1张成刻' in d:
            rm = list(sim_hand)
        else:
            rm = [t for t in sim_hand if t.is_yaochu()]
        rm_one = rm if ('差1张成刻' in d) else (rm[:1] if is_step1 and len(rm) == 1
                                                else (list(rm) if is_step2 and len(rm) == 2 else []))
        ok = False
        for pick in rm_one:
            rest = list(sim_hand)
            rest.remove(pick)
            lk = [list(m.get('tiles', []))[:3] for m in sim_melds]
            lk = [gr for gr in lk if len(gr) == 3]
            n_m2 = len(lk)
            try:
                if lk:
                    ok1 = (len(rest) in (13 - 3 * n_m2, 12 - 3 * n_m2)
                           and g._locked_shanten_core(
                               g._hand_to_counts(rest), n_m2) <= 0)
                else:
                    ok1 = (len(rest) in (13, 12)
                           and g._calculate_precise_shanten(rest) <= 0)
            except Exception:
                ok1 = False
            if ok1:
                ok = True
                break
        if ok:
            if is_step1:
                pot_near = True
            else:
                pot_near2 = True
    print(f"  ==> _pot_near={pot_near}  _pot_near2={pot_near2}")
    tips = g._meld_yaku_tips(list(hand), list(melds), tile, action,
                             list(chi_tiles) if chi_tiles else None)
    print('  --- tips ---')
    for t in tips:
        print(f'    {t}')
    v = CUR.CompleteMahjongRecordEnhancedGUI._meld_verdict(tips, action)
    print(f'  ==> verdict = {v!r}')
    return v


# ---------- 1. 00:58:55 吃 6万（落后追分） ----------
h1 = parse('2378m 67889p 2244s')
t6m = MT('man', 6)
chi78m = parse('78m')
diag(mk([10000, 35000, 30000, 25000]), h1, [], t6m, 'chi', chi78m,
     '1. 00:58:55 吃6万 · 落后追分(4位)')

# ---------- 2. 00:58:55 吃 6万（领先保分） ----------
diag(mk([35000, 25000, 20000, 20000]), h1, [], t6m, 'chi', chi78m,
     '2. 00:58:55 吃6万 · 领先保分(1位)')

# ---------- 3. 00:58:35 碰 8筒（同型对照） ----------
h3 = parse('2357m 67889p 2244s')
t8p = MT('pin', 8)
diag(mk([10000, 35000, 30000, 25000]), h3, [], t8p, 'pon', None,
     '3. 00:58:35 碰8筒 · 落后追分(4位)')

# ---------- 4. r56.79 对照：吃后听牌+近路（应保持 ✅/⚠️） ----------
h4 = parse('234m 456m 22s 45s 1p 67s')
t8s = MT('sou', 8)
diag(mk([10000, 35000, 30000, 25000]), h4, [], t8s, 'chi', parse('67s'),
     '4. r56.79 A 对照：吃8s后听牌+打掉即成 · 落后(应 ✅推荐)')
diag(mk([35000, 25000, 20000, 20000]), h4, [], t8s, 'chi', parse('67s'),
     '5. r56.79 B 对照：吃8s后听牌+打掉即成 · 领先(应 ⚠️谨慎)')

# ---------- 5. r56.79 对照：远景/未听牌（应保持 ❌） ----------
h5 = parse('123m 456m 22s 4s 7s 1p 67s')
diag(mk([10000, 35000, 30000, 25000]), h5, [], t8s, 'chi', parse('67s'),
     '6. r56.79 C 对照：远景/未听牌 · 落后(应 ❌不推荐)')
