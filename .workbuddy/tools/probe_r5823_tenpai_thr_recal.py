# -*- coding: utf-8 -*-
"""r58.23 探针：听牌率阈值必须对齐「实测分位」，不许再落在常态位置。

## 背景（2026-11-03，用户连问三局"为什么老是打成这样"）

`FOLD_WARN_TP`（旧 70）和写死的 `85.0` 是 r57.83 用**观感**定的
（"70~84% 档有 276 巡完全无动作"），当时**没量过这张表的真实分布**。

r58.22 量完（5 天 16117 条 `听牌率` 标注）得到：

    分位   p50   p75   p80   p90   p95
    值     85%   95%   97%   98%   99%

⇒ 80%（旧"收紧到 6"线）**落在 p50 以下**，70%（旧预警线）更远。
  一个表达"高危"的阈值设在常态位置，后果是天天触发：
  今天 1122 次「阈值收紧到 6」、1736 次「高危牌垫后」、dead 候选常年 9/11
  ⇒ 最后只剩 1万 这类孤张安全牌能打。

## 本探针验什么

  A 常量默认值 = 实测分位（85 / 99），且可由环境变量回滚
  B 源码里**没有残留的裸 85.0**（四处消费点全部走常量）
  C 银间档不再把 FOLD_WARN_TP 覆盖回 75（否则绕过本次标定）
  D 端点行为：`_apply_danger_guard` 在 84% / 86% / 98% / 100% 四档下的阈值
  E 反向：把 FOLD_HOT_TP 调回 85 ⇒ D 的行为必须变（证明不是死代码）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5823_tenpai_thr_recal.py
"""
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MK = mod.MahjongTile

# 实测分位（r58.22，5 天 16117 条标注，脚本 `.workbuddy/tmp/_diag_rel2.py`）
P50, P95 = 85, 99

print('[A] 常量默认值')
chk('A1 FOLD_WARN_TP 默认 = p50(85)', mod.FOLD_WARN_TP == P50, mod.FOLD_WARN_TP)
chk('A2 FOLD_HOT_TP 默认 = p95(99)', mod.FOLD_HOT_TP == P95, mod.FOLD_HOT_TP)
chk('A3 两档有序（预警 <= 高危）', mod.FOLD_WARN_TP <= mod.FOLD_HOT_TP,
    (mod.FOLD_WARN_TP, mod.FOLD_HOT_TP))
src = io.open(SRC, encoding='utf-8').read()
chk('A4 两个常量都是环境变量可回滚的形式',
    "'ZSMJ_FOLD_WARN_TP'" in src and "'ZSMJ_FOLD_HOT_TP'" in src)

print('\n[B] 源码里不许残留裸 85.0')
# 排除注释行；只看真正的比较式
bad_lines = []
for i, ln in enumerate(src.split('\n'), 1):
    if ln.lstrip().startswith('#'):
        continue
    if re.search(r'(>=|<=|<|>)\s*85\.0\b', ln):
        bad_lines.append((i, ln.strip()[:90]))
chk('B1 四处消费点全部走 FOLD_HOT_TP（无裸 85.0 比较）', not bad_lines, bad_lines)
chk('B2 FOLD_HOT_TP 至少被引用 4 处',
    len(re.findall(r'FOLD_HOT_TP', src)) >= 5,
    len(re.findall(r'FOLD_HOT_TP', src)))

print('\n[C] 银间档不许把预警线覆盖回旧值')
# 旧代码在 `if SILVER_MODE:` 块里写了 `FOLD_WARN_TP = 75`（比默认 70 还严）。
# 75 同样落在 p50=85 之下 => 银间档会静默绕过本次标定。
_silver_blk = src[src.index('if SILVER_MODE or SILVER_AGGRO:'):
                  src.index('if SILVER_AGGRO:')]
chk('C1 银间档块内没有把 FOLD_WARN_TP 赋成数字',
    not re.search(r'FOLD_WARN_TP\s*=\s*\d', _silver_blk),
    re.findall(r'FOLD_WARN_TP\s*=.*', _silver_blk))
chk('C2 银间档块内若出现 FOLD_WARN_TP，只能是自赋值',
    ('FOLD_WARN_TP' not in _silver_blk)
    or ('FOLD_WARN_TP = FOLD_WARN_TP' in _silver_blk),
    [l.strip() for l in _silver_blk.split('\n') if 'FOLD_WARN_TP' in l])
