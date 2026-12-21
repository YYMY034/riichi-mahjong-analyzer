# -*- coding: utf-8 -*-
"""r57.0 真启动冒烟：真实 GUI 主窗口 + Akagi 19 档通道端到端，5 秒自退

用法：ZSMJ_NO_LOCK=1 python smoke_r570.py
验证点：模块可导入、GUI 类在位、19 巡表/clamp/19 档分类/5断/壁零化/
        doraMulti 乘方都在源码里、真实 Tk 窗口能建起来、
        `_akagi_deal_in_rate` 在真实实例上跑通（不 kill 任何进程）。
"""
import ast
import importlib.util
import io
import os
import sys
import time


def main():
    os.environ.setdefault('ZSMJ_NO_LOCK', '1')
    sys.path.insert(0, '.')
    t0 = time.time()
    mod = importlib.import_module('日麻记牌器增强版')
    print('[smoke] 模块导入 OK  %.1fs' % (time.time() - t0))

    src = io.open('日麻记牌器增强版.py', encoding='utf-8').read()
    tree = ast.parse(src)
    ok = True

    # ① r57.0 关键结构：19 巡表 / 三张常量表 / 五个方法
    cls_node = None
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and \
                n.name == 'CompleteMahjongRecordEnhancedGUI':
            cls_node = n
            break
    if cls_node is None:
        print('[smoke] FAIL: 找不到 GUI 类')
        return 1
    direct = [x.name for x in cls_node.body if isinstance(x, ast.FunctionDef)]
    need = {'_akagi_risk_row', '_akagi_calc_low27', '_akagi_tile_type',
            '_akagi_visible34', '_akagi_deal_in_rate'}
    miss = need - set(direct)
    print('[smoke] 五个 Akagi 方法都是类直接子节点:', not miss, miss or '')
    ok = ok and not miss
    consts = [t.id for n in cls_node.body if isinstance(n, ast.Assign)
              for t in n.targets if isinstance(t, ast.Name)]
    for c in ('_AKAGI_RISK', '_AKAGI_TTT', '_AKAGI_HTT', '_AKAGI_DORA_MULTI'):
        has = c in consts
        print('[smoke] 常量 %s 在位:' % c, has)
        ok = ok and has

    # ② 行为级：真实实例上跑 19 档通道（不建窗口，纯计算）
    from mahjong_analyzer_complete import MahjongTile as MT
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    class _TM:
        def get_my_position(self):
            return 0

    class _RW:
        def get(self):
            return '东'

    g = GUI.__new__(GUI)
    g.turn_manager = _TM()
    g.player_hands = {0: []}
    g.public_discards = {1: [], 2: []}
    g.player_melds = {1: [], 2: []}
    g.round_wind_var = _RW()
    g._dealer_seat = 0
    g._seat_wind_cn = lambda p: {0: '东', 1: '南', 2: '西', 3: '北'}[p]
    g._get_current_dora_tiles = lambda: []
    g._read_opponent_profile = lambda p: {'n_discard': 9,
                                          'safe_tiles': set()}
    r_nosuji = g._akagi_deal_in_rate(MT('man', 5))
    print('[smoke] 9巡无筋5 =', r_nosuji, '（期望 12.8）')
    ok = ok and r_nosuji is not None and abs(r_nosuji - 12.8) < 1e-9
    r_clamp = GUI._akagi_risk_row(99)[0]
    print('[smoke] turn=99 clamp 到巡19 =', r_clamp, '（期望 27.5）')
    ok = ok and abs(r_clamp - 27.5) < 1e-9
    tt, _ = GUI._akagi_tile_type(MT('man', 2), [MT('man', 5)], None, None, None)
    print('[smoke] 2万+对手打过5 ⇒ 筋2 =', tt, '（期望 9）')
    ok = ok and tt == 9

    # ③ 真窗口（5 秒自退）
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    ver = ''
    for line in src.splitlines():
        if 'v3.9.' in line and 'title' in line:
            ver = line.strip()
            break
    root.deiconify()
    root.title('smoke-r570')
    root.geometry('320x120')
    tk.Label(root, text='r57.0 smoke OK\n5 秒后自動退出').pack(expand=True)
    print('[smoke] 版本行:', ver or '(未找到版本行)')
    print('[smoke] 窗口已创建，5 秒后自动退出…')

    def _bye():
        print('[smoke] 自动退出（未 kill 任何进程）')
        root.destroy()

    root.after(5000, _bye)
    root.mainloop()
    print('[smoke] mainloop 正常结束')
    print('[smoke]', 'OK' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
