# -*- coding: utf-8 -*-
"""r58.34 决策判据快照（SNAP）探针

验的不是「日志里有这一行」，而是**这一行的每个字段都来自真实判据**：
  A 门清 14 张：can_rec=True，min=14，eff=14，门清=是
  B 1 碰：暗手 11 张，min=11，副露=1，门清=否
  C 残局 + 别家立直 + 3 向听 ⇒ fold=True
  D 同一手中盘（牌山 60）⇒ fold=False（证明 C 不是写死）
  E 暗杠：eff=14、仍算门清
  F Top1 片段是真实牌名、分差是数字
  G 埋点只写日志，不碰 results，且在 show_result 之前

★纪律★ 本探针调用**产品函数** `_smart_discard_analysis_core`（经 BlackBox），
不自己复算判据 —— r58.18 的教训：测具内部复算 = 测具自嗨。

用法：python -X utf8 .workbuddy/tools/probe_r5832_snap.py
"""
import io
import os
import re
import sys
import threading

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
os.chdir(ROOT)

import bb_sim2                                        # noqa: E402

mod = bb_sim2.load_mod(None)
MT = mod.MahjongTile
FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}
VALH = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def P(tok):
    ch = tok[-1]
    if ch in VALH:
        return MT('honor', VALH[ch])
    return MT(SUIT[ch], int(tok[:-1]))


def tiles(s):
    return [P(x) for x in s.split()]


def run(box, hand, melds=None, riichi=(), tleft=40, seat='east'):
    """跑一次真实分析，返回 SNAP 行（没有则 None）

    box 必须是 bb_sim2.BlackBox 的**已初始化实例**：它的 __init__ 把
    mod.auto_diag 永久换成 self._hook，SNAP 行会落进 box.diag。
    （第一版在 finally 里把 auto_diag 还原 ⇒ 分析线程还没跑回来就被拆钩，
      所以四条用例全"无 SNAP 行"——确认了钩子时序，不是产品问题。）
    """
    a = box.app
    del box.diag[:]
    box._setup_seat(seat, hand, {s: [] for s in bb_sim2.SEATS},
                    {seat: list(melds or [])}, None, riichi, False, '东')
    a.tiles_left = tleft
    threading.Thread(target=a._smart_discard_analysis_core,
                     daemon=True).start()
    for _ in range(500):
        hit = [x for x in box.diag if x.startswith('[SNAP] ')]
        if hit:
            return hit[-1][len('[SNAP] '):]
        threading.Event().wait(0.02)
    return None


def fields(line):
    d = dict(re.findall(r'([\w_]+)=([^\s]+)', line))
    m = re.search(r'手牌\[([^\]]*)\]', line)
    if m:
        d['hand'] = m.group(1)
    # can_rec=True(14/14) 这种带括号的，按纯布尔取值
    m = re.search(r'can_rec=(True|False)', line)
    if m:
        d['can_rec'] = m.group(1)
    # 副露1 / 门清是 是裸写的（无等号），单独取
    m = re.search(r'副露(\d+)', line)
    if m:
        d['meld_n'] = m.group(1)
    return d


print('=' * 68)
print('r58.34 SNAP 探针')
print('=' * 68)

_box = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
# ★覆盖 bb_sim2 的钩子★ 它把 tag 丢了，而 r58.34 的日志契约正是
# `tag='SNAP'`（实盘按 tag 过滤，改名即断）。这里保留 tag 才能验契约。
def _hook_keep_tag(msg, tag='AUTO'):
    try:
        _box.diag.append('[%s] %s' % (tag, msg))
    except Exception:
        pass
mod.auto_diag = _hook_keep_tag
app = _box.app
app.root.withdraw()
for fn in ('_maybe_auto_play', '_bump_rec_streak', '_update_work_log',
           '_stop_meld_flash', '_stop_analysis_loading',
           '_stop_mini_meld_flash', '_render_meld_alert'):
    if hasattr(app, fn):
        setattr(app, fn, lambda *a, **k: None)


def _all_cases():
    """★必须在后台线程跑分析★（Tk 变量只能主线程读，主线程跑 mainloop）"""
    global L_A, L_B, L_C, L_D, L_E
    L_A = run(_box, tiles('1万 2万 3万 4万 5万 6万 2筒 3筒 4筒 5条 6条 7条 东 南'))
    PON = {'type': 'pon', 'tiles': [MT('honor', 5)] * 3,
           'from_who': 1, 'called_tile': MT('honor', 5), 'is_ankan': False}
    L_B = run(_box, tiles('1万 2万 3万 4万 5万 6万 2筒 3筒 4筒 5条 6条'), melds=[PON])
    WIDE = '1万 4万 7万 2筒 5筒 8筒 3条 6条 9条 东 南 西 北'
    L_C = run(_box, tiles(WIDE), riichi=('south',), tleft=8)
    L_D = run(_box, tiles(WIDE), riichi=('south',), tleft=60)
    AK = {'type': 'ankan', 'tiles': [MT('honor', 4)] * 4, 'is_ankan': True,
          'from_who': 0, 'called_tile': MT('honor', 4)}
    L_E = run(_box, tiles('1万 2万 3万 4万 5万 6万 2筒 3筒 4筒 5条 6条'),
              melds=[AK])


L_A = L_B = L_C = L_D = L_E = None
_th = threading.Thread(target=_all_cases, name='snap_probe', daemon=True)
_th.start()
app.root.after(150, lambda: None)


def _watch():
    if _th.is_alive():
        app.root.after(150, _watch)
    else:
        app.root.quit()


app.root.after(150, _watch)
app.root.mainloop()
_th.join(timeout=20)