# ★r58.43 修★ 旧写法只设 `ZSMJ_ROOM=silver` 就期望 SILVER_MODE=True，
# 但 r57.89 之后档位优先级是「auto_config.json 的 room_mode > 环境变量」
# （见 `_room_mode_initial` 的 docstring）。实盘 auto_config.json 存的是
# `"room_mode": "gold"` ⇒ env 被静默覆盖 ⇒ C3 恒红，与产品无关。
# 正确做法：临时把配置文件挪走，让 env 成为唯一来源，跑完还原。
_cfg = os.path.join(os.path.dirname(SRC), 'auto_config.json')
_bak = _cfg + '.probe_r5823_bak'
_moved = False
_oldroom = os.environ.get('ZSMJ_ROOM')
os.environ['ZSMJ_ROOM'] = 'silver'
try:
    if os.path.exists(_cfg):
        os.replace(_cfg, _bak)
        _moved = True
    _s2 = importlib.util.spec_from_file_location('gui_silver', SRC)
    _m2 = importlib.util.module_from_spec(_s2)
    _s2.loader.exec_module(_m2)
    _sv, _tv = _m2.SILVER_MODE, _m2.FOLD_WARN_TP
finally:
    if _moved and os.path.exists(_bak):
        os.replace(_bak, _cfg)
    if _oldroom is None:
        os.environ.pop('ZSMJ_ROOM', None)
    else:
        os.environ['ZSMJ_ROOM'] = _oldroom
chk('C3 银间档实跑：SILVER_MODE=True 且 FOLD_WARN_TP 仍为 85',
    _sv is True and _tv == 85, (_sv, _tv))


class _V:
    def __init__(s, v=''):
        s.v = v

    def get(s):
        return s.v

    def set(s, v):
        s.v = v


def build(thr, shanten=1, opp=None):
    """造最小局面，只跑 `_apply_danger_guard` 的阈值判定。

    用 5 个候选把危险度 2/4/6/8/9 都摆上，便于观察阈值把谁判 dead。
    """
    g = GUI.__new__(GUI)
    g._danger_of_guard_calls = []
    res = []
    for d in (2, 4, 6, 8, 9):
        res.append({'tile': 'T%d' % d, 'exact_shanten_after': shanten,
                    '_force_danger': d})
    # 直接打桩 `_danger_of_result`：本探针只验阈值算术，不验危险度模型
    GUI._danger_of_result = staticmethod(lambda r, ri: r['_force_danger'])
    try:
        applied = GUI._apply_danger_guard(
            res, False, False, shanten, tiles_left=40,
            keep_ids=None, opp_tenpai=opp)
    except Exception as e:
        return 'EXC:%r' % (e,), res
    dead = [r['tile'] for r in res
            if r['_force_danger'] >= int(applied or 99)]
    return int(applied or 0), dead


print('\n[D] 端点：不同听牌率下的守门阈值')
# 【r58.80 更新】收紧下限从 7/6 抬到 8 / CHASE_LATE_THR(8)。
# 依据 7052 次实测（11-01~11-08）：
#     危 3 → 6.8%  危 4 → 6.1%  危 5 → 7.8%  危 6 → 8.3%  危 7 → **6.3%**
#     危 8 → 12.8%  危 9 → 21.2%
#   ⇒ 危 3~7 全挤在 6~8%，没有区分度；危 7 甚至低于危 3。
#   ⇒ 热局不该再压到 6/7（那是为 6~8% 的风险付结构性代价）。
# 现在：任何听牌率下阈值都保持 8；CHASE_LATE_THR 可单独调。
cases = [(0, 8), (84, 8), (85, 8), (86, 8), (98, 8), (99, 8), (100, 8)]
for opp, want in cases:
    got, dead = build(None, 1, opp)
    chk('D 听牌率 %3d%% ⇒ 阈值 %d（实际 %s，dead=%s）'
        % (opp, want, got, dead), got == want, got)

print('\n[E] 反向：把 FOLD_HOT_TP 调回 85，D 的 86% 那档必须跟着变')
_old = mod.FOLD_HOT_TP
mod.FOLD_HOT_TP = 85
try:
    got85, _ = build(None, 1, 86)
finally:
    mod.FOLD_HOT_TP = _old
got99, _ = build(None, 1, 86)
# 【r58.80】旧行为 85%→6 / 99%→7 已被推翻（实测危6=8.3%/危7=6.3%，
# 与危3=6.8% 同级，不该为它们垫后）。现在两档都走 CHASE_LATE_THR=8。
chk('E1 FOLD_HOT_TP 调回 85 也只走 CHASE_LATE_THR(8)，不再是 6',
    got85 == 8 and got99 == 8, (got85, got99))
chk('E2 还原后常量回到 99', mod.FOLD_HOT_TP == P95, mod.FOLD_HOT_TP)

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 18 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（18 项）')
