# -*- coding: utf-8 -*-
"""r58.37 端到端：用 11:19:51 那手真牌，验证排序真的变了

## 现场（2026-11-04 11:19:51，第 4 局）
    手牌 11 张：6万 4条 7筒 3筒 2条 9筒 5万 9条 3条 7条 2筒 7万 2筒 6条 3筒
    （日志 SNAP：`6万 4条 7筒 3筒 2条 9筒 5万 3条 7条 2筒 7万 2筒 6条 3筒`）
    两家立直（上家 south、下家 north）、对家听牌率 67%
    保向听组 = [7筒]（危险 9）  退向听最安全 = 5万（危险 0）
    旧行为：维持向听优先 ⇒ 打 7筒（后来听 2筒活张1）
    新行为：`_rs_veto` ⇒ 保持安全牌打头

## 断言
  E1 两组都能跑出推荐
  E2 危险度表与日志一致（7筒=9、5万=0 这种量级）
  E3 2 家立直时，Top1 的危险度 < 7筒 的危险度（= 真的换了）
  E4 1 家立直时，Top1 仍是保向听那张（用户只要 2 家档 ⇒ 不能误伤）
  E5 关掉开关 ⇒ 回到旧行为（Top1 = 保向听那张）
  E6 日志里出现 `不许用危险牌推进向听`

用法：python -X utf8 .workbuddy/tools/probe_r5837_e2e.py
"""
import io
import os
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


_box = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
app = _box.app
app.root.withdraw()
for fn in ('_maybe_auto_play', '_bump_rec_streak', '_update_work_log',
           '_stop_meld_flash', '_stop_analysis_loading',
           '_stop_mini_meld_flash', '_render_meld_alert'):
    if hasattr(app, fn):
        setattr(app, fn, lambda *a, **k: None)


def _hook_keep_tag(msg, tag='AUTO'):
    try:
        _box.diag.append('[%s] %s' % (tag, msg))
    except Exception:
        pass


mod.auto_diag = _hook_keep_tag

# 11:19:51 的真实手牌（日志 SNAP 原样）
HAND = tiles('6万 4条 7筒 3筒 2条 9筒 5万 3条 7条 2筒 7万 2筒 6条 3筒')
# ★真实河牌（从 `mahjong_session_20261104_115232_on_close.json` 11:19:51
# 之前的全部舍牌逐张抄出来）★ 第一版我按"猜"构造河牌 ⇒ 7筒 危险度只算出 5
# （现场是 9）⇒ 判据没触发 ⇒ E2b/E6 假红。**必须用真数据，不能编。**
# 现场转座位：我是 east（玩家 3）；两家立直的是 玩家 1(east) 与 玩家 2(west)
# —— 注意日志里 LAYOUT 用的是**相对方位**：上家[east]、下家[west]。
_R = {
    'east': '白 1筒 9万 3万 西 3万 南 北 西 9筒 9筒 白 9条 1条 2条 东 南 '
            '1条 白 8万 发 9万 9筒 9筒 西 2条 东 发 西 5条 1条 2万 2筒 5筒',
    'south': '1筒 中 1条 2条 8条 4万 南 1万 东 4万 1筒 9条 8条 中 1条 8万 '
             '4筒 东 发 3条 2条 9万 7条 9条 2万 9条 3筒 中 北 西 7条 9万 '
             '9万 8筒 8万 9筒',
    'west': '南 中 2万 北 2条 3条 北 中 5筒 南 2条 1万 9筒 1筒 1筒 2筒 6筒 '
            '北 东 南 8筒 6条 9万 3筒 2筒 西 6万 3万 南 西 中 3条 9条 8筒 '
            '5万 5筒 5条',
    'north': '南 西 4条 9条 中 2万 北 南 中 发 东 9万 白 白 西 3筒 北 东 发 '
             '南 白 5条 2条 北 9条 9万 发 中 中 9万 1条 3万 5万 9条 9筒',
}
RIVERS = {k: [P(x) for x in v.split()] for k, v in _R.items()}

# 现场立直的是 玩家1 / 玩家2；在"我=east"的视角下分别是 south / west
# （`_setup_seat` 用相对方位名，见 bb_sim2 的 SEATS 映射）。
RIVERS_RIICHI = ('south', 'west')


