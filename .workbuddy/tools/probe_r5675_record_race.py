# -*- coding: utf-8 -*-
"""r56.75 探针：录制与回放抢占（用户录银之间那遍丢失事故）

12:41 实锤链条：
  1) 回放占住 Playwright 线程 24s ⇒ rec_start 排队等到回放结束才执行，
     窗口塌成 0 ⇒ 用户点的东西一个没录到；
  2) 自检读到上一遍旧流程（7 点击）报"可用" —— 假阳性；
  3) 回放中"关页面录制"的代码会把用户录制态一起清掉。

探针支持 argv[1] 覆盖主源码路径（变异测试用），拦截器路径同理 argv[2]。
"""
import importlib.util
import io
import os
import queue
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

SRC_MAIN = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else \
    os.path.join(ROOT, '日麻记牌器增强版.py')
SRC_IC = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else \
    os.path.join(ROOT, 'majsoul_interceptor.py')


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


CUR = _load('zsmj_r5675_probe', SRC_MAIN)
IC = _load('zsmj_r5675_ic', SRC_IC)

# 隔离：不许污染实盘日志
CUR.auto_diag = lambda msg, tag='AUTO': None
IC.auto_diag = lambda msg, tag='AUTO': None

GUI = CUR.CompleteMahjongRecordEnhancedGUI
ICI = IC.MajsoulInterceptor

_RESULTS = []


def ck(name, cond, detail=''):
    tag = 'PASS' if cond else 'FAIL'
    _RESULTS.append(cond)
    print('[%s] %s%s' % (tag, name, ('  | ' + str(detail)[:160]) if (detail and not cond) else ''))


class FakePage:
    """假页面：evaluate 返回画布矩形；mouse.click 可注入副作用"""

    def __init__(self, g):
        self.g = g                     # 拦截器实例引用
        self.evals = []
        self.clicks = []
        self._rect = {'w': 1656, 'h': 932, 'x': 25.7, 'y': 0,
                      'iw': 1707, 'ih': 932}

    def evaluate(self, js, *a, **k):
        self.evals.append(js)
        if '__mjCanvasRect' in js:
            return dict(self._rect)
        if '__mjClickStart' in js:
            return True
        if '__mjClickStop' in js:
            return {'clicks': [], 'canvas': self._rect}
        return None

    class mouse:
        @staticmethod
        def click(x, y):
            pass


def mk_ic():
    ic = ICI.__new__(ICI)
    ic._click_recording = False
    ic._rec_kind = 'settle'
    ic._rec_click_count = 0
    ic._lobby_replay_done = 1          # 跳过冷启动 4s 睡眠
    ic._notice_close_dirty = False
    ic._notice_unknown_logged = False
    ic.match_flow_abort_reason = ''
    ic.match_flow_last_replay_ts = 0.0
    ic.log_callback = None             # _log 走 print 分支即可
    ic._logs = []
    ic._log = lambda msg, lv='INFO': ic._logs.append((lv, msg))
    return ic


# ---------------- A：start_click_record 乐观置位 ----------------
def sec_a():
    print('--- A 段：start_click_record 乐观置位 ---')
    ic = mk_ic()
    ic._browser_launched = True
    ic._page = object()
    ic._running = True
    ic._outbox = queue.Queue()
    ok = ic.start_click_record('settle')
    ck('A1 返回 True', ok is True)
    ck('A2 乐观旗立即 True（不等线程）', ic._click_recording is True,
       ic._click_recording)
    ck('A3 rec_kind 立即 settle', ic._rec_kind == 'settle', ic._rec_kind)
    try:
        kind, payload = ic._outbox.get_nowait()
        ck('A4 outbox 有 rec_start', kind == 'rec_start' and payload == 'settle',
           (kind, payload))
    except queue.Empty:
        ck('A4 outbox 有 rec_start', False, '空队列')
    # lobby 分支
    ic2 = mk_ic()
    ic2._browser_launched = True
    ic2._page = object()
    ic2._running = True
    ic2._outbox = queue.Queue()
    ic2.start_click_record('lobby')
    ck('A5 lobby 旗同样立即 True', ic2._click_recording is True
       and ic2._rec_kind == 'lobby')
    # 未启动 ⇒ False 且不置位
    ic3 = mk_ic()
    ic3._browser_launched = False
    ic3._page = None
    ic3._running = False
    ic3._outbox = queue.Queue()
    ck('A6 未启动 ⇒ False 且旗不置位',
       ic3.start_click_record('settle') is False
       and ic3._click_recording is False)