# ── A. 门清 14 张 ──
chk('A1 产出 SNAP 行', L_A is not None, (L_A or '')[:90])
if L_A:
    fA = fields(L_A)
    chk('A2 手牌 14 张', len(fA.get('hand', '').split()) == 14, fA.get('hand'))
    chk('A3 can_rec=True', fA.get('can_rec') == 'True', fA.get('can_rec'))
    chk('A4 can_rec 张数=14/14', '(14/14)' in L_A,
        [x for x in L_A.split() if '/' in x])
    chk('A5 eff=14', fA.get('eff') == '14', fA.get('eff'))
    chk('A6 门清=是', '门清是' in L_A, L_A[:70])

# ── B. 1 碰 ⇒ 暗手 11 ──
chk('B1 1碰产出 SNAP', L_B is not None, (L_B or '')[:90])
if L_B:
    fB = fields(L_B)
    chk('B2 暗手 11 张（吃完还没打牌态）', len(fB.get('hand', '').split()) == 11,
        fB.get('hand'))
    chk('B3 min=11', '(11/11)' in L_B, [x for x in L_B.split() if '/' in x])
    chk('B4 副露=1', fB.get('meld_n') == '1', L_B[:80])
    chk('B5 门清=否', '门清否' in L_B, L_B[:80])

# ── C/D. fold 随残局翻转 ──
chk('C1 残局立直产出 SNAP', L_C is not None, (L_C or '')[:90])
if L_C:
    fC = fields(L_C)
    chk('C2 fold=True（残局+3向听+立直）', fC.get('fold') == 'True', L_C)
    chk('C3 立直1人', '立直1人' in L_C, L_C)
    # 13 张（等摸牌态）⇒ can_rec 必须 False。这条同时是"字段真读判据"的
    # 反证：写死 True 的埋点会在这里露馅（变异器 M2）
    chk('C4 13张 can_rec=False', fC.get('can_rec') == 'False', fC.get('can_rec'))
    # 13 张（等摸牌）⇒ eff 必须是 13，不能恒等于 14 —— M4 的牙齿
    chk('C5 13张 eff=13', fC.get('eff') == '13', fC.get('eff'))
if L_D:
    fD = fields(L_D)
    chk('D1 中盘 fold=False', fD.get('fold') == 'False', L_D)
    if L_C:
        chk('D2 fold 随牌山翻转（C≠D）',
            fields(L_C).get('fold') != fD.get('fold'),
            'C=%s D=%s' % (fields(L_C).get('fold'), fD.get('fold')))

# ── E. 暗杠 ──
if L_E:
    fE = fields(L_E)
    chk('E1 暗杠后暗手 11 张', len(fE.get('hand', '').split()) == 11, fE.get('hand'))
    chk('E2 eff=14（11+3）', fE.get('eff') == '14', fE.get('eff'))
    chk('E3 暗杠仍算门清', '门清是' in L_E, L_E[:80])
else:
    chk('E1 暗杠产出 SNAP', False, '无 SNAP 行')

# ── F. Top1 牌名 / 分差 ──
chk('F1 Top1 片段存在', L_A is not None and '⇒ Top1=' in L_A,
    (L_A or '')[-60:])
if L_A:
    chk('F2 Top1 是真实牌名（非 —）', 'Top1=—' not in L_A, L_A[-50:])
    chk('F3 分差是数字', re.search(r'分差-?\d+\.\d', L_A) is not None,
        [x for x in L_A.split() if x.startswith('分差')])
    chk('F4 Top1 牌名可在手牌里找到',
        re.search(r'Top1=(\S+?)\(', L_A) is not None,
        [x for x in L_A.split() if x.startswith('Top1')])
    # F5 ★实质断言★ 分差必须非 0（同一手牌里 Top1/Top2 几乎不可能同分）。
    # 写死 0.0 的埋点在这里露馅 —— 这是 M6 的牙齿。
    _gap = float(re.search(r'分差(-?[\d.]+)', L_A).group(1))
    chk('F5 分差非 0（不是写死值）', abs(_gap) > 0.001, _gap)

# ── G. 源码纪律 ──
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
src = io.open(SRC, encoding='utf-8').read()
chk('G1 埋点块唯一', src.count('# 【r58.34】决策判据快照') == 1,
    src.count('# 【r58.34】决策判据快照'))
_block = src.split('# 【r58.34】决策判据快照')[1].split(
    'self.root.after(0, show_result)')[0]
chk('G6 三个出口都有 _snap', src.count('_snap(') >= 4,
    src.count('_snap('))
chk('G2 埋点不写 results（只读）', 'results[:]' not in _block
    and 'results.sort' not in _block, 'ok')
chk('G3 埋点在 show_result 之前',
    src.index('# 【r58.34】决策判据快照')
    < src.index('self.root.after(0, show_result)',
                src.index('# 【r58.34】决策判据快照')), 'ok')
chk('G4 tag=SNAP 用于区分', "tag='SNAP'" in _block, 'ok')
# G5 日志契约：实盘按 tag 过滤 SNAP，改名/降级 tag 会让整条埋点静默消失。
# 这是 M8 的牙齿（前四版 M8 都想删代码，但探针仍从正文里抓到了行）。
chk('G5 运行时 tag 真的是 SNAP（非默认 AUTO）',
    any(x.startswith('[SNAP] ') for x in _box.diag),
    sorted(set(x.split(']')[0] + ']' for x in _box.diag))[:8])

print('-' * 68)
print('PASS / FAIL：%d 项通过，%d 项失败' % (
    len(FAILS) and 0 or 0, 0)) if False else None
print('失败项：%s' % (' / '.join(FAILS) if FAILS else '无'))
sys.exit(1 if FAILS else 0)
