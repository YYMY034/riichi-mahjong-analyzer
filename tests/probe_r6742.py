import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6742', SRC)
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


def mk(fed, record=None):
    o = GUI0.__new__(GUI0)
    o._ako_on = True
    o._ako_doras_fed = list(fed or [])
    o._ako_dora_n = len(fed or [])
    o._ako_record = list(record or [])
    o._ako_answer = {'pai': 'x'}
    o._ako_kan_verdict = {'type': 'dahai', 'pai': 'x'}
    o.feed = []
    o._ako_feed = lambda ev: o.feed.append(ev)
    o.kills = 0
    o._ako_kill_pipe = lambda: setattr(o, 'kills', o.kills + 1)
    return o


print('[A] 追加路径（源列表是已喂列表的前缀扩展）')
o = mk(['1s'])
diags.clear()
o._ako_sync_doras({'doras': ['1s', '6m']})
check('A1 新指示牌只追加尾张', o.feed == [{'type': 'dora', 'dora_marker': '6m'}], o.feed)
check('A2 已喂列表更新', o._ako_doras_fed == ['1s', '6m'], o._ako_doras_fed)
check('A3 不重建管道', o.kills == 0)

o = mk(['1s', '6m'])
diags.clear()
o._ako_sync_doras({'doras': ['1s', '6m']})
check('A4 完全相同 ⇒ 不重复喂', o.feed == [] and o.kills == 0)
o._ako_sync_doras({'doras': []})
check('A5 空 doras ⇒ 不动', o.feed == [] and o.kills == 0)

o = mk(['6s', '6m'])
diags.clear()
o._ako_sync_doras({'doras': ['6m']})
check('A6 源列表变短（部分列表）⇒ 不动，避免和完整列表来回重建',
      o.feed == [] and o.kills == 0 and o._ako_doras_fed == ['6s', '6m'],
      (o.feed, o.kills, o._ako_doras_fed))

print()
print('[B] 内容被替换（首张错）⇒ 修 record + 重建')
rec = [
    {'type': 'start_kyoku', 'dora_marker': '1s', 'kyoku': 4},
    {'type': 'dora', 'dora_marker': '3m'},
    {'type': 'tsumo', 'actor': 0, 'pai': 'E'},
    {'type': 'dahai', 'actor': 1, 'pai': 'N'},
]
o = mk(['1s'], rec)
diags.clear()
o._ako_sync_doras({'doras': ['6s', '6m']})
check('B1 start_kyoku 首张改为 6s、dora 事件重建为 6m',
      o._ako_record[0]['dora_marker'] == '6s'
      and o._ako_record[1] == {'type': 'dora', 'dora_marker': '6m'}
      and o._ako_record[2] == {'type': 'tsumo', 'actor': 0, 'pai': 'E'}
      and len(o._ako_record) == 4, o._ako_record)
check('B2 旧 dora 事件被清掉', all(e.get('type') != 'dora' or e.get('dora_marker') == '6m'
                                  for e in o._ako_record))
check('B3 已喂列表更新为实际指示牌', o._ako_doras_fed == ['6s', '6m'], o._ako_doras_fed)
check('B4 重建管道（无 ask 在跑）', o.kills == 1 and o._ako_doras_dirty is False,
      (o.kills, o._ako_doras_dirty))
check('B5 清掉可能用错宝牌算的缓存答案',
      o._ako_answer is None and getattr(o, '_ako_kan_verdict', 'unset') == 'unset',
      (o._ako_answer, getattr(o, '_ako_kan_verdict', 'unset')))
check('B6 留痕', any('宝牌不一致' in m for t, m in diags), diags[-2:])

print()
print('[C] ask 在跑 ⇒ 不立即杀管道，下一次 ensure 重建')
o = mk(['1s'], rec)
diags.clear()
mod._AKO_ASK_LOCK.acquire()
try:
    o._ako_sync_doras({'doras': ['6s', '6m']})
    check('C1 锁被占 ⇒ 先不杀管道', o.kills == 0 and o._ako_doras_dirty is True,
          (o.kills, o._ako_doras_dirty))
finally:
    mod._AKO_ASK_LOCK.release()
_old_isfile = mod.os.path.isfile
mod.os.path.isfile = lambda p: False
try:
    try:
        o._ako_ensure_pipe()
    except Exception:
        pass
finally:
    mod.os.path.isfile = _old_isfile
check('C2 下一次 ensure 先按 dirty 重建', o.kills == 1 and o._ako_doras_dirty is False,
      (o.kills, o._ako_doras_dirty))

print()
print('[D] env 关 ⇒ 旧口径（只追加、不撤回错误首张）')
mod.AKO_DORA_REPAIR = False
o = mk(['1s'], rec)
diags.clear()
o._ako_sync_doras({'doras': ['6s', '6m']})
check('D1 不重建、只追加尾张',
      o.kills == 0 and o.feed == [{'type': 'dora', 'dora_marker': '6m'}]
      and not any('宝牌不一致' in m for t, m in diags), (o.kills, o.feed))
mod.AKO_DORA_REPAIR = True

print()
print('[E] 新局喂第一张 + 记录完整列表')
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
      'doras': ['1s', '6m']}
o._ako_on_new_round(gd)
check('E1 start_kyoku 带首张 1s，随后追加 6m',
      o.feed[0].get('type') == 'start_kyoku'
      and o.feed[0].get('dora_marker') == '1s'
      and any(e == {'type': 'dora', 'dora_marker': '6m'} for e in o.feed),
      o.feed[:3])
check('E2 记录已喂完整列表', o._ako_doras_fed == ['1s', '6m'], o._ako_doras_fed)
check('E3 新局清 dirty', o._ako_doras_dirty is False)

print()
print('[F] 接线')
src = open(SRC, encoding='utf-8').read()
check('F1 常量默认开', getattr(mod, 'AKO_DORA_REPAIR', None) is True)
check('F2 ensure_pipe 先看 dirty',
      src.index('if getattr(self, \'_ako_doras_dirty\', False):')
      < src.index('def _ako_reader_loop'))
check('F3 repair 在 sync 内、record 首张替换',
      'self._ako_record = [_s] + _tail + _rest' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')