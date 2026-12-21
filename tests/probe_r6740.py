import importlib.util
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6740', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
mod.AKOCHAN_LIVE = True
mod.AKOCHAN_MELD_LIVE = True


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


class FakeRoot(object):
    def __init__(self):
        self.after_calls = []

    def after(self, ms, fn):
        self.after_calls.append((ms, fn))
        return 'after-id'


def ranked(*movesets):
    return [{'moves': list(mv), 'score': float(-i)} for i, mv in enumerate(movesets)]


print('[A] _ako_consume_answer 带全排序')
def mk_consume(ans_map):
    o = GUI0.__new__(GUI0)
    o._ako_on = True
    o._ako_kan_verdict = 'unset'
    o._server_operations = {'types': [1, 4]}
    o.calls = []

    def _ask(ranked=False):
        o.calls.append(bool(ranked))
        return ans_map.get(bool(ranked))
    o._ako_ask = _ask
    return o

_rk = ranked([{'type': 'dahai', 'pai': '2s'}])
o = mk_consume({True: {'type': 'dahai', 'pai': '2s', 'ranked': _rk}})
ans = o._ako_consume_answer()
check('A1 默认请求 ranked=True（能拿到候选表）', o.calls == [True], o.calls)
check('A2 dahai 返回值保留 ranked（不再剥掉）',
      ans and ans.get('pai') == '2s' and ans.get('ranked') == _rk, ans)

o = mk_consume({False: {'type': 'dahai', 'pai': '3m'}})
ans = o._ako_consume_answer()
check('A3 ranked 失败 ⇒ 回落普通 __ask，且不伪造 ranked',
      o.calls == [True, False] and ans and ans.get('pai') == '3m'
      and 'ranked' not in ans, (o.calls, ans))

o = mk_consume({})
o._ako_kan_verdict = {'type': 'ankan', 'pai': '8p', 'ranked': _rk}
ans = o._ako_consume_answer()
check('A4 已缓存的裁决直接返回（含 ranked）且不再问管道',
      o.calls == [] and ans.get('ranked') == _rk, (o.calls, ans))

print()
print('[B] 杠链：候选表有没有杠决定是否否决')
def mk_gang(ans, op_type=4, types=(1, 4)):
    o = GUI0.__new__(GUI0)
    o.root = FakeRoot()
    o._auto_play_enabled = True
    o._fold_mode_now = False
    o._server_operations = {'types': list(types)}
    o._server_operations_ts = 123.0
    o._auto_epoch = 11
    o._auto_in_replay = lambda: False
    o._auto_injected_this_turn = lambda k: False
    o._auto_injected_optype = {}
    o._ako_on = True
    o._ako_gang_vetoed = None
    o._ako_consume_answer = lambda: ans
    o._op_signature = lambda op: 'sig'
    o._auto_play_last = None
    o._auto_diag_throttle = lambda key, msg, **k: diags.append(
        (k.get('tag', 'AUTO'), msg))
    return o, op_type

diags.clear()
o, t = mk_gang({'type': 'dahai', 'pai': '2s', 'ranked': ranked(
    [{'type': 'dahai', 'pai': '2s'}], [{'type': 'dahai', 'pai': '5p'}])})
o._maybe_auto_gang_my_turn(t)
check('B1 候选表里没有杠 ⇒ 不否决、落回本地杠链并排程',
      o._ako_gang_vetoed is None and len(o.root.after_calls) == 1
      and o.root.after_calls[0][0] == 1000,
      (o._ako_gang_vetoed, o.root.after_calls))
check('B2 留痕「杠不否决」', any('杠不否决' in m for tag, m in diags), diags[-2:])

diags.clear()
o, t = mk_gang({'type': 'dahai', 'pai': '2s', 'ranked': ranked(
    [{'type': 'dahai', 'pai': '2s'}],
    [{'type': 'ankan', 'pai': '8p', 'consumed': ['8p'] * 4}])})
o._maybe_auto_gang_my_turn(t)
check('B3 候选表有暗杠、akochan 仍选打 ⇒ 维持杠否决（原行为）',
      o._ako_gang_vetoed == 'sig' and o.root.after_calls == []
      and any('杠否决' in m for tag, m in diags), (o._ako_gang_vetoed, diags[-2:]))

diags.clear()
o, t = mk_gang({'type': 'dahai', 'pai': '2s'})
o._maybe_auto_gang_my_turn(t)
check('B4 没有 ranked（老 __ask 回落）⇒ 保守维持杠否决',
      o._ako_gang_vetoed == 'sig' and o.root.after_calls == [], o._ako_gang_vetoed)

diags.clear()
o, t = mk_gang({'type': 'ankan', 'pai': '8p',
                'ranked': ranked([{'type': 'ankan', 'pai': '8p',
                                   'consumed': ['8p'] * 4}])})
o._maybe_auto_gang_my_turn(t)
check('B5 akochan 要暗杠 ⇒ 照旧接管并排程',
      len(o.root.after_calls) == 1 and any('杠接管' in m for tag, m in diags),
      diags[-2:])

diags.clear()
mod.AKO_KAN_NOEVAL_FALLBACK = False
o, t = mk_gang({'type': 'dahai', 'pai': '2s', 'ranked': ranked(
    [{'type': 'dahai', 'pai': '2s'}])})
o._maybe_auto_gang_my_turn(t)
check('B6 env 关 ⇒ 恢复旧口径（没杠也当否决）',
      o._ako_gang_vetoed == 'sig' and o.root.after_calls == [],
      o._ako_gang_vetoed)
mod.AKO_KAN_NOEVAL_FALLBACK = True

diags.clear()
o, t = mk_gang({'type': 'kakan', 'pai': 'E',
                'ranked': ranked([{'type': 'kakan', 'pai': 'E'},
                                  {'type': 'dahai', 'pai': 'E'}])},
               op_type=4, types=(1, 4, 6))
o._maybe_auto_gang_my_turn(t)
check('B7 akochan 要加杠、服务器给 6 ⇒ 改排加杠（原接管逻辑不变）',
      len(o.root.after_calls) == 1 and any('杠接管' in m for tag, m in diags),
      diags[-2:])

print()
print('[C] 接线检查')
src = open(SRC, encoding='utf-8').read()
check('C1 常量默认开（env ZSMJ_AKO_KAN_NOEVAL 可回滚）',
      getattr(mod, 'AKO_KAN_NOEVAL_FALLBACK', None) is True)
check('C2 fallback 分支在「杠否决」之前且用 ranked 判 kan',
      src.index('杠不否决：akochan 候选表无杠') < src.index('[AKO] 杠否决：akochan 不杠改打'))

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')