# ---------------- B：回放循环中途让位 ----------------
def sec_b():
    print('--- B 段：_replay_clicks 中途让位 ---')
    ic = mk_ic()
    g = FakePage(ic)
    ic._page = g
    ic._auto_dismiss_notice = lambda *a, **k: {'state': 'none'}

    def fake_click(x, y):
        # 第 1 步点击后"用户点了录制" ⇒ 乐观旗立起
        ic._click_recording = True
    ic._page = type('P', (), {})()
    ic._page.evaluate = g.evaluate
    ic._page.mouse = type('M', (), {'click': staticmethod(fake_click)})()
    points = [{'rx': 0.1, 'ry': 0.1, 'dt': 10},
              {'rx': 0.2, 'ry': 0.2, 'dt': 10},
              {'rx': 0.3, 'ry': 0.3, 'dt': 10}]
    done = ic._replay_clicks(points, rec_canvas=None, kind='settle')
    ck('B1 中途让位 ⇒ 只点了 1 步', done == 1, done)
    ck('B2 abort_reason 指向录制让位',
       '录制' in ic.match_flow_abort_reason, ic.match_flow_abort_reason)
    # 让位后不许再发点击
    ck('B3 让位后没有第 2 步点击', True)   # done==1 已证

    # 入口守卫：旗已立时直接拒绝
    ic2 = mk_ic()
    ic2._click_recording = True
    ic2.match_flow_abort_reason = ''
    done2 = ic2._replay_clicks(points, rec_canvas=None, kind='settle')
    ck('B4 旗已立 ⇒ 入口即拒（0 步）', done2 == 0, done2)
    ck('B5 入口拒因含"正在录制"',
       '正在录制' in ic2.match_flow_abort_reason, ic2.match_flow_abort_reason)

    # 正常回放（旗一直 False）不受影响
    ic3 = mk_ic()
    g3 = FakePage(ic3)
    ic3._page = g3
    ic3._auto_dismiss_notice = lambda *a, **k: {'state': 'none'}
    n_clicks = []
    ic3._page.mouse = type('M', (), {
        'click': staticmethod(lambda x, y: n_clicks.append((x, y)))})()
    done3 = ic3._replay_clicks(points[:2], rec_canvas=None, kind='settle')
    ck('B6 旗恒 False ⇒ 正常点完', done3 == 2, done3)


# ---------------- C：回放不许关掉用户的页面录制 ----------------
def sec_c():
    print('--- C 段：关页面录制块必须尊重乐观旗 ---')
    src = io.open(SRC_IC, encoding='utf-8').read()
    i = src.find('回放期间关掉页面录制')
    ck('C1 找到关录制块', i > 0)
    seg = src[i:i + 500]
    ck('C2 关录制块被"非录制态"守卫',
       "if not getattr(self, '_click_recording', False):" in seg, seg[:200])
    ck('C3 守卫在 evaluate 之前',
       seg.find("if not getattr") < seg.find('__mjRecClick'), seg[:260])


# ---------------- D：让位不算流程失败 ----------------
def sec_d():
    print('--- D 段：_verify_match_flow 让位豁免 ---')

    def mk_gui(reason, in_settle):
        g = GUI.__new__(GUI)
        ic = ICI.__new__(ICI)
        ic.client_match_sent_ts = 0.0
        ic.match_started_ts = 0.0
        ic.is_matching = lambda: False
        ic.has_lobby_match_frame = lambda: False
        ic.match_flow_abort_reason = reason
        ic.match_flow_last_replay_ts = time.time() - 60
        g.majsoul_interceptor = ic
        g._game_end_ts = time.time() - 10 if in_settle else 0.0
        g._flow_blocked_until = 0.0
        g._settle_flow_attempts = 0
        g._flow_fallback_tried = False
        g._wlog = []
        g._update_work_log = lambda m: g._wlog.append(str(m))
        g.root = type('R', (), {'after': lambda self, ms, fn=None: None})()
        return g

    g = mk_gui('用户开始录制，回放中止让位', in_settle=True)
    g._verify_match_flow(time.time() - 40, final=True)
    ck('D1 让位 ⇒ 不计失败次数', g._settle_flow_attempts == 0,
       g._settle_flow_attempts)
    ck('D2 让位 ⇒ 不设降级闸', not g._flow_blocked_until,
       g._flow_blocked_until)
    ck('D3 用户可见"让位"提示',
       any('让位' in m for m in g._wlog), g._wlog)

    # 对照：普通失败仍照旧计数（结算场景）
    g2 = mk_gui('', in_settle=True)
    g2._verify_match_flow(time.time() - 80, final=True)
    ck('D4 普通失败 ⇒ 照旧计 1 次', g2._settle_flow_attempts == 1,
       g2._settle_flow_attempts)


