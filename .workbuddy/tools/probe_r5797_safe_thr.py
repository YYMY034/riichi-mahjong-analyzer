# -*- coding: utf-8 -*-
"""r57.97 探针：守门「安全线」抽成常量 `SAFE_DANGER_THR`（默认 8，7 档被否决）

背景（三天 64 次放铳，其中 42 次铳张能在同一决策的 `候选危险度全表` 里查到）：

    档0~5  19 (45%) ｜ **档7  10 (24%)** ｜ 档>=8  11 (26%)

档7 看起来是最大且唯一可修的桶（阈值 8 把它当"安全牌"放行，实盘放铳率
2.54% 是基准 0.23% 的 11 倍）⇒ 试过降到 7。

★A/B 否决（bb_versus，80 seeds 配对）★
    臂         EV点/局   和了%   立直%   放铳%   听牌%
    7（新）      -432    16.2%   26.2%   21.2%   36.2%
    8（旧）      +124    21.2%   32.5%   17.5%   42.5%
    ΔEV = -556，95%CI [-1559, +446]，t = -1.11；四项构成全部同向变差。
⇒ **默认保持 8**；7 只留作开关（`ZSMJ_SAFE_THR=7`）供以后复跑。

本探针因此断言：
  A 常量与钳位（默认 8；下限 6、上限 10）
  B `_apply_danger_guard` 各分支的返回阈值（立直/未立直/终盘/高危/弃和）
  C 分区行为：档8 进 dead、档7 留 safe、keep_ids 豁免、全 dead 退路
  D 源码里不许再有写死的 `threshold = 8`（防"改了常量但某处没接上"）
"""
import io
import os
import subprocess
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r5797', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

FAILS = []


def check(cond, msg):
    print(f"  [{'PASS' if cond else 'FAIL'}] {msg}")
    if not cond:
        FAILS.append(msg)


print('=' * 74)
print('r57.97 探针：守门安全线 8 → 7')
print('=' * 74)


def mk(dangers, tiles=None):
    """按危险度列表造候选；tiles 可指定牌名（用于 keep_ids 断言）。"""
    out = []
    for i, d in enumerate(dangers):
        name = tiles[i] if tiles else ('牌%d' % i)
        out.append({'tile': name, 'danger_score': d})
    return out


def thr(res, **kw):
    """跑一次守门，返回实际阈值（0 = 未生效）。"""
    kw.setdefault('riichi_now', ())
    kw.setdefault('fold_sort', False)
    kw.setdefault('base_shanten', 2)
    kw.setdefault('tiles_left', 30)
    kw.setdefault('keep_ids', None)
    kw.setdefault('opp_tenpai', None)
    return GUI._apply_danger_guard(res, kw['riichi_now'], kw['fold_sort'],
                                   kw['base_shanten'], kw['tiles_left'],
                                   kw['keep_ids'], kw['opp_tenpai'])


# ── A 常量与钳位 ────────────────────────────────────────────────
print('\nA 常量与钳位')
check(mod.SAFE_DANGER_THR == 8, 'A1 默认 SAFE_DANGER_THR == 8（7 档被 A/B 否决，'
      '实得 %r）' % mod.SAFE_DANGER_THR)

_SNIP = (
    'import importlib.util,sys\n'
    'spec=importlib.util.spec_from_file_location("z", %r)\n'
    'm=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n'
    'print(m.SAFE_DANGER_THR)\n' % GUI_FILE
)


def _thr_with_env(val):
    env = dict(os.environ)
    env['ZSMJ_SAFE_THR'] = str(val)
    env.pop('ZSMJ_NO_LOCK', None)
    p = subprocess.run([sys.executable, '-c', _SNIP], env=env,
                       capture_output=True, text=True, timeout=300)
    try:
        return int((p.stdout or '').strip().splitlines()[-1])
    except Exception:
        return None


check(_thr_with_env(7) == 7, 'A2 ZSMJ_SAFE_THR=7 ⇒ 7（可复跑那条被否决的分支）')
check(_thr_with_env(5) == 6, 'A3 ZSMJ_SAFE_THR=5 ⇒ 钳到 6（r56.93 契约下限）')
check(_thr_with_env(12) == 10, 'A4 ZSMJ_SAFE_THR=12 ⇒ 钳到 10（危险度上限）')

# ── B 各分支的返回阈值 ──────────────────────────────────────────
print('\nB 返回阈值（每条都断言"档8 到底算不算 dead"）')
r = mk([0, 3, 6, 7, 9])
t = thr(r)
check(t == 8, 'B1 无立直·中盘 ⇒ 8（实得 %r）' % t)

