# -*- coding: utf-8 -*-
"""r57.47 回归探针 —— 两个改动各一组用例。

T1  final_scores 口径修复（`_collect_score_extra`）
    旧口径取「最近一条 game_end」⇒ 拿到上一局的终局分。
    新口径取「最后一条带 scores 的记录」⇒ 导出这一刻的点数。
    用 2026-10-28 六个真实 replay 的 score_history 回放验证。

T2  「维持向听优先」抬回的危险度否决（`_danger_lift_veto`）
    用 2026-10-28 全天 5 次「维持向听优先」的真实危险度回放验证。

跑法（必须用带 tkinter 的 3.14；.workbuddy-ai 的 3.13 没有 tkinter）：
  C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe \
      .workbuddy/tools/probe_r5747_final_and_lift_veto.py
"""
import glob
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MAIN = os.path.join(ROOT, '日麻记牌器增强版.py')

FAIL = []
OK = []


def check(name, cond, detail=''):
    if cond:
        OK.append(name)
        print('  PASS  %s%s' % (name, ('  ' + detail) if detail else ''))
    else:
        FAIL.append(name)
        print('  FAIL  %s%s' % (name, ('  ' + detail) if detail else ''))


def load_main():
    spec = importlib.util.spec_from_file_location('mjmain', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _GS(object):
    pass


class _App(object):
    pass


def make_app(mod, hist, seat):
    app = mod.CompleteMahjongRecordEnhancedGUI.__new__(
        mod.CompleteMahjongRecordEnhancedGUI)
    gs = _GS()
    gs.score_history = hist
    gs.my_seat = seat
    app.majsoul_game_state = gs
    return app


def old_collect(hist):
    """旧口径的复刻（只为对照，不参与判定）。"""
    for r in reversed(hist):
        if r.get('tag') == 'game_end':
            return r.get('scores')
    return hist[-1].get('scores') if hist else None


def true_final(hist):
    for r in reversed(hist):
        s = r.get('scores')
        if isinstance(s, list) and len(s) >= 2:
            return s
    return None


# ══════════════════════════════════════════════════════════════════════
# T1  final_scores
# ══════════════════════════════════════════════════════════════════════
def t1(mod):
    print('\n[T1] final_scores 口径')
    files = sorted(glob.glob(os.path.join(ROOT, 'logs',
                                          'replay_20261028_*.json')))
    check('T1.0 至少 6 个 2026-10-28 复盘文件', len(files) >= 6,
          '实际 %d（每打完一局会多一个）' % len(files))
    if not files:
        return

    n_old_wrong = 0
    n_new_wrong = 0
    for f in files:
        d = json.load(open(f, encoding='utf-8'))
        hist = d['score_history']
        seat = d['my_seat_no']
        app = make_app(mod, hist, seat)
        out = mod.CompleteMahjongRecordEnhancedGUI._collect_score_extra(app)
        got = out.get('final_scores')
        exp = true_final(hist)
        old = old_collect(hist)
        tag = os.path.basename(f)[7:20]
        if old != exp:
            n_old_wrong += 1
        if got != exp:
            n_new_wrong += 1
        print('    %s  seat=%d  新=%s  旧=%s  真=%s'
              % (tag, seat, got, old, exp))

        # 顺位也要跟着对
        exp_rank = sorted(exp, reverse=True).index(exp[seat]) + 1
        check('T1.%s 新口径终局分 == 真实终局分' % tag, got == exp,
              '新=%s 真=%s' % (got, exp))
        check('T1.%s 顺位正确（%d 位）' % (tag, exp_rank),
              out.get('final_rank') == exp_rank,
              '报=%s 真=%s' % (out.get('final_rank'), exp_rank))

    print('    旧口径错 %d/%d 局，新口径错 %d/%d 局'
          % (n_old_wrong, len(files), n_new_wrong, len(files)))
    check('T1.A 旧口径确实会错（>=3 局）', n_old_wrong >= 3,
          '错 %d 局' % n_old_wrong)
    check('T1.B 新口径全对', n_new_wrong == 0, '错 %d 局' % n_new_wrong)

    # 报告里分析的那 6 局：旧导出说 3/3/1/3/3/3，真实是 3/3/1/2/4/4
    # （第 7 个文件是报告之后新打完的一局，只打印不参与这条断言）
    ranks = []
    for f in files:
        d = json.load(open(f, encoding='utf-8'))
        hist, seat = d['score_history'], d['my_seat_no']
        app = make_app(mod, hist, seat)
        out = mod.CompleteMahjongRecordEnhancedGUI._collect_score_extra(app)
        ranks.append(out.get('final_rank'))
    print('    真实名次序列 = %s（旧导出 = [3,3,1,3,3,3,…]）' % ranks)
    check('T1.C 报告那 6 局的真实名次 == [3,3,1,2,4,4]',
          ranks[:6] == [3, 3, 1, 2, 4, 4], str(ranks[:6]))


# ══════════════════════════════════════════════════════════════════════
# T2  _danger_lift_veto
# ══════════════════════════════════════════════════════════════════════
def t2(mod):
    print('\n[T2] 「维持向听优先」抬回否决')
    V = mod.CompleteMahjongRecordEnhancedGUI._danger_lift_veto

    # —— 真实回放（2026-10-28 全天 5 次）——
    # (时间, d_keep, thr, d_drop, 期望否决?)
    cases = [
        ('20:31:58', 9, 8, 1, True,   '正是那次 −8300 満貫；否决后改打 2筒'),
        ('20:34:48', 9, 8, 1, True,   '否决后改打 9筒(危险1)'),
        ('20:10:05', 7, 6, 0, True,   '否决后改打 7万(危险0)'),
        ('20:39:11', 7, 6, 2, False,  '差 5 < 6，保持原判（零回归）'),
        ('18:27:10', 8, 8, 2, False,  '8 未达 阈值+1=9，保持原判（零回归）'),
    ]
    for t, dk, thr, dd, exp, note in cases:
        got = V(dk, dd, thr)
        check('T2.%s d_keep=%d thr=%d d_drop=%d ⇒ %s'
              % (t, dk, thr, dd, '否决' if exp else '放行'),
              got == exp, note)

    # —— 边界 ——
    check('T2.B1 阈值 0（未启用守门）⇒ 永不否决', V(10, 0, 0) is False)
    check('T2.B2 阈值 None ⇒ 永不否决', V(10, 0, None) is False)
    check('T2.B3 压线不否决（d_keep == thr）', V(8, 1, 8) is False)
    check('T2.B4 超线 1 且退向听有安全牌 ⇒ 否决', V(9, 1, 8) is True)
    check('T2.B5 退向听也危险（d_drop == thr-1）⇒ 不否决', V(9, 7, 8) is False)
    check('T2.B6 全危险（d_keep=d_drop=10）⇒ 不否决', V(10, 10, 8) is False)
    check('T2.B7 差距刚好 6 ⇒ 否决', V(8, 2, 6) is True)
    check('T2.B8 差距 5 ⇒ 不否决', V(8, 3, 6) is False)
    check('T2.B9 非法入参 ⇒ 不否决（不抛异常）', V('x', None, 'y') is False)

    # —— 源码在位检查（防止有人把调用点删了却留着函数）——
    src = open(MAIN, encoding='utf-8').read()
    check('T2.S1 调用点存在', '_veto_lift = self._danger_lift_veto(' in src)
    check('T2.S2 否决分支的日志文案存在', '否决向听优先，保持安全牌打头' in src)
    check('T2.S3 新分支在 _no_future 之前（先否决、再判牌山见底）',
          src.index('if _veto_lift:') < src.index('elif _no_future:'))


def t3(mod):
    """【r57.48】让位实例静默：`_second_instance_quiet` 从 r56.26 起设了没人读，
    导致旧窗口继续往同一份 auto_debug 日志写自己那局的数据。
    这里验证 auto_diag 的门真的生效。"""
    print('\n[T3] 让位实例静默（auto_diag 门）')
    import tempfile
    tmp = tempfile.mkdtemp(prefix='r5748_')
    old_dir = mod._DIAG_DIR
    mod._DIAG_DIR = tmp
    # 【r57.51】日志分流：没走过 main() 的进程写 tool_debug_*。
    # 本段测的是 auto_diag 的**静默门**，与分流无关 ⇒ 显式标记成实盘进程，
    # 否则读 auto_debug_* 永远读不到（r57.51 引入分流后本段开始误报）。
    old_main = getattr(mod, '_MAIN_ENTERED', False)
    try:
        mod.set_main_entered(True)
        def read_all():
            p = os.path.join(
                tmp, 'auto_debug_%s.log'
                % __import__('datetime').datetime.now().strftime('%Y%m%d'))
            if not os.path.exists(p):
                return ''
            return open(p, encoding='utf-8').read()

        mod.set_second_instance_quiet(False)
        mod.auto_diag('正常实例写一条', tag='PLAY')
        base = read_all()
        check('T3.1 正常实例能写日志', '正常实例写一条' in base)

        mod.set_second_instance_quiet(True)
        mod.auto_diag('让位实例不该写这条', tag='PLAY')
        after = read_all()
        check('T3.2 让位实例的 PLAY 日志被丢弃', '让位实例不该写这条' not in after)
        check('T3.3 已有的正常日志没被清掉', '正常实例写一条' in after)

        mod.auto_diag('让位实例的生命周期日志', tag='START')
        check('T3.4 START 类日志仍然写（能看出旧窗口还活着）',
              '让位实例的生命周期日志' in read_all())

        mod.set_second_instance_quiet(False)
        mod.auto_diag('收回后恢复写日志', tag='PLAY')
        check('T3.5 收回后恢复写入', '收回后恢复写日志' in read_all())

        src = open(MAIN, encoding='utf-8').read()
        check('T3.S1 分析入口有静默早退',
              'if getattr(self, \'_second_instance_quiet\', False):' in src)
        check('T3.S2 让位时设置全局', 'set_second_instance_quiet(True)' in src)
        check('T3.S3 收回时清除全局', 'set_second_instance_quiet(False)' in src)
        check('T3.S4 画像异常带上异常正文',
              "type(_pe).__name__, _pe" in src)
    finally:
        mod._DIAG_DIR = old_dir
        mod.set_second_instance_quiet(False)
        mod.set_main_entered(old_main)


def main():
    print('加载主程序 ...')
    mod = load_main()
    t1(mod)
    t2(mod)
    t3(mod)
    print('\n' + '=' * 60)
    print('通过 %d 项，失败 %d 项' % (len(OK), len(FAIL)))
    if FAIL:
        for f in FAIL:
            print('  ✗ ' + f)
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