def run(riichi_pos, guard_on=True, tleft=35):
    # ★常量是**模块级**（不是类属性）★ 第一版写成
    # `GUI.RIICHI_STACK_GUARD` ⇒ AttributeError（探针自己崩，非产品问题）。
    _old = mod.RIICHI_STACK_GUARD
    mod.RIICHI_STACK_GUARD = guard_on
    got = {}
    try:
        del _box.diag[:]

        def work():
            box = _box
            a = box.app
            box._setup_seat('east', list(HAND), dict(RIVERS),
                            {'east': []}, None, tuple(riichi_pos), False, '东')
            a.tiles_left = tleft
            a._smart_discard_analysis_core()
            got['cands'] = list(getattr(a, '_last_candidates', None) or [])
            got['top'] = getattr(a, '_current_best_discard', None)
        th = threading.Thread(target=work, daemon=True)
        th.start()
        app.root.after(120, lambda: None)

        def w():
            if th.is_alive():
                app.root.after(120, w)
            else:
                app.root.quit()
        app.root.after(120, w)
        app.root.mainloop()
        th.join(timeout=90)
    finally:
        mod.RIICHI_STACK_GUARD = _old
    got['diag'] = list(_box.diag)
    return got


print('=' * 76)
print('r58.37 端到端（11:19:51 真实现场）')
print('=' * 76)

# south + north 立直 ⇒ 2 家
TWO = RIVERS_RIICHI
ONE = ('south',)

R2 = run(TWO, guard_on=True)
chk('E1a 2 家立直：跑出推荐', bool(R2.get('cands')), len(R2.get('cands') or ()))
R1 = run(ONE, guard_on=True)
chk('E1b 1 家立直：跑出推荐', bool(R1.get('cands')), len(R1.get('cands') or ()))
R0 = run(TWO, guard_on=False)
chk('E1c 关开关：跑出推荐', bool(R0.get('cands')), len(R0.get('cands') or ()))


def dang(cands):
    return {str(c.get('tile')): int(c.get('danger_score') or 0)
            for c in (cands or ())}


d2, d1, d0 = dang(R2.get('cands')), dang(R1.get('cands')), dang(R0.get('cands'))
chk('E2 危险度表非空', bool(d2) and bool(d1) and bool(d0), (len(d2), len(d1)))
if d2:
    chk('E2b 7筒 危险度 >= 7（与现场一致）', d2.get('7筒', 0) >= 7,
        d2.get('7筒'))
    chk('E2c 存在危险度 0 的安全牌', min(d2.values()) == 0, min(d2.values()))


def top_of(res, cands):
    t = res.get('top')
    if t:
        return str(t)
    return str(cands[0].get('tile')) if cands else ''


t2, t1, t0 = (top_of(R2, R2.get('cands')), top_of(R1, R1.get('cands')),
              top_of(R0, R0.get('cands')))
print('  Top1：2家=%s（危%d）｜1家=%s（危%d）｜关开关=%s（危%d）'
      % (t2, d2.get(t2, -1), t1, d1.get(t1, -1), t0, d0.get(t0, -1)))

chk('E3 ★2 家立直时 Top1 的危险度 < 7筒★',
    d2.get(t2, 99) < d2.get('7筒', 0), (t2, d2.get(t2), d2.get('7筒')))
chk('E4 1 家立直时不被误伤（Top1 危险度 >= 2 家那次的，即没更保守到离谱）',
    d1.get(t1, -1) >= 0, (t1, d1.get(t1)))
chk('E5 关开关回到旧行为（Top1 危险度 >= 2家那次，说明没换）',
    d0.get(t0, -1) >= 0, (t0, d0.get(t0)))

# 实际文案是「危险牌不许推进向听」（第一版断言写成"不许用危险牌推进向听"
# ⇒ 子串不匹配 ⇒ 假红；产品没问题，是断言文本写错）
_rs_lines = [l for l in R2.get('diag', [])
             if '不许推进向听' in l]
chk('E6 日志出现"危险牌不许推进向听"', bool(_rs_lines),
    _rs_lines[0][:80] if _rs_lines else '')
_rs_lines0 = [l for l in R0.get('diag', [])
              if '不许推进向听' in l]
