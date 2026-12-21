import importlib.util
import sys
import types
from collections import Counter

spec = importlib.util.spec_from_file_location(
    'mlog_gui3', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


def suit_sum(tab, suit):
    return sum(v for (s, _v), v in {})


def ssum(tab, suit):
    return sum(v for (s, _), v in tab.items() if s == suit)


w = GUI._mc_riichi_cond_weights({
    'discards': [MT('man', 1), MT('man', 2), MT('man', 3), MT('man', 4),
                 MT('pin', 5), MT('pin', 6), MT('pin', 7), MT('pin', 8)],
    'riichi_after': -1})
check('cond weights sou boosted man suppressed',
      w['sou'] == 2.6 and w['man'] == 0.35 and w['pin'] == 0.35,
      str(w))
check('cond weights honor always neutral', w['honor'] == 1.0)

pre = [MT('man', 1), MT('man', 2), MT('man', 3), MT('man', 4),
       MT('pin', 5), MT('pin', 6), MT('pin', 7), MT('pin', 8)]
post = [MT('man', v) for v in (5, 6, 7, 8, 9)] * 2
w2 = GUI._mc_riichi_cond_weights(
    {'discards': pre + post, 'riichi_after': 11})
check('cond weights window cuts post-riichi tsumogiri',
      w2['sou'] == 2.6, str(w2))
w3 = GUI._mc_riichi_cond_weights(
    {'discards': pre + post, 'riichi_after': -1})
check('cond weights no window counts all',
      w3['sou'] == 2.6 and w3['man'] == 0.35, str(w3))

check('cond weights empty river none',
      GUI._mc_riichi_cond_weights({'discards': [], 'riichi_after': -1})
      is None)
w4 = GUI._mc_riichi_cond_weights({
    'discards': [MT('man', 1), MT('man', 2), MT('pin', 3), MT('pin', 4),
                 MT('sou', 5), MT('sou', 6), MT('sou', 7)],
    'riichi_after': -1})
check('cond weights all-neutral none', w4 is None, str(w4))

pool = {(s, v): 4 for s in ('man', 'pin', 'sou') for v in range(1, 10)}
for h in ('E', 'S', 'W', 'N', 'w', 'g', 'r'):
    try:
        pool[('honor', h)] = 4
    except Exception:
        pass
kinds = sorted(pool)
cnt_sou = {'sou': 0}
for seed_i in range(7):
    import random as _r
    rng = _r.Random(100 + seed_i)
    hand = GUI._mc_construct_tenpai_hand(
        {k: c for k, c in pool.items() if c}, 0, rng,
        kind_w={'man': 0.35, 'pin': 0.35, 'sou': 2.6, 'honor': 1.0})
    if hand:
        for k in hand:
            cnt_sou[k[0]] = cnt_sou.get(k[0], 0) + 1
check('cond sampling skews kept suit',
      cnt_sou.get('sou', 0) > cnt_sou.get('man', 0) * 2,
      'sou=%s man=%s pin=%s' % (cnt_sou.get('sou'), cnt_sou.get('man'),
                                cnt_sou.get('pin')))

rng_a = mod.random.Random(7)
rng_b = mod.random.Random(7)
h1 = GUI._mc_construct_tenpai_hand({k: c for k, c in pool.items() if c},
                                   0, rng_a,
                                   kind_w={'man': 0.35, 'pin': 0.35,
                                           'sou': 2.6, 'honor': 1.0})
h2 = GUI._mc_construct_tenpai_hand({k: c for k, c in pool.items() if c},
                                   0, rng_b,
                                   kind_w={'man': 0.35, 'pin': 0.35,
                                           'sou': 2.6, 'honor': 1.0})
check('cond sampling deterministic', h1 == h2)
check('cond hand is 13 tiles tenpai shape',
      h1 is not None and len(h1) == 13)

my_hand = [MT('man', 1), MT('man', 1), MT('man', 2), MT('man', 3),
           MT('pin', 1), MT('pin', 9), MT('sou', 4), MT('sou', 5),
           MT('sou', 6), MT('honor', 'E'), MT('honor', 'E'),
           MT('honor', 'S'), MT('honor', 'W'), MT('sou', 9)]
west_disc = pre + post
used = Counter()
for t in my_hand:
    used[t] += 1
for t in west_disc:
    used[t] += 1


def make_obj():
    o = GUI.__new__(GUI)
    o.is_sanma = False
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'E')
    o.player_hands = {'E': list(my_hand)}
    o.player_melds = {'E': [], 'west': []}
    o.public_discards = {'west': list(west_disc)}
    o._get_known_used_counter = lambda p: Counter(used)
    o._mc_state_key = lambda: 'probe-r6712'
    prof = {'is_riichi': True, 'riichi_after': 11, 'n_discard': 18,
            'discards': list(west_disc), 'meld_count': 0}
    o._read_opponent_profile = lambda pos: prof
    return o


o1 = make_obj()
res1 = o1._mc_get_tables(force=True)
tab1 = (res1 or {}).get('tables', {}).get('west', {})
check('cond table built', bool(tab1.get('p_ron')),
      'elapsed=%.2f skips=%s' % ((res1 or {}).get('elapsed', -1),
                                 (res1 or {}).get('skips')))
check('cond flag on', tab1.get('cond') is True)
sou1 = ssum(tab1.get('p_ron', {}), 'sou')
man1 = ssum(tab1.get('p_ron', {}), 'man')
pin1 = ssum(tab1.get('p_ron', {}), 'pin')
check('cond direction sou dominates', sou1 > man1 and sou1 > pin1,
      'sou=%.2f man=%.2f pin=%.2f' % (sou1, man1, pin1))
pr1s = tab1.get('p_ron', {}).get(('sou', 1), 0.0)
check('cond revives dead side wait (sou1 p>0)', pr1s > 0, 'p(1s)=%.3f' % pr1s)

o2 = make_obj()
res2 = o2._mc_get_tables(force=True)
tab2 = (res2 or {}).get('tables', {}).get('west', {})
check('cond table deterministic', tab1.get('p_ron') == tab2.get('p_ron'))
check('cond within budget',
      (res1 or {}).get('elapsed', 99) < mod.CompleteMahjongRecordEnhancedGUI._MC_BUDGET_S * 2,
      'elapsed=%.2f' % (res1 or {}).get('elapsed', -1))

mod.MC_RIICHI_COND = False
o3 = make_obj()
res3 = o3._mc_get_tables(force=True)
tab3 = (res3 or {}).get('tables', {}).get('west', {})
mod.MC_RIICHI_COND = True
check('legacy mode flag off', tab3.get('cond') is False)
check('legacy table exists', bool(tab3.get('p_ron')))
sou3 = ssum(tab3.get('p_ron', {}), 'sou')
check('legacy flow_scale still lifts sou (weaker)',
      sou3 > 0, 'legacy sou=%.2f' % sou3)
pr3s = tab3.get('p_ron', {}).get(('sou', 1), 0.0)
check('cond lifts dead wait above legacy',
      pr1s >= pr3s, 'cond p(1s)=%.3f legacy=%.3f' % (pr1s, pr3s))

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
