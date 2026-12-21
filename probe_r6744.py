import importlib.util
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6744', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


def mk(fed=None, record=None, on=True):
    o = GUI0.__new__(GUI0)
    o._ako_on = on
    o._ako_disabled = False
    o._ako_replaying = False
    o._ako_doras_fed = list(fed or [])
    o._ako_dora_n = len(fed or [])
    o._ako_record = list(record or [])
    o._ako_answer = {'pai': 'x'}
    o.feed = []
    o._ako_feed = lambda ev: o.feed.append(ev)
    o.kills = 0
    o._ako_kill_pipe = lambda: setattr(o, 'kills', o.kills + 1)
    return o


print('[A] 单张 dora 字段回落')
o = mk([])
o._ako_sync_doras({'dora': '6s'})
check('A1 只有 dora 单张 ⇒ 按 [6s] 喂', o.feed == [
    {'type': 'dora', 'dora_marker': '6s'}] and o._ako_doras_fed == ['6s'],
    (o.feed, o._ako_doras_fed))

o = mk(['6s'])
o._ako_sync_doras({'dora': '6s'})
check('A2 单张与已喂一致 ⇒ 不重复', o.feed == [] and o.kills == 0)

o = mk([])
o._ako_sync_doras({'doras': ['6s', '6m'], 'dora': '1s'})
check('A3 两个字段都有 ⇒ 列表优先',
      o._ako_doras_fed == ['6s', '6m'], o._ako_doras_fed)

print()
print('[B] _ako_observe 全类型预同步')
def mk_obs(on=True, seat_ok=False):
    o = mk([], on=on)
    o._ako_preconfirm_events = []
    o._is_my_seat_confirmed = lambda: seat_ok
    o.synced = []
    o._ako_sync_doras = lambda gd: o.synced.append(gd)
    o.new_rounds = []
    o._ako_on_new_round = lambda gd: o.new_rounds.append(gd)
    return o

o = mk_obs(on=True)
o._ako_observe({'type': 'sync', 'doras': ['6s']})
check('B1 非标准类型（sync）也先同步宝牌', len(o.synced) == 1, o.synced)

o = mk_obs(on=False, seat_ok=False)
o._ako_observe({'type': 'sync', 'doras': ['6s']})
check('B2 ako 未接管 ⇒ 不预同步（走预热缓存）', o.synced == [], o.synced)

o = mk_obs(on=True)
o._ako_observe({'type': 'new_round', 'doras': ['6s']})
check('B3 new_round 不预同步（交给 _ako_on_new_round）',
      o.synced == [] and len(o.new_rounds) == 1, (o.synced, o.new_rounds))

print()
print('[C] 断线重建回放中修宝牌不杀管道')
o = mk(['1s'], [{'type': 'start_kyoku', 'dora_marker': '1s'}])
o._ako_replaying = True
diags.clear()
o._ako_sync_doras({'doras': ['6s', '6m']})
check('C1 record 已修、但不 kill、不置 dirty',
      o._ako_record[0]['dora_marker'] == '6s'
      and o.kills == 0 and o._ako_doras_dirty is False
      and o._ako_doras_fed == ['6s', '6m'],
      (o._ako_record, o.kills, o._ako_doras_dirty))

print()
print('[D] sync 重建清空已喂列表')
o = mk(['1s', '6m'])
o._ako_doras_dirty = True
o.majsoul_game_state = None
o._ako_invalidate = lambda why: setattr(o, 'why', why)
o._ako_on_sync_rebuild()
check('D1 fed/dirty 在重建入口清空', o._ako_doras_fed == []
      and o._ako_doras_dirty is False and o.kills == 1,
      (o._ako_doras_fed, o._ako_doras_dirty, o.kills))

print()
print('[E] new_round 只有 dora 单张也行')
o = GUI0.__new__(GUI0)
o._ako_on = True
o._ako_disabled = False
o._ako_replaying = False
o._ako_preconfirm_events = []
o._ako_round_start_ts = 0
o._ako_my_abs = 0
o._ako_pipe_kf = 4
o._ako_bakaze = 'E'
o._is_my_seat_confirmed = lambda: True
o._get_my_abs_seat_num = lambda: 0
o._ako_dump_record = lambda *a, **k: None
o._ako_queue_drain = lambda: None
o._ako_kill_pipe = lambda: None
o._ako_rel = lambda x: int(x) % 4
o._ako_kyoku_first = lambda: 4
o.feed = []
o._ako_feed = lambda ev: o.feed.append(ev)
gd = {'type': 'new_round', 'tiles': ['1m'] * 13, 'dealer': 0,
      'scores': [25000] * 4, 'chang': 0, 'ben': 0, 'liqibang': 0,
      'dora': '1s'}
o._ako_on_new_round(gd)
check('E1 new_round 单张 dora 能开局（不再「宝牌指示牌缺失」）',
      o.feed and o.feed[0].get('type') == 'start_kyoku'
      and o.feed[0].get('dora_marker') == '1s'
      and o._ako_doras_fed == ['1s'],
      (o.feed[:1], getattr(o, '_ako_doras_fed', None)))

print()
print('[F] 接线')
src = open(SRC, encoding='utf-8').read()
check('F1 预同步在 new_round 分派之前',
      0 <= src.index('if getattr(self, \'_ako_on\', False) and mt != \'new_round\':')
      < src.index("if mt == 'new_round':\n                self._ako_preconfirm_events = []"))
check('F2 修复分支有回放守卫',
      "if getattr(self, '_ako_replaying', False):\n"
      "            # 断线重建的回放途中" in src)
check('F3 sync 重建清 fed',
      "self._ako_doras_fed = []\n        self._ako_doras_dirty = False"
      in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')