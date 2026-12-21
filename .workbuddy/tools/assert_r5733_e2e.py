# -*- coding: utf-8 -*-
"""r57.33 端到端断言：混合役听牌（1筒有役 / 4筒无役）。

★变异敏感是唯一验收标准★：把 `_win_has_yaku` 里的
`is_menzen=not is_open` 改回 `is_menzen=True`，本探针必须 FAIL。
（踩过九次的坑：断言测不到真改点 = 没测）

场景来源（真实对局 2026-10-27 14:23:38）：
  副露 789m + 789s，暗手 1p1p2p3p 1s2s3s，待牌 {1筒, 4筒}
  和 1筒 → 123p + 11p雀头 ⇒ 純全帯幺九（有役）
  和 4筒 → 234p + 11p雀头 ⇒ 234p 无幺九、副露手无平和 ⇒ 无役
  引擎按假役「平和」把手当正常两面听，死守 70 秒到流局。

用法：python assert_r5733_e2e.py [主程序路径]
"""
import sys, os, io, ast, importlib.util
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, '日麻记牌器增强版.py')
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

PASS, FAIL = [], []


def chk(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name,
                       ('  << ' + detail) if (detail and not cond) else ''))


def load(path):
    spec = importlib.util.spec_from_file_location('mjmod33', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    # 探针隔离铁律：auto_diag 是模块级裸名，`_mixed_yaku_guard` 会调它 ⇒
    # 不覆盖就会把测试数据写进实盘 logs/auto_debug_*.log
    # （2026-10-27 14:44:40 / 14:45:02 各污染 2 行，已实证）。
    m.auto_diag = lambda *a, **k: None
    return m


def main():
    m = load(SRC)
    T = m.MahjongTile
    GUI = m.CompleteMahjongRecordEnhancedGUI

    # ---------- 结构断言：方法真的是类体直接子节点（防误插进函数体） ----------
    tree = ast.parse(open(SRC, encoding='utf-8').read())
    cls = None
    for n in ast.walk(tree):
        if isinstance(n, ast.ClassDef) and n.name == 'CompleteMahjongRecordEnhancedGUI':
            cls = n
            break
    chk('类体找到', cls is not None)
    direct = {n.name: n for n in (cls.body or [])
              if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for fn in ('_win_has_yaku', '_any_win_yaku_direct',
               '_listen_no_yaku', '_listen_yaku_split', '_mixed_yaku_guard'):
        chk('方法 %s 是类体直接子节点' % fn, fn in direct)
    # 尾部未被截断：类体最后一个方法之后仍有内容
    chk('类体尾部未被截断', bool(cls.body) and len(cls.body) > 10)

    # ---------- 参数存在性 ----------
    for fn, params in (('_any_win_yaku_direct', 6), ('_listen_no_yaku', 4),
                       ('_listen_yaku_split', 5),
                       ('_listen_direct_has_yaku', 4)):
        if fn in direct:
            a = direct[fn].args
            got = len(a.args)  # 含 self
            chk('%s 参数个数=%d (is_open 已加)' % (fn, params), got == params,
                '实得 %d' % got)

    # ---------- 功能断言：真实场景 ----------
    inst = GUI.__new__(GUI)          # 不用 MagicMock（会击穿限频闸门）
    hand13 = [T('pin', 1), T('pin', 1), T('pin', 2), T('pin', 3),
              T('sou', 1), T('sou', 2), T('sou', 3),
              T('man', 7), T('man', 8), T('man', 9),
              T('sou', 7), T('sou', 8), T('sou', 9)]
    p1, p4 = T('pin', 1), T('pin', 4)
    assert len(hand13) == 13

    # 1) 逐张：副露口径下 1筒有役 / 4筒无役
    chk('副露口径 1筒=有役',
        inst._win_has_yaku(hand13, p1, None, None, is_open=True) is True)
    chk('副露口径 4筒=无役',
        inst._win_has_yaku(hand13, p4, None, None, is_open=True) is False)
    # 2) 门清口径 4筒 应判有役（平和）—— 证明 is_open 真的在起作用
    chk('门清口径 4筒=有役(平和)',
        inst._win_has_yaku(hand13, p4, None, None, is_open=False) is True)

    # 3) 拆待牌
    w_all, yw, nw = inst._listen_yaku_split(
        hand13, None, is_open=True, wts=[p1, p4])
    chk('split: 有役待牌只有 1筒',
        [str(t) for t in yw] == ['1筒'], '实得 %s' % [str(t) for t in yw])
    chk('split: 无役待牌只有 4筒',
        [str(t) for t in nw] == ['4筒'], '实得 %s' % [str(t) for t in nw])

    # 4) 任一有役口径保持（不破坏 r56.62 语义）
    chk('_listen_no_yaku(is_open=True) 仍判整手有役',
        inst._listen_no_yaku(hand13, None, is_open=True)[1] is True)

    # 5) 混合役罚分：1筒 已被别人打过 2 张 ⇒ 有效活张 2 ⇒ 罚 3.0
    ku = Counter({p1: 2})
    pen = inst._mixed_yaku_guard(hand13, ku, True)
    chk('混合役罚分 > 0（有效活张 2 ⇒ 3.0）', pen == 3.0, '实得 %r' % pen)
    # 6) 1筒 绝张 ⇒ 罚 10.0
    pen0 = inst._mixed_yaku_guard(hand13, Counter({p1: 4}), True)
    chk('1筒绝张 ⇒ 罚 10.0', pen0 == 10.0, '实得 %r' % pen0)
    # 7) 门清不罚（立直是役）
    chk('门清不罚', inst._mixed_yaku_guard(hand13, ku, False) == 0.0)
    # 8) 无无役待牌时不罚（普通有役听牌不能被误伤）
    mono = [T('man', 2), T('man', 3), T('man', 4),
            T('pin', 5), T('pin', 5), T('pin', 5),
            T('sou', 6), T('sou', 7), T('sou', 8),
            T('man', 6), T('man', 7), T('man', 8),
            T('sou', 2)]                                    # 断幺九 听 2条/5条?
    _w, _y, _n = inst._listen_yaku_split(mono, None, is_open=True)
    chk('无无役待牌 ⇒ 罚 0（不误伤）',
        inst._mixed_yaku_guard(mono, None, True) == 0.0,
        'split yw=%s nw=%s' % ([str(t) for t in _y], [str(t) for t in _n]))

    # ---------- 已撤回的扩展：必须保持"未接入" ----------
    # r57.33 曾把「有役待牌活张=0 ⇒ 判死听」接进 _dead_tenpai，实测会误伤
    # 「副露 + 役种路线全断」场景（r5650 的 A11），已撤回。这里钉住"别偷偷
    # 接回去"—— 要接必须同时加"至少一条活役路"的门并独立回归验证。
    _src_txt = open(SRC, encoding='utf-8').read()
    chk('_dead_tenpai 未接有效活张扩展（已撤回，防偷偷回归）',
        '_eff67 <= 0' not in _src_txt
        and '_effective_tenpai_ukeire(' not in _src_txt)

    print('\n===== %d PASS / %d FAIL =====' % (len(PASS), len(FAIL)))
    if FAIL:
        print('FAILED: %s' % FAIL)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
