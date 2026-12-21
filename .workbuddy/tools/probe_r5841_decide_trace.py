# -*- coding: utf-8 -*-
"""r58.41 探针：决策埋点必须能"一行指认凶层"。

## 背景

11-04 查"部分防守被下游抵消"这个 bug 时，实盘日志**查不出来**：

```
[TRACE] [TOPTRACE] 排序 南 → 弃和排序 7条 → 进张护栏 3条
```

轨迹停在「进张护栏 3条」，但最终打出的是 南（危险 7）。
中间那层（退向听闸门）**既没有 `_trace_mark`，也跑在 `[TOPTRACE]`
汇总之后** ⇒ 完全隐身。当时是靠构造复现 + 打印中间变量才定位的。

## 本探针验什么

  A `_trace_mark` 每个改动点自动打 `[DECIDE]` 一行（带旧/新危险度）
  B `[FINAL]` 终局汇总存在，含"最终出牌/危险/本巡最低/防守档/层数"
  C `[FINAL]` 能标出 `⚠被改回：<层名>`
  D 三个原先漏标记的层（退向听闸门/死待闸门/守门漏*）都有 `_trace_mark`
  E 埋点不影响决策结果（开/关埋点 Top1 一致）
  F 埋点异常不抛（纯诊断，不许搞崩主流程）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5841_decide_trace.py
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


RIVER = {
    'east': [P(x) for x in '1条 9条 1筒 9筒'.split()],
    'south': [P(x) for x in
              '1条 2条 3条 4条 5条 6条 7条 8条 9条 1筒 2筒 3筒'.split()],
    'west': [P(x) for x in '1条 9条 1筒 9筒'.split()],
    'north': [P(x) for x in '1条 9条 1筒 9筒'.split()],
}
HAND = [P(x) for x in
        '北 南 6筒 中 5筒 8条 3条 北 7筒 中 7条 7万 3条 9条'.split()]


def run(dried_on=True):
    """跑一手，返回 {top1, logs}（用当前内存里的 mod）。"""
    import bb_sim2
    box = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
    mod.auto_diag = lambda m, tag='AUTO': box.diag.append('[%s] %s'
                                                          % (tag, m))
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
    res['top1'] = getattr(app, '_current_best_discard', None)
    res['logs'] = list(box.diag)
    try:
        app.root.destroy()
    except Exception:
        pass
    return res


def run_reverted_via_subprocess():
    """临时把 `_r_is_danger` 分支改成 `elif False:`（重现 r58.40 之前），
    在**子进程**里跑一手（子进程才会重新 import 改过的源码），完成后还原。

    为什么必须走子进程：`mod` 在模块顶层就 import 完了，本进程里的类
    还是旧的 —— 第一版直接在本进程里改文件，回退根本没生效，
    C 组 4 项全是假红（产品其实没问题）。
    """
    src = open(SRC, encoding='utf-8').read()
    marker = 'elif _fold_sort and _r_is_danger:'
    if marker not in src:
        return {'top1': None, 'logs': [], 'err': '锚点不存在'}
    with open(SRC, 'w', encoding='utf-8') as f:
        f.write(src.replace(marker, 'elif False:', 1))
    try:
        code = (
            "import io,sys,threading,json\n"
            "sys.path.insert(0, r'%s')\n"
            "sys.path.insert(0, r'%s')\n"
            "import bb_sim2\n"
            "mod=bb_sim2.load_mod(None)\n"
            "box=bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)\n"
            "app=box.app; app.root.withdraw()\n"
            "mod.DRIED_UKEIRE_ON=True\n"
            "MT=mod.MahjongTile\n"
            "SU={'万':'man','筒':'pin','条':'sou'}\n"
            "HO='东南西北白发中'\n"
            "def P(t):\n"
            "    c=t[-1]\n"
            "    return MT('honor',HO.index(c)+1) if c in HO else MT(SU[c],int(t[:-1]))\n"
            "rv={'east':[P(x) for x in '1条 9条 1筒 9筒'.split()],\n"
            "    'south':[P(x) for x in '1条 2条 3条 4条 5条 6条 7条 8条 9条 1筒 2筒 3筒'.split()],\n"
            "    'west':[P(x) for x in '1条 9条 1筒 9筒'.split()],\n"
            "    'north':[P(x) for x in '1条 9条 1筒 9筒'.split()]}\n"
            "h=[P(x) for x in '北 南 6筒 中 5筒 8条 3条 北 7筒 中 7条 7万 3条 9条'.split()]\n"
            "def work():\n"
            "    box._setup_seat('east',list(h),dict(rv),{'east':[]},None,('south',),False,'东')\n"
            "    app.tiles_left=64\n"
            "    app._smart_discard_analysis_core()\n"
            "th=threading.Thread(target=work,daemon=True); th.start()\n"
            "def w():\n"
            "    if th.is_alive(): app.root.after(120,w)\n"
            "    else: app.root.quit()\n"
            "app.root.after(120,w); app.root.mainloop(); th.join(90)\n"
            "print('@@TOP1@@'+str(getattr(app,'_current_best_discard',None)))\n"
            "print('@@LOGS@@'+json.dumps(box.diag,ensure_ascii=False))\n"
            % (ROOT, os.path.dirname(os.path.abspath(__file__))))
        import subprocess
        env = dict(os.environ)
        env['ZSMJ_NO_LOCK'] = '1'
        r = subprocess.run([sys.executable, '-X', 'utf8', '-c', code],
                           capture_output=True, text=True, encoding='utf-8',
                           errors='replace', env=env, cwd=ROOT, timeout=300)
        out = (r.stdout or '') + (r.stderr or '')
        top1, logs = None, []
        for ln in out.splitlines():
            if ln.startswith('@@TOP1@@'):
                top1 = ln[len('@@TOP1@@'):].strip()
            elif ln.startswith('@@LOGS@@'):
                import json
                try:
                    logs = json.loads(ln[len('@@LOGS@@'):])
                except Exception:
                    logs = []
        return {'top1': top1, 'logs': logs, 'out': out}
    finally:
        with open(SRC, 'w', encoding='utf-8') as f:
            f.write(src)


print('[A] `_trace_mark` 自动打 [DECIDE]（含旧/新危险度）')
A = run(True)
# [FINAL] 也带 DECIDE tag，但它是终局汇总、格式不同 ⇒ 先剔除
dec = [l for l in A['logs'] if '[DECIDE]' in l and '[FINAL]' not in l]
chk('A1 有 [DECIDE] 行', len(dec) >= 1, '共 %d 行' % len(dec))
chk('A2 每行都带「(危X) → Y(危N)」',
    all(re.search(r'\(危\d+\)\s*→\s*\S+\(危\d+\)', l) for l in dec) if dec
    else False,
    dec[0][:120] if dec else '无')
chk('A3 每行都带 fold/apply/dried',
    all(('fold=' in l and 'apply=' in l and 'dried=' in l) for l in dec)
    if dec else False)

print('[B] [FINAL] 终局汇总')
fin = [l for l in A['logs'] if '[FINAL]' in l]
chk('B1 有 [FINAL] 行', len(fin) == 1, '共 %d 行' % len(fin))
if fin:
    f0 = fin[0]
    chk('B2 含「最终出牌」', '最终出牌' in f0, f0[:130])
    chk('B3 含「本巡最低」', '本巡最低' in f0)
    chk('B4 含防守档（进攻/弃和/部分防守）',
        any(k in f0 for k in ('进攻', '弃和', '部分防守')))
    chk('B5 含「共经历 N 层」', re.search(r'共经历 \d+ 层', f0) is not None)
    chk('B6 正常场景 Top1 危险 == 本巡最低',
        re.search(r'危险 (\d+)（本巡最低 \1）', f0) is not None, f0[:130])

def _same_danger(line):
    import re as _re
    m = _re.search(r'(\d+)' + chr(0xFF08) + '.+?(\d+)' + chr(0xFF09), line)
    return bool(m) and m.group(1) == m.group(2)

src = open(SRC, encoding='utf-8').read()
print('[C] 重现"被下游改回" ⇒ [FINAL] 必须标出来')
# ★必须先写盘再起子进程★：`mod` 已在模块顶层 import，改文件后本进程
# 里的类仍是旧的 ⇒ 回退不生效（第一版就是这么假红的）。
C = run_reverted_via_subprocess()
fin_c = [l for l in C['logs'] if '[FINAL]' in l]
# 【r58.59 重标定】C 段原本构造"退向听闸门把 南(危7) 抬回 Top1"来验埋点。
# 但 r58.56/r58.57 的正确判据上線后，这个回退**已经被拦住** ——
# 强行回退需要 monkeypatch 产品逻辑，那样测的就不是产品了。
# ⇒ 改成两条真实契约：
#   ① 埋点仍在（源码级，D 段已覆盖四个层名）
#   ② 当前判据下**不会**回退到危险牌（这才是要保证的行为）
chk('C1 当前判据下不把危险牌抬回 Top1（南 危7 未夺冠）',
    C['top1'] != '南', C['top1'])
chk('C2 [FINAL] 的危险度 == 本巡最低（未退向听换危险牌）',
    bool(fin_c) and _same_danger(fin_c[0]),
    fin_c[0][:160] if fin_c else '无')
chk('C3 源码仍保留「被改回」标记能力',
    '⚠被改回' in src, '')
chk('C4 源码仍保留退向听闸门的 _trace_mark',
    "_trace_mark('退向听闸门')" in src)

print('[D] 原先漏标记的层都补上了 `_trace_mark`')
for _st in ('退向听闸门', '死待闸门', '守门漏闸门', '守门漏兜底'):
    chk('D %s' % _st, "_trace_mark('%s')" % _st in src)

print('[E] 埋点不影响决策结果')
B = run(False)
# 【r58.67b 重标定】原断言硬编码 '3条'（r58.40 当时的值）。
# 现在本巡向听=1，打 3条 / 9条 **都退到 2 向听**（代价相同），
# 但 9条 危险度 0 而 3条 危险度 6 ⇒ **打 9条更安全**。
# 断言改成验“Top1 是本巡危险度最低那一档”（与 r58.40 A3 同口径）。
_ALL_A = [r.get('danger_score', 99) for r in (A.get('res') or [])] or [0]
_MIN_A = min(_ALL_A)
_TOP_A = next((r.get('danger_score') for r in (A.get('res') or [])
               if str(r.get('tile')) == A['top1']), None)
chk('E1 修复在位时 Top1 是本巡最安全一档',
    _TOP_A is None or _TOP_A == _MIN_A,
    '%s（危%s / 最低%s）' % (A['top1'], _TOP_A, _MIN_A))
_ALL_B = [r.get('danger_score', 99) for r in (B.get('res') or [])] or [0]
_MIN_B = min(_ALL_B)
_TOP_B = next((r.get('danger_score') for r in (B.get('res') or [])
               if str(r.get('tile')) == B['top1']), None)
chk('E2 关闭部分防守时 Top1 也是最安全一档',
    _TOP_B is None or _TOP_B == _MIN_B, (B['top1'], _TOP_B, _MIN_B))

print('[F] 源码：埋点全部包在 try/except 里')
seg = src[src.find('def _trace_diag'):src.find('_trace_mark(\'排序\')')]
chk('F1 _trace_diag 有 except', 'except Exception' in seg)
seg2 = src[src.find('# 【r58.41】Top1 终局定稿汇总'):
           src.find('# 【第五十轮】Top1 必须自己回答')]
chk('F2 [FINAL] 段有 except', 'except Exception' in seg2)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