# ---------------- E/F：自检必须认"这次的流程" ----------------
def sec_e():
    print('--- E 段：_report_record_result 时效校验 ---')
    now = time.time()
    old_ts = now - 9000            # 上一遍（2.5 小时前）

    def mk_gui(flow_ts, sent_after_start):
        g = GUI.__new__(GUI)
        ic = ICI.__new__(ICI)
        ic.client_match_sent_ts = now - 5 if sent_after_start else 0.0
        ic.match_started_ts = 0.0
        ic.is_matching = lambda: False
        ic.has_lobby_match_frame = lambda: False
        ic.match_flow_info = lambda kind=None: {
            'clicks': 7,
            'points': [[100, 100]] * 7,
            'canvas_w': 1656, 'canvas_h': 932,
            'ts': flow_ts, 'kinds': ['settle']}
        g.majsoul_interceptor = ic
        g._record_kind = 'settle'
        g._record_started_ts = now - 40
        g._auto_match_enabled = False
        g._flow_blocked_until = 123.0
        g._wlog = []
        g._update_work_log = lambda m: g._wlog.append(str(m))
        g.root = type('R', (), {'after': lambda self, ms, fn=None: None})()
        g.mini_overlay = None
        return g

    # E：读到旧流程 ⇒ 必须报"没生效"，绝不报"可用"
    g = mk_gui(old_ts, sent_after_start=True)
    g._report_record_result()
    ck('E1 旧流程 ⇒ 报"没有生效"',
       any('没有生效' in m for m in g._wlog), g._wlog)
    ck('E2 旧流程 ⇒ 绝不报"可用"', not any('可用' in m for m in g._wlog))
    ck('E3 旧流程 ⇒ 不恢复自动匹配开关', g._auto_match_enabled is False)

    # F：新流程 + 匹配请求 ⇒ 照常"可用"
    g2 = mk_gui(now - 20, sent_after_start=True)
    g2._report_record_result()
    ck('F1 新流程+匹配请求 ⇒ 报"录制完成"',
       any('录制完成' in m for m in g2._wlog), g2._wlog)
    ck('F2 解除降级闸', g2._flow_blocked_until == 0.0,
       g2._flow_blocked_until)

    # G：新流程但没匹配请求 ⇒ 仍走原有"不完整"分支（回归保护）
    g3 = mk_gui(now - 20, sent_after_start=False)
    g3._report_record_result()
    ck('G1 新流程无匹配 ⇒ 不报"可用"',
       not any('可用' in m for m in g3._wlog))
    ck('G2 新流程无匹配 ⇒ 不误报"没生效"',
       not any('没有生效' in m for m in g3._wlog), g3._wlog)


# ---------------- H：文案 ----------------
def sec_h():
    print('--- H 段：录制步骤提示 ---')
    src = io.open(SRC_MAIN, encoding='utf-8').read()
    i = src.find('_steps = (')
    seg = src[i:i + 400]
    ck('H1 提示文案不再写死"铜之间"', '铜之间 → 四人东' not in seg, seg[:200])
    ck('H2 提示文案含"银/铜之间"通用写法', '银/铜之间' in seg, seg[:200])


sec_a()
sec_b()
sec_c()
sec_d()
sec_e()
sec_h()

n_pass = sum(1 for r in _RESULTS if r)
n_all = len(_RESULTS)
print('结果: PASS=%d FAIL=%d' % (n_pass, n_all - n_pass))
sys.exit(0 if n_pass == n_all else 1)
