# -*- coding: utf-8 -*-
"""r56.73 行为探针:副露注入的"落地确认"(静默丢弃不再无声)。

用户报障 2026-10-22 08:41:54:
  "第一轮碰完东,没给我自动出牌,也没识别到我给他出了一条"
日志实锤链条:
  [08:41:54.681] 自动碰已注入(seq=65262 index=0)
                ← 此后**没有任何落地确认**,也没有拒绝记录
  [08:42:10.788] 排程检查:推荐=1条 op=1 手牌=14张 ← 程序以为轮到我
  [08:42:11.802] 注入出牌 1条(seq=65263)
  [08:42:15.006] 重发后仍未落地 —— 需手动
根因:碰那帧被服务器**静默丢弃**(不报错、不回拒),旧口径
`_verify_auto_op` 只认"明确拒绝",`if not rej: return` ⇒ 完全无感。
暗手因此停在 13 张(碰后应为 11),而 13%3==1,出牌注入全被服务器丢弃。

本轮修的:
  · `_my_meld_count`            我方副露组数(硬信号)
  · `_verify_meld_landed`       副露数没增加 ⇒ 明确喊出来 + 重试一次
  · `_meld_failed_epoch`        出牌止损:本 epoch 内不再排程出牌
  · `_retry_meld` 补排核对      重试成功后能撤掉止损
  · `_maybe_auto_play` 止损闸门

★ r56.97 口径更新(2026-10-24,行为改进不是回退)★
实盘 22:48 吃 4万:注入后 +1.5s 核对判"未落地"并置止损,但服务器
其实在 +3.9s 回帧了 ⇒ 误判把整巡出牌拦掉("吃完不自动出 8条")。
⇒ 首核失败改为**宽限**:只记录观察,2500ms 复查后才定性。
本探针 B/E 段已按新口径改写(首核不置标记 / 不写"没生效";
复查仍未落地才置标记并喊"复查确认")。止损能力本身没丢,
只是从"立即"挪到"复查后",且文案可区分是哪一轮判的。

探针隔离铁律:导入源码后**立刻**把**模块级** auto_diag 换成捕获器
(实例属性 g.auto_diag 拦不住 —— 源码里是裸名调用,查模块全局)。
"""
import importlib.util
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
    spec = importlib.util.spec_from_file_location('probe_r5673_%d' % time.time_ns(),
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
    """同步 after —— 探针要能立刻跑到回调。"""

    def __init__(self):
        self.jobs = []

    def after(self, ms, fn):
        self.jobs.append((ms, fn))
        return len(self.jobs)

    def run_all(self):
        jobs, self.jobs = self.jobs, []
        for _ms, fn in jobs:
            fn()


class FakeIC:
    def __init__(self, seq=9001):
        self.seq = seq
        self.calls = []

    def request_input_chi_peng_gang(self, op_type, index=0):
        self.calls.append((op_type, index))
        self.seq += 1
        return self.seq


def _mk(gui, melds=0, hand=14, pos=0, epoch=7):
    """造一个够跑被测方法的假实例。"""
    g = gui.__new__(gui)
    g._wlog = []
    g._update_work_log = lambda m: g._wlog.append(m)
    g._auto_no_schedule_log = lambda m: g._wlog.append('NOSCH:' + m)
    g._throttled = []
    g._auto_diag_throttle = (
        lambda k, m, **kw: g._throttled.append((k, m)))
    g._auto_diag_switch_off = lambda: None
    g.turn_manager = FakeTM(pos)
    g.player_melds = {pos: [[] for _ in range(melds)]}
    g.player_hands = {pos: ['1m'] * hand}
    g._auto_epoch = epoch
    g._auto_play_enabled = True
    g._op_reject_for = lambda seq, max_age=30.0: None      # 默认:无拒绝
    g.majsoul_interceptor = FakeIC()
    g._server_operations = {'types': [1, 2, 3]}
    g.root = FakeRoot()
    return g


def run(path):
    global P, F, DIAG
    P = F = 0
    CUR = _load(path)
    # 隔离铁律:换掉**模块级** auto_diag,防止污染实盘 logs/auto_debug_*.log
    DIAG = []
    CUR.auto_diag = lambda msg, tag='AUTO': DIAG.append((tag, msg))
    GUI = CUR.CompleteMahjongRecordEnhancedGUI

    print('== A. _my_meld_count 读的是 player_melds ==')
    g = _mk(GUI, melds=2, pos=0)
    ck('A1 副露 2 组 ⇒ 2', g._my_meld_count() == 2, g._my_meld_count())
    g.player_melds = {}
    ck('A2 键不存在 ⇒ 0(不是崩)', g._my_meld_count() == 0)
    g.turn_manager = FakeTM(boom=True)
    ck('A3 取不到位置(抛异常) ⇒ -1(调用方据此跳过,不误判)', g._my_meld_count() == -1)

    print('== B. _verify_meld_landed 六个分支 ==')
    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7)
    g._verify_meld_landed('meld', '碰', lambda: None, 2, 7, 0)
    # 【r56.97】首核失败进"宽限":不立即定性(防核对早于服务器回帧)
    ck('B1 首核失败不立即写"没生效"(宽限:只记录观察)',
       not any('没生效' in m for m in g._wlog), g._wlog)
    ck('B1b AUTO 诊断说明"暂不置止损标记 + 待复查"',
       any('暂不置止损标记' in m and '复查' in m for _t, m in DIAG), DIAG)
    ck('B1c 首核不置出牌止损标记(2500ms 复查后才定性)',
       getattr(g, '_meld_failed_epoch', None) is None,
       getattr(g, '_meld_failed_epoch', None))
    ck('B1d 排了 2500ms 复查任务', len(g.root.jobs) == 1
       and g.root.jobs[0][0] == 2500, g.root.jobs)
    g.root.run_all()          # 复查:副露仍未增加 ⇒ 现在才定性
    ck('B1e 复查仍未落地 ⇒ 才置止损标记 + 报"复查确认"',
       getattr(g, '_meld_failed_epoch', None) == 7
       and any('复查确认' in m for m in g._wlog),
       (getattr(g, '_meld_failed_epoch', None), g._wlog))

    DIAG.clear()
    g = _mk(GUI, melds=1, epoch=7)
    g._verify_meld_landed('meld', '碰', lambda: None, 2, 7, 0)
    ck('B2 副露 0→1 ⇒ 不报错', not any('没生效' in m for m in g._wlog), g._wlog)
    ck('B2b 留"落地确认"诊断', any('落地确认' in m for _t, m in DIAG), DIAG)
    ck('B2c 不置止损标记', getattr(g, '_meld_failed_epoch', None) is None)

    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=9)
    g._verify_meld_landed('meld', '碰', lambda: None, 2, 7, 0)
    ck('B3 epoch 7→9 ⇒ 不报"没生效"', not any('没生效' in m for m in g._wlog), g._wlog)
    ck('B3b 留一条"局面被别的方式推进"诊断',
       any('epoch' in m and '推进' in m for _t, m in DIAG), DIAG)
    ck('B3c 不置止损(标记只对注入时那个 epoch 有效)',
       getattr(g, '_meld_failed_epoch', None) is None)

    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7)
    g._verify_meld_landed('hu', '荣和', lambda: None, None, 7, 0)
    ck('B4 kind!=meld ⇒ 不报错不置标记',
       not g._wlog and getattr(g, '_meld_failed_epoch', None) is None,
       (g._wlog, getattr(g, '_meld_failed_epoch', None)))

    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7)
    g._verify_meld_landed('meld', '碰', lambda: None, 2, 7, None)
    ck('B5 n_melds=None(老调用方) ⇒ 不报错不置标记(向后兼容)',
       not g._wlog and getattr(g, '_meld_failed_epoch', None) is None,
       (g._wlog, getattr(g, '_meld_failed_epoch', None)))

    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7)
    g._verify_meld_landed('meld', '碰', lambda: None, 2, 7, -1)
    ck('B7 n_melds=-1(注入前就没取到) ⇒ 跳过(不猜)',
       not g._wlog and not DIAG, (g._wlog, DIAG))

    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7)
    g.turn_manager = FakeTM(boom=True)     # 必须真抛异常才走到 cur<0
    g._verify_meld_landed('meld', '碰', lambda: None, 2, 7, 0)
    ck('B6 cur<0(核对时取不到副露数) ⇒ 跳过(不猜)',
       not g._wlog and not DIAG, (g._wlog, DIAG))

    print('== C. 重试护栏:每 epoch 最多一次 ==')
    g = _mk(GUI, melds=0, epoch=7)
    n = [0]

    def _retry():
        n[0] += 1
    g._verify_meld_landed('meld', '碰', _retry, 2, 7, 0)
    ck('C1 第一次未落地 ⇒ 重试一次', n[0] == 1, n)
    g._verify_meld_landed('meld', '碰', _retry, 2, 7, 0)
    ck('C2 同一 epoch 第二次未落地 ⇒ 不再重发(封顶)', n[0] == 1, n)
    g._auto_epoch = 8
    g._verify_meld_landed('meld', '碰', _retry, 2, 8, 0)
    ck('C3 换 epoch ⇒ 重新允许重试', n[0] == 2, n)

    print('== D. 重试成功后撤掉止损 ==')
    g = _mk(GUI, melds=0, epoch=7)
    g._meld_failed_epoch = 7
    g._meld_land_retry_epoch = 7
    g.player_melds[0].append(['1m', '1m', '1m'])       # 副露终于 +1
    g._verify_meld_landed('meld', '碰', lambda: None, 2, 7, 0)
    ck('D1 落地后撤出牌止损', getattr(g, '_meld_failed_epoch', None) is None,
       getattr(g, '_meld_failed_epoch', None))
    ck('D2 落地后撤重试计数', getattr(g, '_meld_land_retry_epoch', None) is None)

    print('== E. _retry_meld 补排落地核对 ==')
    DIAG.clear()
    g = _mk(GUI, melds=0, epoch=7)
    g._retry_meld(2, '碰', 0, n_melds=0, epoch=7)
    ck('E1 重试真的发了(带同一个 index)', g.majsoul_interceptor.calls == [(2, 0)],
       g.majsoul_interceptor.calls)
    ck('E2 重试后排了一次落地核对', len(g.root.jobs) == 1, g.root.jobs)
    g.root.run_all()
    ck('E3 核对首轮走宽限(不立即判"未落地" —— r56.97)',
       any('暂不置止损标记' in m for _t, m in DIAG)
       and not any('复查确认' in m for _t, m in DIAG), DIAG)
    g.root.run_all()
    ck('E3b 2500ms 复查后才判"未落地(复查确认)"',
       any('复查确认' in m for _t, m in DIAG), DIAG)
    g2 = _mk(GUI, melds=0, epoch=7)
    g2._retry_meld(2, '碰', 0)
    ck('E4 老调用方不传 n_melds ⇒ 不排核对(向后兼容)',
       len(g2.root.jobs) == 0, g2.root.jobs)

    print('== F. 出牌止损闸门(_maybe_auto_play) ==')
    g = _mk(GUI, melds=0, hand=14, epoch=7)
    g._meld_failed_epoch = 7
    fired = []
    g._fire_auto_play = lambda *a, **k: fired.append(1)
    g._maybe_auto_play('1条')
    ck('F1 本 epoch 副露没生效 ⇒ 不排程出牌', not fired, fired)
    ck('F2 留一句人能看懂的理由',
       any('副露' in m and '重建' in m for m in g._wlog), g._wlog)
    ck('F2b 没走到闸门之后的 play_check 埋点',
       not any(k == 'play_check' for k, _m in g._throttled), g._throttled)
    # 换 epoch(或 syncGame 重建)后自动放开
    g._auto_epoch = 8
    g._maybe_auto_play('1条')
    ck('F3 换 epoch ⇒ 越过止损闸门(出现 play_check 埋点)',
       any(k == 'play_check' for k, _m in g._throttled), g._throttled)

    print('== G. 源码级断言(防回归改坏) ==')
    import io
    src = io.open(path, encoding='utf-8').read()
    seg = src[src.find('def _verify_auto_op'):src.find('def _op_reject_for')]
    ck('G1 无拒绝时不再直接 return,而是核对落地',
       'if not rej:' in seg and '_verify_meld_landed' in seg.split('if not rej:')[1][:120],
       seg[:120].replace('\n', ' '))
    ck('G2 硬判据是我方副露组数(不是猜时间)',
       'player_melds' in src[src.find('def _my_meld_count'):
                            src.find('def _verify_auto_op')])
    ck('G3 副露没生效时必须可见(工作日志 + 诊断双写)',
       '没生效' in seg and '静默丢弃' in seg)
    i = src.find('_meld_failed_epoch = getattr')
    gate = src[i:i + 1500]
    ck('G4 止损标记按 epoch 存(换局自动失效,不需手动清理)',
       '_meld_failed_epoch = getattr(self' in gate)
    ck('G5 重试护栏按 epoch 封顶(不是 seq 幂等键)',
       '_meld_land_retry_epoch' in gate
       and 'self._auto_meld_retry_key =' not in gate)
    inj = src.find('_n_melds_before = self._my_meld_count()')
    send = src.find('seq = ic.request_input_chi_peng_gang(op_type, index=_sel_idx)')
    ck('G6 注入前就采副露数(不是注入后猜)', 0 < inj < send, (inj, send))
    ck('G7 注入点把副露数传给校验(闭环)',
       'n_melds=self._my_meld_count()' in src or 'n_melds=_n_melds_before' in src)
    return P, F


if __name__ == '__main__':
    _p = sys.argv[1] if len(sys.argv) > 1 else SRC
    _pp, _ff = run(_p)
    print('结果: PASS=%d FAIL=%d' % (_pp, _ff))
    sys.exit(0 if _ff == 0 else 1)
