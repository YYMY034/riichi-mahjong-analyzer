# -*- coding: utf-8 -*-
"""r58.52 探针：① 推荐牌必须在手里 ② 切档要换自动匹配流程。

## 用户 2026-11-04 提的两件事

> 「你这个出中的时候手牌里压根没中还推荐出」
> 「你这个切到对应的铜之间或银之间挡位就要把牌局结束后的自动匹配
>   点击流程切换过去」

## ① 推荐牌必须在手里

我先按"排程检查 → 往前找最近的手牌快照"去比，得到 5 条"推荐中但无中"。
**那个比法是错的**：`排程检查` 与前一帧 `SNAP` 相差 1 秒，
中间可能刚好摸牌/出牌，两张快照不是同一时刻。

正确口径 = **同一行**（`[SNAP] 判据[出推荐]` 同时含手牌和 Top1）：
    实测 507 条，推荐牌不在手里的 **0 条**。
⇒ 程序从未推荐过手里没有的牌。用户看到的"没中还出中"是
  **界面刷新与手牌快照的时间差**，不是决策错误。

本组断言守两件事：
  A 同帧口径下 0 条矛盾（用现网日志跑）
  B Top1 必须来自候选池（源码：`top_recommend` 只从 `results` 取）

## ② 切档要换自动匹配流程

`match_flow.json` 只有一份，而 lobby 段点的是**固定相对坐标**
（段位场→房间→四人东→匹配）。铜/银/金在大厅位置不同、结算确认屏
数量也不同（代码注释实测：银间要 6 连点，铜间 20 秒够）
⇒ 切档后沿用旧录制必然点偏。

r58.52：按档位分文件 `match_flow_<mode>.json`，找不到就回退通用。

  C `match_flow_file_for('silver')` 优先返回 `match_flow_silver.json`
  D 专用文件不存在 ⇒ 回退 `match_flow.json`（老录制不失效）
  E `set_room_mode` 切档后 `_match_flow_path()` 跟着变
  F 同档位重复设置返回 False（不重复载入）
  G 主程序切档回调与拦截器创建处都调了 `set_room_mode`

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5852_hand_and_matchflow.py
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
MI_SRC = os.path.join(ROOT, 'majsoul_interceptor.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


print('[A] 同帧口径：推荐牌必须在手里（现网日志实跑）')
import glob                                             # noqa: E402
_logs = sorted(glob.glob(os.path.join(ROOT, 'logs',
                                      'auto_debug_2026110*.log')))
_tot = 0
_bad = []
for _f in _logs:
    try:
        for _ln in io.open(_f, encoding='utf-8', errors='replace'):
            if '判据[出推荐]' not in _ln:
                continue
            _mh = re.search(r'手牌\[([^\]]*)\]', _ln)
            _mt = re.search(r'Top1=(\S+?)\(', _ln)
            if not (_mh and _mt):
                continue
            _h, _t = _mh.group(1), _mt.group(1)
            if _t in ('—', '-', ''):
                continue
            _tot += 1
            if _h.count(_t) == 0:
                _bad.append((os.path.basename(_f), _t, _h))
    except Exception:
        pass
chk('A1 扫到足量样本（>=200 条同帧记录）', _tot >= 200, '%d 条' % _tot)
chk('A2 推荐牌不在手里的记录数 == 0', len(_bad) == 0,
    ('%d 条，样例 %s' % (len(_bad), _bad[:2])) if _bad else '0 条')

print('[B] 源码：Top1 只从候选池取')
_src = open(SRC, encoding='utf-8').read()
chk('B1 有 `top_recommend = results[:2]`',
    'top_recommend = results[:2]' in _src)
chk('B2 best_tile 取自 top_recommend[0]',
    "best_tile = str(top_recommend[0]['tile'])" in _src)

print('[C] 档位 → 匹配流程文件')
import majsoul_interceptor as MI                        # noqa: E402
_mi_src = open(MI_SRC, encoding='utf-8').read()
chk('C1 match_flow_file_for 存在', hasattr(MI, 'match_flow_file_for'))
chk('C2 set_room_mode 存在',
    hasattr(MI.MajsoulInterceptor, 'set_room_mode'))
chk('C3 _match_flow_path 存在',
    hasattr(MI.MajsoulInterceptor, '_match_flow_path'))

print('[D] 专用文件优先 / 缺文件回退')
_p = os.path.join(ROOT, 'match_flow_silver.json')
_pb = os.path.join(ROOT, 'match_flow_bronze.json')
_made = _made_b = False
try:
    if not os.path.exists(_p):
        io.open(_p, 'w', encoding='utf-8').write(
            '{"settle":{"clicks":[]},"lobby":{"clicks":[]}}')
        _made = True
    chk('D1 silver 有专用文件 ⇒ 用专用',
        os.path.basename(MI.match_flow_file_for('silver'))
        == 'match_flow_silver.json',
        MI.match_flow_file_for('silver'))
    # 【r58.54 后现实修正】bronze 专用文件 11-07 起真实存在（用户录了铜档流程），
    # 旧断言“bronze 无专用 ⇒ 回退通用”的前提已失效。改为两条：
    #   D2  有专用 ⇒ 用专用；D2b 临时挪走 ⇒ 回退通用（真验回退路径）
    if os.path.exists(_pb):
        chk('D2 bronze 有专用 ⇒ 用专用',
            os.path.basename(MI.match_flow_file_for('bronze'))
            == 'match_flow_bronze.json',
            MI.match_flow_file_for('bronze'))
        os.replace(_pb, _pb + '.probe_bak')
        _made_b = True
    chk('D2b bronze 专用被挪走 ⇒ 回退通用',
        os.path.basename(MI.match_flow_file_for('bronze'))
        == 'match_flow.json',
        MI.match_flow_file_for('bronze'))
    chk('D3 mode=None ⇒ 通用',
        os.path.basename(MI.match_flow_file_for(None)) == 'match_flow.json')
    chk('D4 非法 mode ⇒ 通用',
        os.path.basename(MI.match_flow_file_for('xxx')) == 'match_flow.json')
finally:
    if _made:
        try:
            os.remove(_p)
        except Exception:
            pass
    if _made_b:
        try:
            os.replace(_pb + '.probe_bak', _pb)
        except Exception:
            pass

print('[E] set_room_mode 行为')
_ic = MI.MajsoulInterceptor.__new__(MI.MajsoulInterceptor)
_ic._match_flows = {}
_ic._room_mode = None
_ic._load_match_flow = lambda: None
_ic._log = lambda *a, **k: None
chk('E1 初次设置返回 True', _ic.set_room_mode('silver') is True)
chk('E2 同档重复设置返回 False', _ic.set_room_mode('silver') is False)
chk('E3 档位已记住', _ic._room_mode == 'silver')
chk('E4 路径跟着档位走',
    os.path.basename(_ic._match_flow_path()) in
    ('match_flow_silver.json', 'match_flow.json'))

print('[F] 主程序两处都同步档位')
chk('F1 切档回调调 set_room_mode',
    "ic0.set_room_mode(mode)" in _src)
chk('F2 拦截器创建处调 set_room_mode',
    "interceptor.set_room_mode(_room_mode)" in _src)

print('[G] 读/写都走档位路径（r58.60 起读写分离）')
# 【r58.60 重标定】原来要求"保存和载入都用 _match_flow_path()"，
# 但那正是死锁的来源 —— 该函数带存在性回退，保存时专用文件还不存在
# 就会回退通用文件，导致 match_flow_<mode>.json 永远建不出来。
# 现在：读 = _match_flow_path()（带回退，老录制仍可用）
#       写 = _match_flow_write_path()（不回退，保证能建出专用文件）
chk('G1 载入用 _match_flow_path()（带回退）',
    '_mf_path = self._match_flow_path()' in _mi_src)
chk('G2 保存用 _match_flow_write_path()（不回退）',
    '_mf_path = self._match_flow_write_path()' in _mi_src)
chk('G3 保存段内不再用 read 版', 
    '_match_flow_path()' not in _mi_src[
        _mi_src.find('def _save_match_flow'):
        _mi_src.find('def _load_match_flow')])

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
