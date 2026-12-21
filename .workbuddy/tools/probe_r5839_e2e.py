# -*- coding: utf-8 -*-
"""r58.39 端到端：第 9 局真牌，进张枯竭时排序真的转向安全了吗

## 现场（11:34:19，第 9 局）
    手牌 11 张：`6条 4条 1万 4筒 白 9筒 东 2万 8万 白 白` + 碰白
    精确向听 2、`_count_ukeire` = **0**
    程序仍选"保向听"（打 9筒），随后一路推到死，被 2筒 荣和。

## 断言
  E1 开/关都能跑出推荐（不崩）
  E2 开启时日志出现「进张枯竭」并带三个数
  E3 开启时 `_fold_sort` 被打开（= 部分防守生效）
  E4 ★开启时 Top1 的危险度 <= 关闭时（更安全或持平）★
  E5 开启时 Top1 与关闭时**不同**（真的改了排序）
  E6 关闭时日志里没有「进张枯竭」
  E7 进张充盈（不枯）时**不触发**（防误伤）

用法：python -X utf8 .workbuddy/tools/probe_r5839_e2e.py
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


def _hook(msg, tag='AUTO'):
    try:
        _box.diag.append('[%s] %s' % (tag, msg))
    except Exception:
        pass


mod.auto_diag = _hook

# ★必须用**真的会触发**的手★
# 第 9 局 11:34:19 那手（进张 17 > 2 向听门槛 15）**不触发** —— 它是
# "看错方向"的例子，不是"枯竭"的例子。真正枯竭的是下面这几手，
# 全部来自 11:08–11:52 那盘的真实 SNAP（用 `calib_dried_ukeire.py`
# 扫出来的 20 个命中里取的）：
#   11:20:55 向听1 进张 6（门槛 6）  ← 最典型，连卡 5 巡
#   11:17:31 向听4 进张34（门槛34）
HAND = tiles('北 南 6筒 中 5筒 8条 3条 北 7筒 中 7条 7万 3条 9条')
MELDS = []
DRIED_HANDS = [
    ('11:20:55 向听1 进张6',
     tiles('北 南 6筒 中 5筒 8条 3条 北 7筒 中 7条 7万 3条 9条')),
    ('11:17:31 向听4 进张34',
     tiles('6万 4条 3万 7筒 3筒 1条 发 5万 9万 2条 中 9筒 5万 9条')),
]
# 饱满的手牌（进张应该远超 12）—— 用来验"不误伤"
FAT = tiles('1万 2万 3万 4万 5万 6万 2筒 3筒 4筒 6条 7条 8条 9条 9条')


def run(hand, melds, on=True, tleft=64):
    _old = mod.DRIED_UKEIRE_ON
    mod.DRIED_UKEIRE_ON = on
    got = {}
    try:
        del _box.diag[:]

        def work():
            box = _box
            a = box.app
            # `_setup_seat` 的 melds 参数按方位传
            box._setup_seat('east', list(hand),
                            {s: [] for s in bb_sim2.SEATS},
                            {'east': list(melds)}, None, (), False, '东')
            a.tiles_left = tleft
            a._smart_discard_analysis_core()
            got['cands'] = list(getattr(a, '_last_candidates', None) or [])
            got['top'] = getattr(a, '_current_best_discard', None)
            got['dried'] = bool(getattr(a, '_dried_ukeire_now', False))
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
        mod.DRIED_UKEIRE_ON = _old
    got['diag'] = list(_box.diag)
    return got


def dang(cands):
    return {str(c.get('tile')): int(c.get('danger_score') or 0)
            for c in (cands or ())}


print('=' * 76)
print('r58.39 端到端（第 9 局 11:34:19 真牌）')
print('=' * 76)

ON = run(HAND, MELDS, on=True)
OFF = run(HAND, MELDS, on=False)
chk('E1a 开启能跑出推荐', bool(ON.get('cands')), len(ON.get('cands') or ()))
chk('E1b 关闭能跑出推荐', bool(OFF.get('cands')), len(OFF.get('cands') or ()))

_on_line = [l for l in ON.get('diag', []) if '进张枯竭' in l]
chk('E2 开启时日志出现「进张枯竭」', bool(_on_line),
    _on_line[0][:90] if _on_line else '')
chk('E3 开启时 `_dried_ukeire_now` = True', ON.get('dried') is True,
    ON.get('dried'))
_off_line = [l for l in OFF.get('diag', []) if '进张枯竭' in l]
chk('E6 关闭时日志无「进张枯竭」', not _off_line, len(_off_line))

d_on, d_off = dang(ON.get('cands')), dang(OFF.get('cands'))
_t_on = str(ON.get('top') or (ON.get('cands') or [{}])[0].get('tile'))
_t_off = str(OFF.get('top') or (OFF.get('cands') or [{}])[0].get('tile'))
print('  Top1：开=%s（危%d）｜关=%s（危%d）'
      % (_t_on, d_on.get(_t_on, -1), _t_off, d_off.get(_t_off, -1)))
chk('E4 开启时 Top1 危险度 <= 关闭时',
    d_on.get(_t_on, 99) <= d_off.get(_t_off, -1),
    (d_on.get(_t_on), d_off.get(_t_off)))
chk('E5 ★开启时 Top1 与关闭时不同（排序真的变了）★',
    _t_on != _t_off, (_t_on, _t_off))

FAT_ON = run(FAT, [], on=True)
_fat_line = [l for l in FAT_ON.get('diag', []) if '进张枯竭' in l]
chk('E7 进张充盈的手不触发（防误伤）',
    not _fat_line and FAT_ON.get('dried') is False,
    (len(_fat_line), FAT_ON.get('dried')))

print('-' * 76)
print('失败项：%s' % (' / '.join(FAILS) if FAILS else '无'))
sys.exit(1 if FAILS else 0)
