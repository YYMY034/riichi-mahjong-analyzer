# -*- coding: utf-8 -*-
"""r56.70 行为探针:读牌区待牌预测表落盘([WAIT] 埋点)。

被测真身(不是复制逻辑):
  · `_refresh_opponent_read_display`(加了 _log_wait_table_diag 调用)
  · `_log_wait_table_diag`(内容变化 + 3 秒节流的落盘闸门)
做法:假实例 + 直接调真方法(与 r56.68 探针同法)。

探针隔离铁律:导入源码后**立刻**把 auto_diag 换成捕获器,防止污染实盘
logs/auto_debug_*.log。
"""
import importlib.util
import os
import sys
import time

SRC = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py'
P = F = 0


def ck(name, cond):
    global P, F
    if cond:
        P += 1
        print('  PASS', name)
    else:
        F += 1
        print('  FAIL', name)


def _load(path):
    sys.path.insert(0, os.path.dirname(os.path.abspath(path)))   # 依赖同目录模块
    spec = importlib.util.spec_from_file_location('probe_mod_%d' % time.time_ns(),
                                                  path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class Overlay:
    def __init__(self):
        self.texts = []

    def update_read_text(self, t):
        self.texts.append(t)


class Boom:
    def update_read_text(self, t):
        raise RuntimeError('overlay boom')


def run(path):
    global P, F
    P = F = 0
    CUR = _load(path)
    msgs = []
    CUR.auto_diag = lambda msg, tag='AUTO': msgs.append((tag, msg))
    GUI = CUR.CompleteMahjongRecordEnhancedGUI
    g = GUI.__new__(GUI)
    wlog = []
    g._update_work_log = lambda m: wlog.append(m)
    ov = Overlay()
    g.mini_overlay = ov
    cur = {'t': '下家[已立直]要: 5筒17%·8筒9%'}
    g._opponent_wait_ranking_text = lambda *a, **k: cur['t']

    # B1 内容变化 → 落盘一条 [WAIT],带预测内容
    g._refresh_opponent_read_display()
    ck('B1 预测表变化即落盘 [WAIT](带具体牌与概率)',
       len(msgs) == 1 and msgs[0][0] == 'WAIT' and '5筒17%' in msgs[0][1])
    ck('B1b 浮窗仍拿到同一份文本', ov.texts and ov.texts[-1] == cur['t'])

    # B2 同一内容重复 → 不重复落盘
    g._refresh_opponent_read_display()
    ck('B2 同一内容重复出现不重复落盘', len(msgs) == 1)

    # B3 内容变化且距上次 >=3 秒 → 落盘
    g._wait_diag_last_ts = time.time() - 10.0
    cur['t'] = '对家要: 3m'
    g._refresh_opponent_read_display()
    ck('B3 内容变化且过 3 秒后落盘', len(msgs) == 2 and '3m' in msgs[1][1])

    # B4 3 秒内第二次不同内容 → 节流(不落盘)
    cur['t'] = '上家要: 7p'
    g._refresh_opponent_read_display()
    ck('B4 3 秒内再次变化被节流(不落盘)', len(msgs) == 2)

    # B5 从非空变空 → 落盘 (预测表为空)(让审计知道预测何时结束)
    g._wait_diag_last_ts = time.time() - 10.0
    cur['t'] = ''
    g._refresh_opponent_read_display()
    ck('B5 预测表从非空变空 → 落盘 (预测表为空)',
       len(msgs) == 3 and '预测表为空' in msgs[2][1])

    # B6 连续空 → 不重复落盘
    g._wait_diag_last_ts = time.time() - 10.0
    g._refresh_opponent_read_display()
    ck('B6 连续空不重复落盘', len(msgs) == 3)

    # B7 浮窗刷新抛异常 → 被吞掉、写工作日志,绝不冒泡
    g.mini_overlay = Boom()
    cur['t'] = '对家要: 9p'
    g._wait_diag_last_ts = time.time() - 10.0
    try:
        g._refresh_opponent_read_display()
        ok = True
    except Exception as e:
        ok = False
        print('    异常冒泡:', e)
    ck('B7 浮窗刷新异常被吞(读牌失败不影响主流程)', ok)
    ck('B7b 异常进工作日志(不是静默 return)', any('读牌区刷新失败' in m
                                              for m in wlog))

    # B8 读牌文本函数自身抛异常 → 同样不冒泡
    g.mini_overlay = Overlay()

    def _boom(*a, **k):
        raise RuntimeError('rank boom')

    g._opponent_wait_ranking_text = _boom
    try:
        g._refresh_opponent_read_display()
        ok = True
    except Exception as e:
        ok = False
        print('    异常冒泡:', e)
    ck('B8 待牌表计算异常被吞', ok)

    # C 源码锚
    src = open(path, encoding='utf-8').read()
    a = src.find('def _log_wait_table_diag')
    ck('C1 源码含 _log_wait_table_diag 定义', a > 0)
    ck('C2 落盘用 tag=WAIT', "tag='WAIT'" in src)
    ck('C3 节流常量 3.0 存在', '< 3.0:' in src[a:a + 1400])
    b = src.find('def _refresh_opponent_read_display')
    seg = src[b:b + 1200]
    ck('C4 刷新函数里在 update_read_text 之后调用埋点',
       seg.find('update_read_text') < seg.find('_log_wait_table_diag(_wt)') > 0
       if '_log_wait_table_diag(_wt)' in seg else False)
    ck('C5 埋点用同一份 _wt(不二次计算,防两处口径漂移)',
       '_wt = self._opponent_wait_ranking_text()' in seg
       and 'update_read_text(_wt)' in seg)
    return P, F


if __name__ == '__main__':
    p, f = run(SRC)
    print('结果: PASS=%d FAIL=%d' % (p, f))
    sys.exit(0 if f == 0 else 1)