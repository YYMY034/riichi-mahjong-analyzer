# -*- coding: utf-8 -*-
"""r57.55 探针：系统代理死端口探测 + 强制直连

背景（2026-10-29 10:03 实盘故障）：
  Clash Verge 的混合端口从 8080 换到 7897，但 Windows 注册表里的
  ProxyServer 仍写着 127.0.0.1:8080（该端口无人监听）。Playwright 的
  Chromium 默认继承系统代理 ⇒ 所有请求 ERR_PROXY_CONNECTION_FAILED
  ⇒ 页面加载不出来 ⇒ 程序报「页面里找不到雀魂画布」/「没有拦截器」。

本探针验证：
  T1 _parse_proxy_server 解析（7 项）
  T2 _probe_system_proxy_state 判定（6 项，mock winreg/socket）
  T3 本机真实环境探测（2 项）
  T4 源码在位（8 项）
  T5 零回归：默认不走直连（3 项）

用法: python .workbuddy/tools/probe_r5755_proxy_direct.py
"""
import os
import sys
import socket
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import majsoul_interceptor as MI

PASS = 0
FAIL = 0
FAILS = []


def ck(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        FAILS.append(f"{name} {detail}")
        print(f"  ❌ {name}  {detail}")


def sec(t):
    print(f"\n{'=' * 68}\n{t}\n{'=' * 68}")


# ---------------------------------------------------------------- T1
def t1():
    sec("T1 _parse_proxy_server 解析")
    P = MI._parse_proxy_server
    ck("T1.1 裸 host:port", P('127.0.0.1:8080') == ('127.0.0.1', 8080), repr(P('127.0.0.1:8080')))
    ck("T1.2 按协议分列取 https",
       P('http=127.0.0.1:8080;https=127.0.0.1:7897') == ('127.0.0.1', 7897),
       repr(P('http=127.0.0.1:8080;https=127.0.0.1:7897')))
    ck("T1.3 只有 http 时退回 http",
       P('http=127.0.0.1:8080') == ('127.0.0.1', 8080),
       repr(P('http=127.0.0.1:8080')))
    ck("T1.4 带 scheme", P('http://127.0.0.1:7897') == ('127.0.0.1', 7897),
       repr(P('http://127.0.0.1:7897')))
    ck("T1.5 空串 → None", P('') is None, repr(P('')))
    ck("T1.6 无端口 → None", P('hostonly') is None, repr(P('hostonly')))
    ck("T1.7 非数字端口 → None", P('1.2.3.4:abc') is None, repr(P('1.2.3.4:abc')))
    ck("T1.8 带尾斜杠", P('http://127.0.0.1:7897/') == ('127.0.0.1', 7897),
       repr(P('http://127.0.0.1:7897/')))


# ---------------------------------------------------------------- T2
def _fake_winreg(enable, server):
    """构造一个假的 winreg 模块"""
    m = mock.MagicMock()
    m.HKEY_CURRENT_USER = 'HKCU'
    m.OpenKey = mock.MagicMock(return_value='KEY')
    m.CloseKey = mock.MagicMock()

    def _qv(key, name):
        if name == 'ProxyEnable':
            return (enable, 1)
        if name == 'ProxyServer':
            return (server, 1)
        raise OSError('not found')
    m.QueryValueEx = _qv
    return m


def t2():
    sec("T2 _probe_system_proxy_state 判定（mock）")
    probe = MI._probe_system_proxy_state

    # T2.1 ProxyEnable=0
    with mock.patch.dict(sys.modules, {'winreg': _fake_winreg(0, '127.0.0.1:8080')}):
        r = probe()
    ck("T2.1 ProxyEnable=0 ⇒ 不判死", r[0] is False and r[2] == 'proxy_disabled', repr(r))

    # T2.2 代理端口活着
    with mock.patch.dict(sys.modules, {'winreg': _fake_winreg(1, '127.0.0.1:8080')}):
        with mock.patch('socket.socket') as ms:
            ms.return_value.connect.return_value = None
            r = probe()
    ck("T2.2 端口可连 ⇒ dead=False", r[0] is False and r[2] == 'alive', repr(r))

    # T2.3 代理端口死了
    with mock.patch.dict(sys.modules, {'winreg': _fake_winreg(1, '127.0.0.1:8080')}):
        with mock.patch('socket.socket') as ms:
            ms.return_value.connect.side_effect = ConnectionRefusedError('refused')
            r = probe()
    ck("T2.3 端口拒连 ⇒ dead=True", r[0] is True and r[1] == '127.0.0.1:8080', repr(r))
    ck("T2.3b detail 带异常类型", 'ConnectionRefusedError' in r[2], r[2])

    # T2.4 超时也算死
    with mock.patch.dict(sys.modules, {'winreg': _fake_winreg(1, '127.0.0.1:8080')}):
        with mock.patch('socket.socket') as ms:
            ms.return_value.connect.side_effect = socket.timeout('timed out')
            r = probe()
    ck("T2.4 连接超时 ⇒ dead=True", r[0] is True, repr(r))

    # T2.5 注册表值不可解析
    with mock.patch.dict(sys.modules, {'winreg': _fake_winreg(1, 'garbage-no-port')}):
        r = probe()
    ck("T2.5 不可解析 ⇒ dead=False（保守）", r[0] is False and r[2] == 'unparsable', repr(r))

    # T2.6 没有 winreg 模块（非 Windows）
    with mock.patch.dict(sys.modules, {'winreg': None}):
        r = probe()
    ck("T2.6 无 winreg ⇒ unsupported 且不判死",
       r[0] is False and r[2] == 'unsupported', repr(r))


# ---------------------------------------------------------------- T3
def t3():
    sec("T3 本机真实环境探测")
    r = MI._probe_system_proxy_state()
    print(f"  实测结果: {r}")
    ck("T3.1 返回三元组", isinstance(r, tuple) and len(r) == 3, repr(r))
    ck("T3.2 第一项是 bool", isinstance(r[0], bool), type(r[0]).__name__)
    if r[0]:
        ck("T3.3 判死时地址非空", bool(r[1]), repr(r))
        ck("T3.4 判死时 detail 有内容", bool(r[2]), repr(r))
    else:
        ck("T3.3 未判死时 detail 合理", r[2] in ('alive', 'proxy_disabled', 'unparsable',
                                                'unsupported', 'regkey_unavailable'), r[2])
        ck("T3.4 未判死", True)


# ---------------------------------------------------------------- T4
def t4():
    sec("T4 源码在位")
    with open(os.path.join(ROOT, 'majsoul_interceptor.py'), encoding='utf-8') as f:
        src = f.read()

    ck("T4.1 _open_majsoul_page 已定义", 'def _open_majsoul_page(self' in src)
    ck("T4.2 有 --no-proxy-server 参数", "'--no-proxy-server'" in src)
    ck("T4.3 force_direct 才加该参数",
       'if force_direct:' in src and '_args.append(\'--no-proxy-server\')' in src)
    ck("T4.4 goto timeout 已收紧到 45s", 'timeout=45000' in src)
    ck("T4.5 _launch_error 已初始化", 'self._launch_error: Optional[str] = None' in src)
    ck("T4.6 launch_browser 等待 100 次(50s)", 'for _ in range(100):' in src)
    ck("T4.7 有代理探测函数", 'def _probe_system_proxy_state' in src)
    ck("T4.8 有解析函数", 'def _parse_proxy_server' in src)

    # _browser_launched = True 必须在 goto 之后
    i_open = src.find('def _open_majsoul_page')
    i_loop = src.find('def _launch_only_loop')
    seg = src[i_loop:i_loop + 4000]
    i_goto_call = seg.find('self._open_majsoul_page(force_direct=_force_direct)')
    i_flag = seg.find('self._browser_launched = True')
    ck("T4.9 _browser_launched=True 在 goto 之后",
       i_goto_call != -1 and i_flag != -1 and i_flag > i_goto_call,
       f'goto@{i_goto_call} flag@{i_flag}')
    ck("T4.10 _open_majsoul_page 在 _launch_only_loop 之前", 0 < i_open < i_loop,
       f'{i_open} vs {i_loop}')

    # 代理失败降级重试
    ck("T4.11 有代理失败降级重试", '_proxy_like' in seg and 'force_direct=True' in seg)
    ck("T4.12 重试前重新 start playwright",
       seg.count('sync_playwright().start()') >= 1, str(seg.count('sync_playwright().start()')))


# ---------------------------------------------------------------- T5
def t5():
    sec("T5 零回归：默认不走直连")
    import inspect
    sig = inspect.signature(MI.MajsoulInterceptor._open_majsoul_page)
    d = sig.parameters['force_direct'].default
    ck("T5.1 force_direct 默认 False", d is False, repr(d))

    with open(os.path.join(ROOT, 'majsoul_interceptor.py'), encoding='utf-8') as f:
        src = f.read()
    i_open = src.find('def _open_majsoul_page')
    i_loop = src.find('def _launch_only_loop')
    body = src[i_open:i_loop]
    # --no-proxy-server 只能在 if force_direct 分支里
    idx_cond = body.find('if force_direct:')
    idx_arg = body.find("'--no-proxy-server'")
    ck("T5.2 --no-proxy-server 位于 force_direct 分支内",
       0 < idx_cond < idx_arg, f'cond@{idx_cond} arg@{idx_arg}')
    # args 基础 4 项保持不变
    ck("T5.3 基础 args 仍是 4 项",
       "'--disable-blink-features=AutomationControlled'" in body
       and "'--no-first-run'" in body
       and "'--no-default-browser-check'" in body
       and "'--start-maximized'" in body)
    ck("T5.4 launch_persistent_context 仍在用 BROWSER_USER_DATA_DIR",
       'user_data_dir=BROWSER_USER_DATA_DIR' in body)
    ck("T5.5 headless=False 未变", 'headless=False' in body)
    ck("T5.6 no_viewport=True 未变", 'no_viewport=True' in body)


def main():
    print("r57.55 探针：系统代理死端口探测 + 强制直连")
    print(f"Python {sys.version.split()[0]}  |  模块 {MI.__file__}")
    t1()
    t2()
    t3()
    t4()
    t5()
    print(f"\n{'=' * 68}")
    print(f"结果: {PASS} 通过 / {FAIL} 失败")
    if FAILS:
        print("失败项:")
        for f in FAILS:
            print(f"  - {f}")
    print('=' * 68)
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
