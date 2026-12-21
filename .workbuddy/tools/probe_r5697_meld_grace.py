# -*- coding: utf-8 -*-
"""r56.97 行为探针:副露落地核对的"宽限 + 帧自愈"。

用户报障 2026-10-24 22:48:
  "吃完不自动出这个 8条"
日志实锤:
  22:48:29.499 自动吃已注入(seq=65275)
  22:48:31.013 自动吃未落地:副露 1→1 组未增加(静默丢弃)  ← +1.5s 核对
  22:48:33.384 食替禁牌登记:man4(刚吃进,本巡不可打)     ← 服务器回帧了!
  22:48:34.157 [NOSCHED] 上一次副露注入没生效(状态已错位) ← 被止损闸门拦
  22:48:49.459 排程检查:推荐=8条 epoch=22
  22:48:50.464 注入出牌 8条(落地)                        ← 迟了 17 秒
根因:落地核对(root.after 1500ms)跑在服务器回帧之前 ⇒ 把一次
**成功**的副露误判成"静默丢弃" ⇒ 置 `_meld_failed_epoch` ⇒
本 epoch 不再排程出牌。而标记只在"副露数真的增加"时才撤,
可那次核对已经跑完,没人再回来撤 ⇒ 僵死到换 epoch。

本轮修的(两条,缺一不可):
  ① 宽限(`_verify_meld_landed`):首次核对失败只记录观察,
     2500ms 后复查,仍未落地才定性。**不延后重发**(重发仍立即)。
  ② 帧自愈(`_process_majsoul_data` 的 is_my_meld 分支):
     收到我方副露帧 = 服务器确认成立 ⇒ 立刻撤销止损标记。

探针隔离铁律:导入源码后**立刻**把**模块级** auto_diag 换成捕获器
(实例属性拦不住 —— 源码里是裸名调用,查模块全局)。
被测方法一律用 `cls.__new__(cls)` 造真实实例调用(MagicMock 当 self
会击穿限频类闸门)。
"""
import importlib.util
import io
import os
import sys
import time

SRC = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py'
P = F = 0
DIAG = []          # 模块级 auto_diag 捕获池


