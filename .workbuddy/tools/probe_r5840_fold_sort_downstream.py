# -*- coding: utf-8 -*-
"""r58.40 探针：部分防守排序不许被下游层整个抵消。

## 发现过程（11-04）

r58.39 加了「进张枯竭 ⇒ 部分防守」：`_fold_sort=True`，`弃和排序` 按危险度
升序重排。构造复现（向听1 进张5、牌山64、南家立直）时看到：

```
[DEFENSE] 弃和排序：Top3 7条/8条/9条,危险 0/0/0     ← 生效了
[TRACE]   排序 南 → 弃和排序 7条 → 进张护栏 3条
[GUARD]   Top1 退向听后置闸门：3条（向听2）→ 南（向听1）  ← 又抬回来
最终 Top1 = 南（危险 7）
```

**整条防守链只有最后一步算数。**

### 根因（两处，同一个病）

`_apply_danger_guard` 第一行就是：

```python
if fold_sort:
    return 0
```

⇒ 部分防守这一巡 `_apply == 0`。而下游两层都用 `_apply` 当"有没有设线"的开关：

| 层 | 旧代码 | 后果 |
|---|---|---|
| `进张护栏` | `if _apply:` 才查跨线 | `_apply=0` ⇒ 整段跳过 ⇒ 可把危险 7 的 南 `insert(0)` |
| `退向听后置闸门` | `if _apply:` 才查危险度 | `_apply=0` ⇒ 整段跳过 ⇒ 可为"向听好一档"换掉安全牌 |

两处都是"守门没设线 ⇒ 当没有防守"，但 `_fold_sort` 本身就是"本巡安全优先"
的声明 —— 守门不设线不等于不防守。

### 修法

`_apply == 0` 且 `_fold_sort` 为真时，改用**相对判据**：
**不许把比当前 Top1 更危险的牌搬到第一**。
不做绝对阈值（试过 `SAFE_DANGER_THR=8`：南=7 < 8 判成"没跨线"，照样拦不住）。
同危险度不拦 ⇒ 同安全区内按进张/向听正常取舍，不影响牌效。

## 本探针验什么

  A 部分防守触发 ⇒ 最终 Top1 危险度 == 本巡最低（不许被抬回危险牌）
  B DRIED 关闭 ⇒ 结果与"只走守门"一致（证明修复只补漏、不改正常行为）
  C 源码：进张护栏的跨线检查不再以 `if _apply:` 为唯一入口
  D 源码：退向听闸门有 `_fold_sort` 分支
  E 同危险度换牌仍放行（护栏不该被一刀切关死）
  F `_apply_danger_guard` 在 fold_sort 下仍 return 0（契约未变）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5840_fold_sort_downstream.py
"""
import io
import os
import re
import sys
import threading

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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
MT = mod.MahjongTile

SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}
HON = '东南西北白发中'


def P(tok):
    ch = tok[-1]
    if ch in HON:
        return MT('honor', HON.index(ch) + 1)
    return MT(SUIT[ch], int(tok[:-1]))


# ── 现场那一手（11-04 构造，向听1 进张5、南家立直）────────────────────
# 关键：南 危险 7，是本巡最危险的牌；弃和排序后它排到队尾。
RIVER = {
    'east': [P(x) for x in '1条 9条 1筒 9筒'.split()],
    'south': [P(x) for x in
              '1条 2条 3条 4条 5条 6条 7条 8条 9条 1筒 2筒 3筒'.split()],
    'west': [P(x) for x in '1条 9条 1筒 9筒'.split()],
    'north': [P(x) for x in '1条 9条 1筒 9筒'.split()],
}
HAND = [P(x) for x in
        '北 南 6筒 中 5筒 8条 3条 北 7筒 中 7条 7万 3条 9条'.split()]


def run(dried_on):
    """跑一手，返回 (top1, 最低危险, 候选危险表)。"""
    import bb_sim2
    box = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
    mod.auto_diag = lambda m, tag='AUTO': box.diag.append(m)
    app = box.app
    app.root.withdraw()
    for fn in ('_maybe_auto_play', '_bump_rec_streak', '_update_work_log',
               '_stop_meld_flash', '_stop_analysis_loading',
               '_stop_mini_meld_flash', '_render_meld_alert'):
        if hasattr(app, fn):
            setattr(app, fn, lambda *a, **k: None)
    mod.DRIED_UKEIRE_ON = bool(dried_on)
    res = {}

    def work():
        box._setup_seat('east', list(HAND), dict(RIVER), {'east': []},
                        None, ('south',), False, '东')
        app.tiles_left = 64
        # 【r58.59】把巡目推到起手豁免之外（DRIED_OPEN_TURNS 默认 6）。
        # 本探针验的是"部分防守生效后下游层不许把危险牌抬回 Top1"，
        # 与"起手该不该交枪"是两件事 —— 后者由 r58.59 单独管
        # （起手 6 巡内不判枯竭，probe_r5859 A6~A8 覆盖）。
        app._round_my_discards = 8
        app._round_start_shanten = 2
        app._smart_discard_analysis_core()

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
    th.join(90)

    cs = getattr(app, '_last_candidates', None) or []
    dmap = {}
    for c in cs:
        try:
            dmap[str(c.get('tile'))] = int(
                app._danger_of_result(c, ('south',)))
        except Exception:
            pass
    res['top1'] = getattr(app, '_current_best_discard', None)
    res['dmap'] = dmap
    res['logs'] = list(box.diag)
    try:
        app.root.destroy()
    except Exception:
        pass
    return res


