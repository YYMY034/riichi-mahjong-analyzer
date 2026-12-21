import importlib.util
import sys

spec = importlib.util.spec_from_file_location(
    'mlog_guiD', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile
GUI.WAIT_RERANK_BIG = False

SM = {'筒': 'pin', '条': 'sou', '万': 'man'}
h14 = [MT(SM[s[1]], int(s[0])) for s in
       "8筒 3条 6筒 4筒 6万 9筒 8万 9筒 3条 5筒 3筒 7万 2筒 7筒".split()]

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


def make_obj(river=()):
    o = GUI.__new__(GUI)
    o.is_sanma = False
    o.public_discards = {'E': list(river)}
    o._wait_suit_cold = lambda p: None
    o._wait_river_cover = lambda w, p: 0.0
    rates = {}

    def rate(wts, known_ct=None, my_river=None, is_furiten=False):
        ks = frozenset((t.suit, t.value) for t in wts)
        return rates.get(ks, 50.0)

    o._akagi_agari_rate = rate
    o._rates = rates
    return o


SHANPON = frozenset({('pin', 9), ('sou', 3)})
IIKI = frozenset({('pin', 1), ('pin', 4), ('pin', 7)})

r9 = {'tile': MT('pin', 9), 'danger_score': 0, 'opp_danger': {},
      'threat_opp_danger': {}}
r2 = {'tile': MT('pin', 2), 'danger_score': 0, 'opp_danger': {},
      'threat_opp_danger': {}}
results = [r9, r2]
o = make_obj()
o._rates[SHANPON] = 68.0
o._rates[IIKI] = 57.0
moved = o._apply_wait_quality_rerank(
    results, list(h14), 'E', [], known_ct=None, danger_thr=0,
    riichi_now=set(), base_shanten=0)
check('iikitsuuki yaku line keeps top', moved == 0 and results[0] is r9)
check('yaku class 0 on iikitsuuki 1 on shanpon',
      r9.get('_wait_yaku') == 0 and r2.get('_wait_yaku') == 1,
      'r9=%s r2=%s' % (r9.get('_wait_yaku'), r2.get('_wait_yaku')))

Yorig = mod.YakuAnalyzer


class FakeYA:
    @staticmethod
    def analyze_yaku(*a, **k):
        return []


try:
    mod.YakuAnalyzer = FakeYA
    r9b = {'tile': MT('pin', 9), 'danger_score': 0, 'opp_danger': {},
           'threat_opp_danger': {}}
    r2b = {'tile': MT('pin', 2), 'danger_score': 0, 'opp_danger': {},
           'threat_opp_danger': {}}
    results2 = [r9b, r2b]
    moved2 = o._apply_wait_quality_rerank(
        results2, list(h14), 'E', [], known_ct=None, danger_thr=0,
        riichi_now=set(), base_shanten=0)
    check('both yakuless rate decides (machinery alive)',
          moved2 == 1 and results2[0] is r2b)
finally:
    mod.YakuAnalyzer = Yorig

o3 = make_obj(river=[MT('pin', 1)])
o3._rates[SHANPON] = 68.0
o3._rates[IIKI] = 57.0
r9c = {'tile': MT('pin', 9), 'danger_score': 0, 'opp_danger': {},
       'threat_opp_danger': {}}
r2c = {'tile': MT('pin', 2), 'danger_score': 0, 'opp_danger': {},
       'threat_opp_danger': {}}
results3 = [r9c, r2c]
moved3 = o3._apply_wait_quality_rerank(
    results3, list(h14), 'E', [], known_ct=None, danger_thr=0,
    riichi_now=set(), base_shanten=0)
check('furiten kills yaku evidence rate decides',
      moved3 == 1 and results3[0] is r2c)
check('furiten candidate classified yakuless',
      r9c.get('_wait_yaku') == 1, 'r9=%s' % r9c.get('_wait_yaku'))

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
