# -*- coding: utf-8 -*-
"""黑盒驱动可行性探针：能否在不接雀魂的情况下，喂一个局面给算法、拿回推荐出牌。

如果这一步过不了，后面的模拟实战全都无从谈起，所以先单独钉死它。

用法：
  ZSMJ_NO_LOCK=1 <系统Python3.14> probe_bb_drive.py
"""
import importlib.util
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
os.environ['ZSMJ_NO_LOCK'] = '1'
sys.stdout.reconfigure(encoding='utf-8')

t0 = time.time()
spec = importlib.util.spec_from_file_location('bb_probe', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['bb_probe'] = MOD
spec.loader.exec_module(MOD)
print('[probe] 模块导入 %.2fs' % (time.time() - t0))

T = MOD.MahjongTile
GUI = MOD.CompleteMahjongRecordEnhancedGUI

app = GUI()
app.root.withdraw()                      # 不弹窗，纯后台
print('[probe] GUI 构造 OK')

# 关掉一切会往外发动作/刷 UI 的旁路
app._maybe_auto_play = lambda *a, **k: None
app._bump_rec_streak = lambda *a, **k: None
app._update_work_log = lambda *a, **k: None
app._stop_meld_flash = lambda *a, **k: None
app._stop_analysis_loading = lambda *a, **k: None

# ---- 造一个局面：我是东家，14 张（摸牌后），其余三家 13 张 ----
app.turn_manager.set_player_wind('东')
app.player_wind_var.set('东')
app.round_wind_var.set('东')
app.is_dealer_var.set(True)

mine = ([T('man', v) for v in (1, 2, 3, 4, 5, 6, 7)]
        + [T('pin', 1), T('pin', 2), T('pin', 3)]
        + [T('sou', 7), T('sou', 8), T('sou', 9)]
        + [T('honor', 5)])
print('[probe] 我的手牌 %d 张: %s' % (len(mine), ' '.join(str(t) for t in mine)))

app.player_hands['east'] = list(mine)
app.player_hands['south'] = [T('man', v) for v in (1, 1, 3, 5, 7, 9)] + [T('pin', v) for v in (2, 4, 6, 8)] + [T('sou', 2), T('sou', 4), T('sou', 6)]
app.player_hands['west'] = [T('man', v) for v in (2, 4, 6, 8)] + [T('pin', v) for v in (1, 1, 3, 5)] + [T('sou', 1), T('sou', 3), T('sou', 5), T('sou', 9), T('honor', 7)]
app.player_hands['north'] = [T('man', v) for v in (1, 3, 5, 7, 9)] + [T('pin', v) for v in (2, 2, 4)] + [T('sou', 2), T('sou', 4), T('sou', 6), T('honor', 1), T('honor', 1)]

for pos in ('east', 'south', 'west', 'north'):
    app.public_discards[pos] = []
    app.player_melds[pos] = []

app.current_dora_indicators = [T('man', 5)]
app.riichi_players = set()

# ---- 驱动一次决策 ----
t1 = time.time()
try:
    app._smart_discard_analysis_core()
    for _ in range(6):
        app.root.update()
    ok = True
    err = ''
except Exception as e:
    import traceback
    ok = False
    err = traceback.format_exc()
    print('[probe] 决策抛异常:\n%s' % err[-2500:])

dt = time.time() - t1
print('[probe] 决策耗时 %.2fs' % dt)

best = getattr(app, '_current_best_discard', None)
print('[probe] _current_best_discard = %r' % (best,))

# 把推荐面板文字也抓出来（这是黑盒输出的一部分）
try:
    txt = app.rec_text.get('1.0', 'end').strip()
    print('[probe] 推荐面板:')
    for line in txt.splitlines()[:8]:
        print('    ' + line)
except Exception as e:
    print('[probe] 读面板失败: %r' % (e,))

# 顺便验证核心纯函数也能直接调（后续模拟要用）
try:
    sh = app._calculate_precise_shanten(list(mine))
    print('[probe] 向听(%d张) = %s' % (len(mine), sh))
    uk = app._count_ukeire(list(mine))
    print('[probe] 进张 = %s' % (uk,))
except Exception as e:
    print('[probe] 纯函数调用失败: %r' % (e,))

app.root.destroy()
print('[probe] %s' % ('PASS' if (ok and best) else 'FAIL'))
sys.exit(0 if (ok and best) else 1)
