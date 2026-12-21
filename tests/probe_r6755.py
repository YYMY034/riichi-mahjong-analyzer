import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6755', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
mod.AKOCHAN_DEF_VETO = False
mod.AKO_WAIT_NARROW_VETO = False
mod.TENPAI_KEEP_NO_RIICHI = False


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


print('[A] 末道硬闸保役让行判据')
f = GUI0._guard_leak_yaku_yield
top = {'tile': '4万'}
cand = {'tile': '南'}
check('A1 Top1 在保役集、安全牌不在 ⇒ 让行',
      f(top, cand, {id(top)}) is True)
check('A2 安全牌也在保役集 ⇒ 不触发（没有可换的损失）',
      f(top, cand, {id(top), id(cand)}) is False)
check('A3 Top1 不在保役集 ⇒ 不触发（旧行为）',
      f(top, cand, set()) is False)
check('A4 最安全候选未知 ⇒ 不触发', f(top, None, {id(top)}) is False)
check('A5 畸形 keep_ids ⇒ 不抛异常', f(top, cand, None) is False)


def mk(top='4万', ako='南', al=False, risks=None, wall=10, keep_ako=False):
    o = GUI0.__new__(GUI0)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set()
    o._ako_take_answer = lambda: ako
    o._ako_answer = {}
    o._opp_riichi_pos_set = lambda: set()
    o.tiles_left = wall
    o._kuikae_ban = None
    o._fold_mode_now = False
    o._get_field_status = lambda: {'al_chase': al}
    dm = dict(risks or {top: 2, ako: 9})
    o._danger_of_result = lambda r, ri: dm.get(str(r.get('tile')), 0)
    o._auto_diag_throttle = lambda *a, **k: diags.append(
        (k.get('tag', 'AKO'), a[1] if len(a) > 1 else ''))
    top_d = {'tile': top}
    c = {'tile': ako}
    keep = {id(c)} if keep_ako else set()
    return o, [top_d], [top_d, c], keep


print()
print('[B] 尾闸的保役让行')
diags.clear()
o, top_rec, results, keep = mk(top='4万', ako='南', risks={'4万': 2, '南': 9},
                               wall=10)
res = o._ako_apply_final(top_rec, results, keep_ids=keep)
check('B1 无保役集 ⇒ 尾闸照旧否决 ako 危9',
      res is False and any('尾闸否决' in m for t, m in diags), (res, diags[-2:]))

diags.clear()
o, top_rec, results, keep = mk(top='4万', ako='南', risks={'4万': 2, '南': 9},
                               wall=10, keep_ako=True)
res = o._ako_apply_final(top_rec, results, keep_ids=keep)
check('B2 ako 的南是「打后即成役」⇒ 尾闸让行，ako 接管',
      res is True and str(top_rec[0].get('tile')) == '南'
      and any('保役让行' in m for t, m in diags), (res, top_rec[0]))

diags.clear()
o, top_rec, results, keep = mk(top='4万', ako='南', risks={'4万': 2, '南': 9},
                               wall=10, keep_ako=True)
res = o._ako_apply_final(top_rec, results)
check('B3 调用方不传 keep_ids ⇒ 旧行为（否决）',
      res is False and str(top_rec[0].get('tile')) == '4万', res)

print()
print('[C] 终盘死手保护（墙<=6）')
diags.clear()
o, top_rec, results, keep = mk(top='3筒', ako='南', risks={'3筒': 2, '南': 7},
                               wall=3)
res = o._ako_apply_final(top_rec, results)
check('C1 墙3 + ako危7 + 本地危2 ⇒ 否决，保持本地',
      res is False and str(top_rec[0].get('tile')) == '3筒'
      and any('终盘死手否决' in m for t, m in diags), (res, diags[-2:]))

diags.clear()
o, top_rec, results, keep = mk(top='3筒', ako='南', risks={'3筒': 2, '南': 7},
                               wall=7)
res = o._ako_apply_final(top_rec, results)
check('C2 墙7（窗口外）⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '南', res)

diags.clear()
o, top_rec, results, keep = mk(top='3筒', ako='南', risks={'3筒': 2, '南': 7},
                               wall=3, al=True)
res = o._ako_apply_final(top_rec, results)
check('C3 末局AL追分 ⇒ 让行', res is True
      and str(top_rec[0].get('tile')) == '南', res)

diags.clear()
o, top_rec, results, keep = mk(top='3筒', ako='南', risks={'3筒': 2, '南': 4},
                               wall=3)
res = o._ako_apply_final(top_rec, results)
check('C4 ako 危4（低于线）⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '南', res)

_d = mod.AKO_NOFUTURE_DANGER
mod.AKO_NOFUTURE_DANGER = 0
diags.clear()
o, top_rec, results, keep = mk(top='3筒', ako='南', risks={'3筒': 2, '南': 7},
                               wall=3)
res = o._ako_apply_final(top_rec, results)
check('C5 env 关 ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '南', res)
mod.AKO_NOFUTURE_DANGER = _d

print()
print('[D] 接线')
src = open(SRC, encoding='utf-8').read()
check('D1 末道硬闸计算保役让行', 'not _hl_yaku_keep' in src
      and '_guard_leak_yaku_yield(' in src)
check('D2 保役让行留痕', "'保役让行'" in src or '"保役让行"' in src)
check('D3 keep_ids 传入 _ako_apply_final', 'keep_ids=_yaku_keep_ids' in src)
check('D4 终盘死手分支存在', 'elif (AKO_NOFUTURE_DANGER > 0' in src)
check('D5 默认值 6/6', getattr(mod, 'AKO_NOFUTURE_DANGER', None) == 6
      and getattr(mod, 'AKO_NOFUTURE_WALL', None) == 6)
check('D6 函数签名带 keep_ids',
      'def _ako_apply_final(self, top_recommend, results, keep_ids=None)' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
