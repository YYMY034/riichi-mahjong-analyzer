import importlib.util
import inspect
import os
import subprocess
import sys

os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_guiU', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


class Nil(object):
    def __getattr__(self, n):
        if n.startswith('__'):
            raise AttributeError(n)
        return Nil()

    def __call__(self, *a, **k):
        return Nil()

    def __iter__(self):
        return iter([])

    def __len__(self):
        return 0

    def __bool__(self):
        return False

    def __getitem__(self, i):
        return Nil()

    def get(self, *a, **k):
        return None


def _noop(self, *a, **k):
    return None


class ProbeGUI(GUI0):
    def __getattr__(self, n):
        if n.startswith('_ako') or n.startswith('__'):
            raise AttributeError(n)
        v = Nil()
        object.__setattr__(self, n, v)
        return v


for _name in ('_update_work_log', '_update_other_players_display', '_update_meld_display',
              '_update_wind_relations_display', '_update_current_position_display',
              '_clear_meld_alert', '_reset_kyuushu_for_new_round', '_clear_stale_server_intel',
              '_update_tile_display', '_update_display', '_update_discard_display',
              '_update_remaining_display', '_schedule_auto_discard', '_smart_discard_analysis',
              '_update_hand_display', '_update_dora_display', '_update_score_display',
              '_auto_discard_check', '_note_in_game', '_update_mini_overlay', '_update_melds_display',
              '_update_round_info_display', '_update_riichi_display', 'after',
              '_verify_discard_hand_count', '_check_hand_sync', '_sync_hand_from_state',
              '_detect_hand_anomaly', '_log_hand_count', '_handle_my_discard_effects',
              '_after_my_discard', '_schedule_discard_analysis'):
    if hasattr(GUI0, _name):
        setattr(ProbeGUI, _name, _noop)


class TMN(Nil):
    def get_my_position(self):
        return 'east'


class FakeGS(object):
    def __init__(self, seat, confirmed, initialized=True):
        self.my_seat = seat
        self.my_seat_confirmed = confirmed
        self.game_initialized = initialized
        self._in_restore = False

    def process_message(self, gd):
        t = gd.get('type')
        if (t == 'new_round' and gd.get('chang', 0) == 0 and gd.get('ju', 0) == 0
                and self.game_initialized and not self._in_restore):
            self.my_seat_confirmed = False
            tl = gd.get('tiles') or []
            if len(tl) == 14 and isinstance(gd.get('dealer'), int):
                self.my_seat = gd['dealer']
                self.my_seat_confirmed = True
        elif t == 'deal' and gd.get('tile') and not self.my_seat_confirmed:
            self.my_seat = gd['seat']
            self.my_seat_confirmed = True
        return None


TILES = ['1m', '5p', '0s', '3m', '4m', '6p', '7s', '1z', '2z', '5z', '6z', '7z', '4p', '9m']


def new_round(chang=0, ju=0, dealer=0, n=13):
    return {'type': 'new_round', 'chang': chang, 'ju': ju, 'dealer': dealer, 'ben': 0,
            'liqibang': 0, 'left_tile_count': 70, 'scores': [25000, 26000, 27000, 28000],
            'tiles': TILES[:n], 'doras': ['2z'], 'player_count': 4, 'is_sanma': False,
            'my_seat': 0}


def mk(seat, confirmed, initialized=True, on=False):
    o = ProbeGUI.__new__(ProbeGUI)
    o.majsoul_game_state = FakeGS(seat, confirmed, initialized)
    o._ako_on = on
    o._ako_record = [{'type': 'start_kyoku', 'bakaze': 'E'}] if on else []
    o._ako_disabled = False
    o._auto_epoch = 5
    o.riichi_players = set()
    o.player_count = 4
    o.is_sanma = False
    o.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    o.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    o.public_discards = {}
    o.turn_manager = TMN()
    return o


def run(o, evs):
    for ev in evs:
        o._process_majsoul_data(dict(ev))


def shape(o):
    return [(e['type'], e.get('actor')) for e in getattr(o, '_ako_record', [])]


DEAL_DISCARD = [{'type': 'discard', 'seat': 0, 'tile': '1m'},
                {'type': 'deal', 'seat': 2, 'tile': '9s'},
                {'type': 'discard', 'seat': 2, 'tile': '1p'}]

print('[S1] 新对局东1：座位残留（上一局 0，真身 2，闲家）')
o = mk(0, True)
run(o, [new_round()])
check('S1a new_round 当拍不起步（提取器尚未释放旧锁）', o._ako_on is False and shape(o) == [],
      (o._ako_on, shape(o)))
check('S1b 提取器随后释放旧锁', o.majsoul_game_state.my_seat_confirmed is False)
run(o, [DEAL_DISCARD[0]])
check('S1c 庄家首打仍不起步', o._ako_on is False and shape(o) == [], (o._ako_on, shape(o)))
run(o, DEAL_DISCARD[1:])
check('S1d 我方首次摸牌锁定后起步：座位=2、record 归位',
      o._ako_on is True and getattr(o, '_ako_my_abs', None) == 2
      and shape(o) == [('start_kyoku', None), ('dahai', 2), ('tsumo', 0), ('dahai', 0)],
      (o._ako_on, getattr(o, '_ako_my_abs', None), shape(o)))
_h = o._ako_record[0]
check('S1e start_kyoku 庄家/分值按真座位旋转', _h.get('oya') == 2
      and _h.get('scores') == [27000, 28000, 25000, 26000], (_h.get('oya'), _h.get('scores')))
check('S1f 我方摸牌入 record', o._ako_record[2] == {'type': 'tsumo', 'actor': 0, 'pai': '9s'},
      o._ako_record[2])