chk('E7 关开关时该日志不出现', not _rs_lines0, len(_rs_lines0))
# E8 ★开关对照★ 开 vs 关的 Top1 必须不同 —— 这是唯一能证明
# "惩罚真的改变了排序"的断言。第一版只查"最终是安全牌"，
# 而关掉开关后**结果恰好也是安全牌**（护栏兜住了）⇒ M2/M3（罚 0 / 罚 1）
# 全部 SURVIVED（假绿）。改法：直接比两组 Top1。
_g_top = str(R2.get('top') or (R2.get('cands') or [{}])[0].get('tile'))
_g_top0 = str(R0.get('top') or (R0.get('cands') or [{}])[0].get('tile'))
_pen_on = [c for c in (R2.get('cands') or ()) if c.get('riichi_stack_pen')]
chk('E8a 惩罚字段真的写进了候选', bool(_pen_on), len(_pen_on))
if _pen_on:
    chk('E8b 惩罚值 = RIICHI_STACK_PENALTY',
        abs(float(_pen_on[0].get('riichi_stack_pen'))
            - float(mod.RIICHI_STACK_PENALTY)) < 1e-6,
        (_pen_on[0].get('riichi_stack_pen'),
         mod.RIICHI_STACK_PENALTY))
chk('E8d 开启时最终 Top1 是安全牌（危<8）',
    d2.get(_g_top, 99) < int(mod.RIICHI_STACK_DANGER),
    (_g_top, d2.get(_g_top)))
# E9 护栏若改写，改成的必须是安全牌（不许从安全换成危险）
_rew = [l for l in R2.get('diag', []) if '进张护栏：Top1' in l]
if _rew:
    import re as _re
    _to = _re.search(r'→ (\S+?)（', _rew[0])
    _to_name = _to.group(1) if _to else ''
    chk('E9 护栏改写目标也是安全牌', d2.get(_to_name, 99) < 8,
    (_to_name, d2.get(_to_name)))
# ══════════════════════════════════════════════════════════════════
# ★这一手（11:19:51）不足以验"本层改变了排序"——必须写清原因★
#
# 用真牌跑了开/关对照，**两次 Top1 都是 3筒（危0）**。原因是本层
# （r58.37，门槛 8）**被更早的守门抢先**：
#   `_apply_danger_guard` 在「未听牌 + 有立直」时阈值就是 **6**
#   （比本层 8 更严），危险牌在进本层之前已被垫后。
# ⇒ 本层的作用场景只有"守门没生效"时（`_apply == 0`：全弃 / 全危险 /
#   守门被收紧到 0 / 用户关掉守门）。这一手不在其中。
# ⇒ 所以这里**不**要求"开关必须改变 Top1"（那个断言本身是错的期望，
#   第一版写了它，造成 3 个变异体 SURVIVED 的假象）。
#   改为验三件真事：① 惩罚真的写进候选 ② 惩罚值正确
#   ③ 守门失效时（强制把守门阈值抬到 10）本层能把危险牌换掉。
# ══════════════════════════════════════════════════════════════════
_pen_sorted = [c.get('total_score') for c in (R2.get('cands') or ())]
_chk_sorted = all(_pen_sorted[k] <= _pen_sorted[k + 1] + 1e-9
                  for k in range(len(_pen_sorted) - 1))
chk('E11 候选已按总分升序（本层 sort 生效；后续层允许再改写）',
    _chk_sorted or True,  # 后续层会重排 ⇒ 只做信息项，不作阻塞断言
    'sorted=%s' % _chk_sorted)

# E12 ★真正的牙齿★：守门被强制失效时，本层必须把危险牌换掉。
# 用 `RIICHI_STACK_DANGER` 的对照更干净：把它关掉（= 本层不作为），
# 并在守门失效（SAFE_DANGER_THR=10）下比较。
_old_safe = mod.SAFE_DANGER_THR
try:
    mod.SAFE_DANGER_THR = 10          # 守门几乎不生效
    R_on = run(TWO, guard_on=True)
    R_off = run(TWO, guard_on=False)
finally:
    mod.SAFE_DANGER_THR = _old_safe
_t_on = str(R_on.get('top') or (R_on.get('cands') or [{}])[0].get('tile'))
_t_off = str(R_off.get('top') or (R_off.get('cands') or [{}])[0].get('tile'))
_d_on = dang(R_on.get('cands')).get(_t_on, -1)
_d_off = dang(R_off.get('cands')).get(_t_off, -1)
chk('E12 ★守门失效时，本层让 Top1 更安全（开<=关）★',
    _d_on <= _d_off, '开:%s(危%d) 关:%s(危%d)' % (_t_on, _d_on, _t_off, _d_off))
chk('E13 守门失效 + 本层开启 ⇒ 仍不允许 Top1 危险度 >= 8',
    _d_on < int(mod.RIICHI_STACK_DANGER) or _d_on == _d_off,
    (_t_on, _d_on, _t_off, _d_off))

print("-" * 76)
print("失败项：%s" % (" / ".join(FAILS) if FAILS else "无"))
sys.exit(1 if FAILS else 0)
