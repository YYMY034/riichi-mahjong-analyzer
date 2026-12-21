# -*- coding: utf-8 -*-
"""r58.83 探针：黑盒点火验证 —— REGRESS_KEEP_MAX=6（无人立直）时"安静桌保持带"必须触发。

黑盒跑 2 个半庄（band 开 vs band 关对照），数 diag 里的「安静桌保持带」行。
关臂必须 0 触发（证明默认关=行为不变）；开臂必须 >0（证明杠杆活着，黑盒回退墙估计生效）。

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5883_fire.py
"""
import io
import os
import sys
import threading
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ.pop('ZSMJ_NN_POLICY', None)
sys.path.insert(0, HERE)

import bb_sim2 as S       # noqa: E402
import bb_selfplay as SP  # noqa: E402

mod = S.load_mod()
SP.set_mod(mod)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → %s' % str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


def run_max(mx, seeds):
    """黑盒跑 seeds 各 1 局，返回 (保持带触发数, 局数)。"""
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
    cnt = {'fire': 0, 'games': 0}
    model = {'REGRESS_KEEP_MAX': mx} if mx else None
    rows = []

    def work():
        brains = {s: SP.AlgoBrain(bb, 'P%d' % (SP.SEATS.index(s) + 1),
                                  model=model, melds=True)
                  for s in SP.SEATS}
        orig = bb.decide

        def decide2(*a, **k):
            best, verdict, diag = orig(*a, **k)
            cnt['fire'] += sum(1 for d in (diag or [])
                               if '安静桌保持带' in str(d))
            return best, verdict, diag
        bb.decide = decide2
        for sd in seeds:
            try:
                SP.simulate_game(sd, dict(brains))
                cnt['games'] += 1
            except Exception as e:
                print('  局 %d 异常: %r' % (sd, e))

    th = threading.Thread(target=work, daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    try:
        th.join(timeout=60)
        bb.close()
    except Exception:
        pass
    return cnt


t0 = time.time()
print('[A] 对照：MAX=0（默认关）⇒ 0 触发')
a = run_max(0, [990001, 990002])
chk('A1 局跑完', a['games'] >= 2, a)
chk('A2 保持带 0 触发', a['fire'] == 0, a)

print('[B] 开臂：MAX=9（无人立直）⇒ 必须触发（黑盒 gap 实测保向听候选危 7-10）')
b = run_max(9, [990001, 990002])
chk('B1 局跑完', b['games'] >= 2, b)
chk('B2 保持带触发 > 0', b['fire'] > 0, b)

print('[C] 源码：常量/位置/回滚')
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
chk('C1 REGRESS_KEEP_MAX 默认 0（关）',
    "ZSMJ_REGRESS_KEEP_MAX', '0'" in src)
_k83 = src.find('【r58.83】安静桌向听保持 —— 最后一层')
_kfin = src.find('【r58.41】Top1 终局定稿汇总')
_kdup = src.find('【r58.83】安静桌向听保持 —— 无人立直时')
chk('C2 闸门块在 FINAL 汇总之前',
    0 < _kdup < _k83 < _kfin, (_kdup, _k83, _kfin))
for phrase in ('craft_promote', 'dead_swap', '_fold_sort',
               'yaku_reach_after', 'total_score', 'not riichi_now',
               'REGRESS_KEEP_WALL', 'public_discards'):
    seg = src[_k83:_kfin]
    chk('C3 闸门含「%s」豁免/判据' % phrase, phrase in seg)
chk('C4 只出现一次闸门块（不重复插入）',
    src.count('安静桌保持带：Top1') == 1)

print('耗时 %.0fs' % (time.time() - t0))
print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