check('S1g start_kyoku 场风=东', o._ako_record[0].get('bakaze') == 'E', o._ako_record[0].get('bakaze'))

print()
print('[S2] 新对局东1：座位残留（上一局 2，真身 0，庄家 14 张）')
o = mk(2, True)
run(o, [new_round(n=14)])
check('S2a 庄家 14 张当拍起步、座位取庄家 0', o._ako_on is True
      and getattr(o, '_ako_my_abs', None) == 0
      and shape(o) == [('start_kyoku', None), ('tsumo', 0)]
      and o._ako_record[0].get('oya') == 0,
      (o._ako_on, getattr(o, '_ako_my_abs', None), shape(o)))
check('S2b 分值按庄家座旋转', o._ako_record[0].get('scores') == [25000, 26000, 27000, 28000],
      o._ako_record[0].get('scores'))

print()
print('[S3] 新对局东1：座位此前已正确锁定（真身 2）')
o = mk(2, True)
run(o, [new_round()])
run(o, DEAL_DISCARD)
check('S3 起步后座位与 record 同样正确', o._ako_on is True and getattr(o, '_ako_my_abs', None) == 2
      and shape(o) == [('start_kyoku', None), ('dahai', 2), ('tsumo', 0), ('dahai', 0)],
      (getattr(o, '_ako_my_abs', None), shape(o)))

print()
print('[S4] 对局中途换局（akochan 已在场）不延后')
o = mk(2, True, on=True)
run(o, [new_round(chang=0, ju=1, dealer=1)])
check('S4 东2 当拍换 record、不延后', o._ako_on is True and len(o._ako_record) == 1
      and o._ako_record[0].get('bakaze') == 'E', shape(o))
o = mk(2, True, on=True)
run(o, [new_round(chang=1, ju=4, dealer=0)])
check('S4b 南1 当拍换 record、不延后', o._ako_on is True and len(o._ako_record) == 1
      and o._ako_record[0].get('bakaze') == 'S', shape(o))

print()
print('[S5] 会话首局（从未锁定）')
o = mk(0, False, initialized=False)
run(o, [new_round(chang=0, ju=0, dealer=0)])
run(o, [{'type': 'discard', 'seat': 0, 'tile': '1m'}, {'type': 'deal', 'seat': 1, 'tile': '9s'},
        {'type': 'discard', 'seat': 1, 'tile': '2m'}])
check('S5 首次摸牌锁定后起步、座位=1', o._ako_on is True and getattr(o, '_ako_my_abs', None) == 1
      and shape(o) == [('start_kyoku', None), ('dahai', 3), ('tsumo', 0), ('dahai', 0)],
      (getattr(o, '_ako_my_abs', None), shape(o)))

print()
print('[S6] 锁定前的副露也进缓存回放')
o = mk(0, True)
run(o, [new_round(), {'type': 'discard', 'seat': 0, 'tile': '5m'},
       {'type': 'meld', 'seat': 1, 'tiles': ['5m', '5m', '5m'], 'froms': [0, 1, 1],
        'meld_type': 1}, DEAL_DISCARD[1], DEAL_DISCARD[2]])
check('S6 回放含他家碰：顺序与归属正确',
      o._ako_on is True and [(e['type'], e.get('actor')) for e in o._ako_record]
      == [('start_kyoku', None), ('dahai', 2), ('pon', 3), ('tsumo', 0), ('dahai', 0)]
      and o._ako_record[2].get('target') == 2, shape(o))

print()
print('[S7] 接线与回滚开关')
src = inspect.getsource(GUI0._process_majsoul_data)
i_def = src.find('_ako_defer =')
i_proc = src.find('self.majsoul_game_state.process_message(game_data)')
i_late = src.find('if _ako_defer:' + chr(10) + '            self._ako_observe(game_data)')
check('S7a 延后条件在 process_message 之前、延后 observe 在其后',
      0 <= i_def < i_proc < i_late, (i_def, i_proc, i_late))
check('S7b 常量在位、默认开', getattr(mod, 'AKO_SEAT_DEFER', None) is True,
      getattr(mod, 'AKO_SEAT_DEFER', None))
mod.AKO_SEAT_DEFER = False
o = mk(0, True)
run(o, [new_round()])
_old = (o._ako_on, getattr(o, '_ako_my_abs', None), shape(o))
mod.AKO_SEAT_DEFER = getattr(mod, '_AKO_SEAT_DEFER_KEEP', None)
check('S7c 关掉延后开关 ⇒ 回到旧行为（当拍起步、座位沿用残留值）',
      _old == (True, 0, [('start_kyoku', None)]), _old)
env2 = dict(os.environ)
env2['ZSMJ_AKO_SEAT_DEFER'] = '0'
env2['PYTHONDONTWRITEBYTECODE'] = '1'
code2 = ('import importlib.util, os, sys' + chr(10) +
         's = importlib.util.spec_from_file_location("m3", sys.argv[1])' + chr(10) +
         'm = importlib.util.module_from_spec(s)' + chr(10) +
         'sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[1])))' + chr(10) +
         's.loader.exec_module(m)' + chr(10) +
         'print("@@" + repr(getattr(m, "AKO_SEAT_DEFER", None)))')
r2 = subprocess.run([sys.executable, '-c', code2, SRC], capture_output=True, env=env2, cwd=ROOT,
                    timeout=600)
out2 = [l for l in r2.stdout.decode('utf-8', 'replace').split(chr(10)) if l.startswith('@@')]
check('S7d ZSMJ_AKO_SEAT_DEFER=0 ⇒ 常量 False', (out2[-1][2:].strip() if out2 else 'ERR') == 'False',
      out2[-1][2:].strip() if out2 else r2.stderr.decode('utf-8', 'replace')[-200:])

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