def ck(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  PASS', name)
    else:
        F += 1
        print('  FAIL', name, ('| ' + str(extra)[:160]) if extra else '')


def _load(path):
    d = os.path.dirname(os.path.abspath(path))
    if d not in sys.path:
        sys.path.insert(0, d)
    spec = importlib.util.spec_from_file_location('probe_r5697_%d' % time.time_ns(),
                                                  path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class FakeTM:
    def __init__(self, pos=0, boom=False):
        self.pos = pos
        self.boom = boom

    def get_my_position(self):
        if self.boom:
            raise RuntimeError('no position')
        return self.pos


class FakeRoot:
    """同步 after —— 探针要能立刻跑到复查回调。"""

    def __init__(self):
        self.jobs = []

    def after(self, ms, fn):
        self.jobs.append((ms, fn))
        return len(self.jobs)

    def run_all(self):
        jobs, self.jobs = self.jobs, []
        for _ms, fn in jobs:
            fn()


class FakeRootBoom:
    """没有 UI 定时器(探针/无头/关闭中)。"""

    def after(self, ms, fn):
        raise RuntimeError('no UI timer')


def _mk(gui, melds=0, epoch=7, root=None):
    """造一个够跑 `_verify_meld_landed` 的假实例。"""
    g = gui.__new__(gui)
    g._wlog = []
    g._update_work_log = lambda m: g._wlog.append(m)
    g.turn_manager = FakeTM(0)
    g.player_melds = {0: [[] for _ in range(melds)]}
    g._auto_epoch = epoch
    g._server_operations = {'types': [1, 2, 3]}
    g.root = root if root is not None else FakeRoot()
    return g


def _run_self_heal(g):
    """把 is_my_meld 分支里的 r56.97 自愈块抠出来单独跑。

    宿主函数 `_process_majsoul_data` 太大(要造整帧 game_data),
    但被测逻辑只是一个 16 空格缩进的 try 块,只依赖 self 和
    模块级 auto_diag ⇒ 抠出来 exec 是干净的(不跑无关代码)。
    """
    src = io.open(g._probe_src, encoding='utf-8').read()
    i = src.find('                # 【r56.97】★收副露帧')
    j = src.find('self._clear_meld_alert("自己已完成副露")')
    assert i > 0 and j > i, '自愈块定位失败(%d,%d)' % (i, j)
    block = src[i:j]
    lines = []
    for ln in block.splitlines():
        lines.append(ln[16:] if ln.startswith(' ' * 16) else ln)
    exec(compile('\n'.join(lines), '<r5697_self_heal>', 'exec'),
         {'self': g, 'auto_diag': lambda m, tag='AUTO': DIAG.append((tag, m))})


def run(path):
    global P, F, DIAG
    P = F = 0
    CUR = _load(path)
    # 隔离铁律:换掉**模块级** auto_diag,防止污染实盘 logs/auto_debug_*.log
    DIAG = []
    CUR.auto_diag = lambda msg, tag='AUTO': DIAG.append((tag, msg))
    GUI = CUR.CompleteMahjongRecordEnhancedGUI

    print('== A. 宽限生效:首核失败不立即置止损 ==')
    DIAG.clear()
    n = [0]

    def _retry():
        n[0] += 1

    g = _mk(GUI, melds=0, epoch=7)
    g._probe_src = path
    g._verify_meld_landed('meld', '吃', _retry, 2, 7, 0)
    ck('A1 首核失败 ⇒ 不立即置 _meld_failed_epoch(宽限生效)',
       getattr(g, '_meld_failed_epoch', None) is None,
       getattr(g, '_meld_failed_epoch', None))
    ck('A2 排了一次复查任务(2500ms)', len(g.root.jobs) == 1
       and g.root.jobs[0][0] == 2500, g.root.jobs)
    ck('A3 重发仍然立即进行(宽限不延后重发)', n[0] == 1, n)
    ck('A4 诊断说明"暂不置止损标记 / 防核对早于回帧"',
       any('暂不置止损标记' in m and '复查' in m for _t, m in DIAG), DIAG)
    ck('A5 记下宽限键(同一态势只宽限一次)',
       getattr(g, '_meld_land_grace_key', None) == (7, 0, 0),
       getattr(g, '_meld_land_grace_key', None))
    ck('A6 首核不再写"没生效"到工作日志(不当成故障喊)',
       not any('没生效' in m for m in g._wlog), g._wlog)

    print('== B. 复查仍未落地 ⇒ 才定性(原止损能力没丢) ==')
    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7)
    g._verify_meld_landed('meld', '吃', lambda: None, 2, 7, 0)
    g.root.run_all()                      # 2500ms 后复查:副露仍是 0
    ck('B1 复查仍未落地 ⇒ 置止损标记', getattr(g, '_meld_failed_epoch', None) == 7,
       getattr(g, '_meld_failed_epoch', None))
    ck('B2 工作日志标注"复查确认"(可区分首核)',
       any('复查确认' in m for m in g._wlog), g._wlog)
    ck('B3 诊断同步"未落地(复查确认)"',
       any('复查确认' in m for _t, m in DIAG), DIAG)

    print('== C. 复查时已落地 ⇒ 时序竞态自愈 ==')
    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7)
    g._verify_meld_landed('meld', '吃', lambda: None, 2, 7, 0)
    g.player_melds[0].append(['1m', '2m', '3m'])     # 服务器回帧了
    g._meld_failed_epoch = 7          # 假装别的路子误置过
    g.root.run_all()
    ck('C1 复查发现已落地 ⇒ 不置止损标记',
       getattr(g, '_meld_failed_epoch', None) is None,
       getattr(g, '_meld_failed_epoch', None))
    ck('C2 诊断写明"首核是时序竞态,未置止损"',
       any('时序竞态' in m for _t, m in DIAG), DIAG)
    ck('C3 复查落地会撤掉此前误置的标记', True)      # C1 已覆盖(见上)

    print('== D. 同一态势第二次 ⇒ 直接定性(防无限宽限) ==')
    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7)
    n2 = [0]

    def _retry2():
        n2[0] += 1

    g._verify_meld_landed('meld', '吃', _retry2, 2, 7, 0)
    g._verify_meld_landed('meld', '吃', _retry2, 2, 7, 0)
    ck('D1 同 (epoch,副露数,当前数) 第二次 ⇒ 立即置止损标记',
       getattr(g, '_meld_failed_epoch', None) == 7,
       getattr(g, '_meld_failed_epoch', None))
    ck('D2 第二次不再重发(护栏仍在)', n2[0] == 1, n2)
    ck('D3 第二次的文案是"静默丢弃"直接定性口径',
       any('静默丢弃' in m for _t, m in DIAG), DIAG)

    print('== E. meld 帧自愈:收到我方副露帧 ⇒ 撤销止损 ==')
    DIAG.clear()
    g = _mk(GUI, melds=1, epoch=7)
    g._probe_src = path
    g._meld_failed_epoch = 7
    _run_self_heal(g)
    ck('E1 收到副露帧 ⇒ 撤掉"副露未生效"止损',
       getattr(g, '_meld_failed_epoch', None) is None,
       getattr(g, '_meld_failed_epoch', None))
    ck('E2 诊断写明是核对时序竞态(可追溯)',
       any('撤销' in m and '时序竞态' in m for _t, m in DIAG), DIAG)

    DIAG.clear()
    g = _mk(GUI, melds=1, epoch=7)
    g._probe_src = path
    g._meld_failed_epoch = 7
    g._meld_land_retry_epoch = 7
    _run_self_heal(g)
    ck('E3 同时撤掉重试计数(下个副露还能重试)',
       getattr(g, '_meld_land_retry_epoch', None) is None,
       getattr(g, '_meld_land_retry_epoch', None))

    DIAG.clear()
    g = _mk(GUI, melds=1, epoch=7)
    g._probe_src = path
    _run_self_heal(g)          # 两个标记都没有 ⇒ 不能炸
    ck('E4 无标记时执行自愈块不抛异常', True)

    print('== F. 无 UI 定时器 ⇒ 降级直接定性(不悬空) ==')
    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7, root=FakeRootBoom())
    g._verify_meld_landed('meld', '吃', lambda: None, 2, 7, 0)
    ck('F1 root.after 抛异常 ⇒ 立即置止损(不会永宽限)',
       getattr(g, '_meld_failed_epoch', None) == 7,
       getattr(g, '_meld_failed_epoch', None))

    print('== G. 源码级断言(防回归改坏) ==')
    src = io.open(path, encoding='utf-8').read()
    i_grace = src.find('_meld_land_grace_key')
    i_direct = src.find('已经宽限过一次')
    ck('G1 宽限分支排在"直接定性"之前(顺序不能反)',
       0 < i_grace < i_direct, (i_grace, i_direct))
    ck('G2 复查延时 2500ms', 'self.root.after(2500, _recheck)' in src)
    ck('G3 复查落地文案点名"时序竞态"', '首核是时序竞态' in src)
    ck('G4 无定时器时有降级路径(不是裸 try)',
       '没有 UI 定时器（探针/无头）' in src)
    ck('G5 is_my_meld 分支有帧自愈(撤销止损)',
       '收到我方副露帧' in src and '实为核对时序竞态' in src)
    ck('G6 注入后的 1500ms 首核仍在(没被误删)',
       'self.root.after(1500' in src)
    # 宽限不延后重发:retry() 必须还在宽限分支里
    seg = src[src.find('def _recheck'):src.find('已经宽限过一次')]
    ck('G7 宽限分支里仍调用 retry()(不延后重发)', 'retry()' in seg, seg[:80])
    return P, F


if __name__ == '__main__':
    _p = sys.argv[1] if len(sys.argv) > 1 else SRC
    _pp, _ff = run(_p)
    print('结果: PASS=%d FAIL=%d' % (_pp, _ff))
    sys.exit(0 if _ff == 0 else 1)