print('[A] 部分防守触发 ⇒ 最终 Top1 必须是本巡最安全的牌')
A = run(True)
dmin = min(A['dmap'].values()) if A['dmap'] else None
dtop = A['dmap'].get(A['top1'])
chk('A1 部分防守已触发（日志有「进张枯竭」）',
    any('进张枯竭' in l for l in A['logs']))
chk('A2 弃和排序真的生效（日志有「弃和排序」）',
    any('弃和排序' in l for l in A['logs']))
chk('A3 Top1 危险度 == 本巡最低（不再被下游抬回危险牌）',
    dtop is not None and dmin is not None and dtop == dmin,
    'Top1=%s 危%s / 最低危%s 全表%s' % (A['top1'], dtop, dmin, A['dmap']))

print('[B] DRIED 关闭 ⇒ 退回「只走守门」的旧行为')
B = run(False)
chk('B1 关闭时不触发部分防守',
    not any('进张枯竭' in l for l in B['logs']))
chk('B2 关闭时 Top1 也是安全牌（守门独力可挡）',
    B['dmap'].get(B['top1']) == min(B['dmap'].values()) if B['dmap'] else False,
    'Top1=%s 危%s' % (B['top1'], B['dmap'].get(B['top1'])))

print('[C] 源码：进张护栏的跨线检查有 `_fold_sort` 兜底')
src = open(SRC, encoding='utf-8').read()
seg = src[src.find('# === 【2026-10-27】进张预算护栏'):
          src.find('top_recommend = results[:2]')]
chk('C1 存在 _g_line 变量', '_g_line' in seg)
chk('C2 存在 _fold_sort 相对判据分支',
    bool(re.search(r'elif\s+_fold_sort\s+and\s+_d_new\s*>\s*_d_old', seg)),
    '源码里应有 `elif _fold_sort and _d_new > _d_old`')
chk('C3 跨线检查不再只在 `if _apply:` 内',
    '_g_line = int(_apply) if _apply else 0' in seg)

print('[D] 源码：退向听闸门有 _fold_sort 分支')
# [r58.68] 结束锚点改用**退向听闸门专属**的日志文案 ——
# 旧锚点 `tag='GUARD'` 在 r58.68 新增的「末道硬闸」里也会出现，
# 导致切片被提前截断（实测 D1/D2/D3 全红）。用更唯一的串定位。
seg2 = src[src.find('# 【r57.87】Top1 退向听后置闸门'):
           src.find('Top1 退向听后置闸门：%s（向听%s）→ %s（向听%s）')]
chk('D1 存在 `elif _fold_sort and _r_is_danger`',
    'elif _fold_sort and _r_is_danger' in seg2)
chk('D2 _r_is_danger 按「比 Top1 更危险」定义',
    '_r_is_danger = (' in seg2)
chk('D3 命中时计入 _blocked_by_danger（文案能解释"为什么没换"）',
    seg2.count('_blocked_by_danger += 1') >= 2,
    '出现 %d 次' % seg2.count('_blocked_by_danger += 1'))

print('[E] 同危险度换牌仍放行（护栏没被一刀切关死）')
# 两项同危 0，护栏应当仍可按进张换 —— 用源码保证判据是严格大于
chk('E1 相对判据用严格 >（不是 >=）',
    bool(re.search(r'_d_new\s*>\s*_d_old', seg))
    and not re.search(r'_d_new\s*>=\s*_d_old', seg))

print('[F] `_apply_danger_guard` 契约未变：fold_sort 下仍 return 0')
seg3 = src[src.find('def _apply_danger_guard'):
           src.find('def _apply_danger_guard') + 4000]
chk('F1 `if fold_sort: return 0` 保留',
    bool(re.search(r'if\s+fold_sort:\s*\n\s*return\s+0', seg3)))

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
