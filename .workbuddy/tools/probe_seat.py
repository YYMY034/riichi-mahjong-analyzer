# -*- coding: utf-8 -*-
"""验证 BlackBox 的座位参数化 + 立直表示修复。

三件事：
  1. 四家分别能问出合法出牌（不是只有东家）；
  2. `riichi_players` 落到主程序里是**绝对座位号**，`_riichi_pos_set()` 非空
     —— 这是防守通道能不能生效的唯一判据；
  3. `model` 覆写只在本家决策期间生效，返回后常量复原。
"""
import sys
import threading

import bb_sim2 as S

sys.stdout.reconfigure(encoding='utf-8')


def main():
    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    T = mod.MahjongTile
    bb = S.BlackBox(mod, GUI)

    def mk(names):
        return [T(*S.KINDS[S.i2name_idx(n)]) if hasattr(S, 'i2name_idx')
                else T(*n) for n in names]

    # 用索引造手牌更稳
    def hand_of(idxs):
        return [T(*S.KINDS[i]) for i in idxs]

    # 南家 13 张：123m 456p 789s 东东 白发 + 摸 中
    h13 = hand_of([0, 1, 2, 12, 13, 14, 24, 25, 26, 27, 27, 31, 32])
    draw = T(*S.KINDS[33])
    h14 = h13 + [draw]

    discards = {s: [] for s in S.SEATS}
    melds = {s: [] for s in S.SEATS}
    out = {}

    def run():
        for seat in S.SEATS:
            best, verdict, diag = bb.decide(
                h14, discards, melds, None,
                ['south'] if seat != 'south' else [],   # 南家立直中（对南家自己来说不算对手）
                seat == 'east', '东', seat=seat)
            a = bb.app
            out[seat] = {
                'best': best,
                'wind': a.turn_manager.get_my_position(),
                'my_abs': a._get_my_abs_seat_num(),
                'riichi_raw': sorted(a.riichi_players),
                'riichi_pos': sorted(a._riichi_pos_set()),
                'exc': [d for d in diag if str(d).startswith('EXC')],
            }
        # model 覆写复原检查
        old = mod.UKEIRE_BUDGET_RATIO
        bb.decide(h14, discards, melds, None, [], True, '东', seat='east',
                  model={'UKEIRE_BUDGET_RATIO': 0.95})
        out['model_restored'] = (mod.UKEIRE_BUDGET_RATIO == old)
        out['old_value'] = old

    th = threading.Thread(target=run, daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    th.join(timeout=30)
    bb.close()

    ok = True
    for seat in S.SEATS:
        r = out[seat]
        print('%-6s 门风=%s 座位号=%s 出牌=%-4s riichi_raw=%s riichi_pos=%s %s'
              % (seat, r['wind'], r['my_abs'], r['best'],
                 r['riichi_raw'], r['riichi_pos'],
                 ('!! %s' % r['exc']) if r['exc'] else ''))
        if r['best'] is None:
            ok = False
        if r['wind'] != seat:
            ok = False
    # 南家视角：自己立直不算"对手"，所以 riichi_pos 应为空；
    # 其它三家视角：南家在立直，riichi_pos 必须含 'south'
    for seat in ('east', 'west', 'north'):
        if 'south' not in out[seat]['riichi_pos']:
            print('!! %s 视角看不到南家立直 —— 防守通道仍然失效' % seat)
            ok = False
    if out['south']['riichi_pos']:
        print('!! 南家把自己算成对手了：%s' % out['south']['riichi_pos'])
        ok = False
    if not out['model_restored']:
        print('!! model 覆写没复原：UKEIRE_BUDGET_RATIO=%r' % mod.UKEIRE_BUDGET_RATIO)
        ok = False

    print('\n%s' % ('全部通过' if ok else '有失败项'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
