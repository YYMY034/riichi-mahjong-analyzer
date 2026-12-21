# -*- coding: utf-8 -*-
"""r57.52 回归探针 —— 「无立直局，局面高危时守门阈值收紧到 7」。

背景（2026-10-29 数据盘点：52 场 / 865 本场 / 9 份工作日志）
------------------------------------------------------------
放铳率 16.8%（四麻金之间典型 11~13%），和牌率 21.8% 正常
⇒ 不是做不出牌，是赔出去太多。

单张牌危险度的 97.7% 落在「无警告」区（放铳率 0.6%）——
放铳绝对量集中在低分区，这是**基率问题**，抬刻度救不了。
（反证：把阈值从 9 降到 5 也只多挡住 21% 的放铳。）

局面级信号才有区分度（9 份日志 / 8928 次出牌 / 214 次放铳）：
    最高听牌率  0~40%  出牌 212  放铳  5 =  2.4%
               40~60%  出牌 292  放铳 14 =  4.8%
               60~80%  出牌 365  放铳 23 =  6.3%
               80~95%  出牌 325  放铳 39 = 12.0%
               95~100% 出牌 223  放铳 25 = 11.2%
⇒ 单调、5 倍区分度。

候选危险度分布（156 条全表 / 1620 条目）：
    0~4 分 37.9% | 5~7 分 33.0%（7 分独占 23.5%，最大单档）| 8~10 分 29.1%
⇒ 7 分是「有点危险但不确定」的垃圾桶，正好卡在守门线 8 下面一格。

修法：`_apply_danger_guard(..., opp_tenpai=None)`，
     无立直 + 最高听牌率 >= 80 + 未听牌(base_shanten>=1) ⇒ threshold 8→7。
     已听牌一律不动（r57.50 已用 EV 算过拆听牌是负期望）。

跑法：
  C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe \
      .workbuddy/tools/probe_r5752_highrisk_thr.py
退出码：0 = 全 PASS；1 = 有 FAIL
"""
import importlib.util
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))
spec = importlib.util.spec_from_file_location('mj_probe_r5752', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5752'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
MT = CUR.MahjongTile
GUI = CUR.CompleteMahjongRecordEnhancedGUI

FAILS = []
NPASS = [0]


def ck(name, cond, extra=''):
    if cond:
        NPASS[0] += 1
        print('[PASS] %s' % name)
    else:
        FAILS.append(name)
        print('[FAIL] %s %s' % (name, extra))


def cand(tile, danger):
    return {'tile': tile, 'danger_score': danger, 'opp_danger': {},
            'shanten_change': 0, 'total_score': 0.0}


def mk():
    """6 张候选：危险度 9 / 7 / 7 / 5 / 0 / 0"""
    return [cand('5万', 9), cand('3筒', 7), cand('7条', 7),
            cand('2万', 5), cand('4万', 0), cand('9筒', 0)]


def order(rs):
    return [str(x.get('tile')) for x in rs]


# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T1  阈值矩阵：riichi_now × base_shanten × opp_tenpai')
print('=' * 72)
CASES = [
    # (riichi, shanten, opp_tenpai, 期望阈值, 说明)
    # ★r57.97 把写死的 8 抽成了常量 SAFE_DANGER_THR，但默认仍是 8
    #   （降到 7 的 A/B 是净负，已否决）⇒ 下面期望值维持原样。★
    (False, 1, None, 8, 'T1.1 不传 opp_tenpai ⇒ 阈值 8（零变化）'),
    (False, 1, 69.9, 8, 'T1.2 听牌率 69.9% ⇒ 仍 8（不到预警线 70）'),
    (False, 1, 70.0, 7, 'T1.3 听牌率 70.0% 预警档 ⇒ 收紧到 7'),
    (False, 1, 84.9, 7, 'T1.4 听牌率 84.9% ⇒ 仍 7（85% 才再收一档）'),
    (False, 1, 85.0, 6, 'T1.5 听牌率 85% ⇒ 收紧到 6（实锤听牌）'),
    (False, 2, 90.0, 6, 'T1.6 二向听也收紧 ⇒ 6'),
    (False, 0, 96.0, 8, 'T1.7 已听牌(0) ⇒ 不收紧，仍 8（不许拆听牌）'),
    (True, 1, 96.0, 6, 'T1.8 有立直者 ⇒ 走原 6，不受影响'),
    (True, 0, 96.0, 8, 'T1.9 有立直者 + 已听牌 ⇒ 原 8，不受影响'),
]
for _ri, _sh, _tp, _want, _desc in CASES:
    _r = mk()
    _thr = GUI._apply_danger_guard(_r, _ri, False, _sh, tiles_left=60,
                                   opp_tenpai=_tp)
    ck(_desc, _thr == _want, 'got=%r want=%r' % (_thr, _want))

# 终盘优先：牌山 <=12 时阈值本来就是 6，收紧不该把它抬回去
_r = mk()
_thr = GUI._apply_danger_guard(_r, False, False, 1, tiles_left=10,
                               opp_tenpai=96.0)
ck('T1.9 终盘(牌山10) + 高危 ⇒ 仍取 6（min 语义，不抬回去）',
   _thr == 6, 'got=%r' % (_thr,))

# 全弃模式优先
_r = mk()
_thr = GUI._apply_danger_guard(_r, False, True, 1, tiles_left=60,
                               opp_tenpai=96.0)
ck('T1.10 全弃模式 ⇒ 返回 0（不动），与旧行为一致',
   _thr == 0, 'got=%r' % (_thr,))

# 异常输入不抛
_r = mk()
try:
    _thr = GUI._apply_danger_guard(_r, False, False, 1, tiles_left=60,
                                   opp_tenpai='abc')
    _ok = _thr == 8
except Exception as e:
    _ok = False
    _thr = 'raise:%s' % e
ck('T1.11 opp_tenpai 是脏数据 ⇒ 静默回落 8，不抛', _ok, 'got=%r' % (_thr,))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T2  分区行为：7 分档是否真的从 safe 挪进 dead')
print('=' * 72)

# 2.1 不传 opp_tenpai ⇒ 7 分留在 safe 段（旧行为：只有 9 分那张被垫后）
_r = mk()
_thr = GUI._apply_danger_guard(_r, False, False, 1, tiles_left=60)
_o = order(_r)
ck('T2.1 旧行为：只有 9 分被垫到最后，7 分档仍在 safe 段',
   _thr == 8 and _o[-1] == '5万'
   and _o.index('3筒') < _o.index('5万') and _o.index('7条') < _o.index('5万'),
   'order=%r thr=%r' % (_o, _thr))

# 2.2 高危（85%+）⇒ 6 分及以上进 dead 段（排到所有 0 分牌之后），Top1 变成 5 分牌
_r = mk()
_thr = GUI._apply_danger_guard(_r, False, False, 1, tiles_left=60,
                               opp_tenpai=96.0)
_o = order(_r)
ck('T2.2 高危(85%+)：阈值 6，7 分档被垫到 0 分牌之后 ⇒ Top1 = 2万（5 分）',
   _thr == 6 and _o[0] == '2万'
   and _o.index('3筒') > _o.index('9筒') and _o.index('7条') > _o.index('9筒'),
   'order=%r thr=%r' % (_o, _thr))
ck('T2.3 高危：5 分档仍在 safe 段（只动 6+ 分，不动 5）',
   _o.index('2万') < _o.index('3筒'),
   'order=%r' % (_o,))

# 2.4 已听牌 + 高危 ⇒ 7 分仍在 safe 段（不拆听牌）
_r = mk()
_thr = GUI._apply_danger_guard(_r, False, False, 0, tiles_left=60,
                               opp_tenpai=96.0)
_o = order(_r)
ck('T2.4 已听牌(0) + 高危 ⇒ 阈值仍 8，7 分留在 safe 段',
   _thr == 8 and _o.index('3筒') < _o.index('5万')
   and _o.index('7条') < _o.index('5万'),
   'order=%r thr=%r' % (_o, _thr))

# 2.5 全危险（都是 7 分）⇒ 走 _all_dead，按危险度升序，不自否决
_r = [cand('1万', 7), cand('2万', 7), cand('3万', 7)]
_thr = GUI._apply_danger_guard(_r, False, False, 1, tiles_left=60,
                               opp_tenpai=96.0)
ck('T2.5 全 7 分 ⇒ _all_dead 分支接管（返回 6，不崩、不清空）',
   _thr == 6 and len(_r) == 3,
   'thr=%r len=%d' % (_thr, len(_r)))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T3  零回归：opp_tenpai=None 与旧签名逐位一致')
print('=' * 72)
_diff = []
for _ri in (False, True):
    for _sh in (0, 1, 2):
        for _tl in (0, 10, 60):
            a = mk()
            b = mk()
            ta = GUI._apply_danger_guard(a, _ri, False, _sh, tiles_left=_tl)
            tb = GUI._apply_danger_guard(b, _ri, False, _sh, tiles_left=_tl,
                                         opp_tenpai=None)
            if ta != tb or order(a) != order(b):
                _diff.append((_ri, _sh, _tl, ta, tb, order(a), order(b)))
ck('T3.1 全 18 组 (riichi×shanten×tiles_left) 不传 opp_tenpai ⇒ 完全一致',
   not _diff, 'diff=%r' % (_diff[:3],))

# 只有「无立直 + 未听牌 + 高危 + 非终盘」这一格应该变
_changed = []
for _ri in (False, True):
    for _sh in (0, 1, 2):
        a = mk()
        b = mk()
        ta = GUI._apply_danger_guard(a, _ri, False, _sh, tiles_left=60)
        tb = GUI._apply_danger_guard(b, _ri, False, _sh, tiles_left=60,
                                     opp_tenpai=96.0)
        if ta != tb or order(a) != order(b):
            _changed.append((_ri, _sh, ta, tb))
ck('T3.2 高危只在 (无立直, 未听牌) 两格生效 —— 立直局与已听牌零变化',
   sorted(_changed) == sorted([(False, 1, 8, 6), (False, 2, 8, 6)]),
   'changed=%r' % (_changed,))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T4  源码在位（防"改了但没接上"）')
print('=' * 72)
src = io.open(SRC, encoding='utf-8').read()

ck('T4.1 _apply_danger_guard 签名含 opp_tenpai',
   'def _apply_danger_guard(results, riichi_now, fold_sort, base_shanten,'
   in src.replace('\r\n', '\n')
   and 'opp_tenpai=None' in src,
   '签名未改')
ck('T4.2 阈值收紧逻辑在位（r57.83 分级：预警档 FOLD_WARN_TP + 85% 两档）',
   'FOLD_WARN_TP' in src and '_otp >= 85.0' in src
   and 'threshold = min(threshold, 7)' in src
   and 'threshold = min(threshold, 6)' in src,
   '判据缺失')
ck('T4.3 收紧只作用于无立直局（`not riichi_now` 守卫）',
   'if not riichi_now and opp_tenpai is not None:' in src,
   '守卫缺失')
ck('T4.4 用 min 语义（不把终盘的 6 抬回 7）',
   'threshold = min(threshold, 7)' in src,
   '未用 min')
ck('T4.5 调用点把 opp_tenpai 传进 _apply_danger_guard',
   'keep_ids=_yaku_keep_ids, opp_tenpai=_opp_tp)' in src,
   '调用点未接线')
ck('T4.6 调用点先算 _opp_tp（_max_opponent_tenpai_rate）',
   '_opp_tp = self._max_opponent_tenpai_rate()' in src,
   '未取听牌率')
ck('T4.7 阈值收紧时写 DEFENSE 留痕',
   '守门阈值收紧到' in src,
   '无留痕')

# ══════════════════════════════════════════════════════════════════════
print()
print('=' * 72)
print(' 结果：%d PASS / %d FAIL' % (NPASS[0], len(FAILS)))
if FAILS:
    for f in FAILS:
        print('   FAIL: %s' % f)
print('=' * 72)
sys.exit(1 if FAILS else 0)