r = mk([0, 3, 6, 7, 9])
t = thr(r, riichi_now=(2,), base_shanten=0)
check(t == 8, 'B2 有立直·已听牌 ⇒ 8（实得 %r）' % t)

r = mk([0, 3, 6, 7, 9])
t = thr(r, riichi_now=(2,), base_shanten=1)
check(t == 6, 'B3 有立直·一向听（KINGDOM_PUSH_1SHANTEN=False）⇒ 6（实得 %r）' % t)

r = mk([0, 3, 6, 7, 9])
t = thr(r, riichi_now=(2,), base_shanten=2)
check(t == 6, 'B4 有立直·二向听 ⇒ 6（实得 %r）' % t)

r = mk([0, 3, 6, 7, 9])
t = thr(r, tiles_left=10)
check(t == 6, 'B5 终盘（牌山 10）⇒ min(8, ENDGAME_DANGER_MIN=6) = 6（实得 %r）' % t)

r = mk([0, 3, 6, 7, 9])
t = thr(r, opp_tenpai=85)
check(t == 6, 'B6 无立直·最高对手听牌率 85%% ⇒ 6（实得 %r）' % t)

r = mk([0, 3, 6, 7, 9])
t = thr(r, opp_tenpai=70)
check(t == 7, 'B7 无立直·听牌率 70%% ⇒ 预警档收紧到 7（实得 %r）' % t)

r = mk([0, 3, 6, 7, 9])
t = thr(r, fold_sort=True)
check(t == 0, 'B8 全弃模式 ⇒ 0，不介入（实得 %r）' % t)

# ── C 分区行为 ──────────────────────────────────────────────────
print('\nC 分区行为')
r = mk([9, 7, 0, 6], tiles=['d9', 's7', 's0', 's6'])
thr(r)
order = [x['tile'] for x in r]
check(order[:3] == ['s7', 's0', 's6'], 'C1 档7/档0/档6 留在 safe 段（实得 %r）' % order)
check(order[3:] == ['d9'], 'C2 只有档9 被挪到 dead 段（实得 %r）' % order)

# 档8 是"安全/危险"的分界：>= 8 必须 dead（旧判据写成 <9 会漏）
r = mk([8, 0], tiles=['d8', 's0'])
thr(r)
check([x['tile'] for x in r] == ['s0', 'd8'],
      'C3 档8 恰好等于阈值 ⇒ 必须 dead（边界不许写成严格大于）')

# 档6 是"安全/危险"的分界：r56.93 契约要求 6 仍然算安全
r = mk([6], tiles=['only6'])
thr(r)
check(r[0]['tile'] == 'only6' and thr(mk([6])) == 0,
      'C4 只有一张档6 ⇒ 全 safe ⇒ 返回 0（分区无意义，不误判）')

r = mk([10, 0], tiles=['danger', 'safe'])
thr(r, keep_ids={id(r[0])})
check([x['tile'] for x in r] == ['danger', 'safe'],
      'C5 keep_ids 里的档10 被豁免、不进 dead 段')

r = mk([8, 9, 10], tiles=['x8', 'x9', 'x10'])
t = thr(r)
check(t == 8, 'C6 全 dead 时阈值仍原样返回（供调用方留痕）（实得 %r）' % t)
check([x['tile'] for x in r] == ['x8', 'x9', 'x10'],
      'C7 全 dead 退路：按危险度升序（最不危险打头），不是放弃守门')

# ── D 源码不许再有写死的 threshold = 8 ──────────────────────────
print('\nD 源码接线')
src = open(GUI_FILE, encoding='utf-8').read()
check('threshold = 8' not in src,
      'D1 源码里已无写死的 `threshold = 8`（否则某条分支没接到常量上）')
check(src.count('threshold = SAFE_DANGER_THR') == 3,
      'D2 三条分支（立直·已听牌 / 立直·一向听 / 无人立直）都改成了常量'
      '（实得 %d 处）' % src.count('threshold = SAFE_DANGER_THR'))
check("ZSMJ_SAFE_THR', '8'" in src,
      'D3 默认值写的是 8（7 档已被 A/B 否决，别偷偷改回 7）')

print('\n' + '=' * 74)
if FAILS:
    print('FAILED %d 项：' % len(FAILS))
    for f in FAILS:
        print('  · ' + f)
    sys.exit(1)
print('ALL PASS')
