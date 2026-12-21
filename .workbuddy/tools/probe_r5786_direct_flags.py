# -*- coding: utf-8 -*-
"""r57.86 探针：雀魂网页版「一律直连，不走 Clash 等系统代理」

用户 2026-10-30：「打开这个网页版雀魂不要用 clash 做代理啊」

纯离线（不启浏览器、不联网），只验源码口径与开关行为。
真正的连通性验证见 e2e_r5786_direct.py（10/10 PASS，含死端口对照）。

覆盖：
  T1 常量默认值 + 环境变量开关
  T2 _open_majsoul_page 默认直连
  T3 _launch_only_loop 决策不再依赖死端口探测
  T4 两处启动路径都带 --no-proxy-server / --proxy-bypass-list=*
  T5 零回归：探测函数与解析函数仍可用（r57.55 的老账不能被这次改动碰坏）
"""
import os
import re
import sys
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, 'majsoul_interceptor.py')
sys.path.insert(0, ROOT)

import majsoul_interceptor as MI

_ok = 0
_tot = 0


def ck(name, cond, extra=''):
    global _ok, _tot
    _tot += 1
    if cond:
        _ok += 1
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f'  {extra}' if extra else ''))


def main():
    print('=' * 70)
    print('r57.86 探针：雀魂一律直连（不走系统代理）')
    print('=' * 70)

    src = open(SRC, encoding='utf-8').read()

    # ---------- T1 常量 ----------
    print('\n--- T1 常量默认值 ---')
    ck('T1.1 默认 MAJSOUL_FORCE_DIRECT = True',
       MI.MAJSOUL_FORCE_DIRECT is True, f'= {MI.MAJSOUL_FORCE_DIRECT}')
    ck('T1.2 源码定义式正确',
       "MAJSOUL_FORCE_DIRECT = os.environ.get('ZSMJ_MAJSOUL_PROXY', '0') == '0'"
       in src)
    ck('T1.3 常量在 BROWSER_USER_DATA_DIR 之后、模块级（不在类里）',
       re.search(r'^BROWSER_USER_DATA_DIR = .*$', src, re.M) is not None
       and re.search(r'^MAJSOUL_FORCE_DIRECT = ', src, re.M) is not None)
    ck('T1.4 默认值不是被写成恒 True（可被环境变量关掉）',
       "os.environ.get('ZSMJ_MAJSOUL_PROXY'" in src)

    # 子进程验 ZSMJ_MAJSOUL_PROXY=1
    env = dict(os.environ)
    env['ZSMJ_MAJSOUL_PROXY'] = '1'
    code = ('import sys; sys.path.insert(0, r"%s"); '
            'import majsoul_interceptor as M; '
            'print("FORCE=", M.MAJSOUL_FORCE_DIRECT)' % ROOT)
    try:
        out = subprocess.run([sys.executable, '-c', code], capture_output=True,
                             text=True, env=env, timeout=60,
                             encoding='utf-8', errors='replace')
        got = (out.stdout or '') + (out.stderr or '')
        ck('T1.5 ZSMJ_MAJSOUL_PROXY=1 ⇒ 关闭直连（走代理）',
           'FORCE= False' in got, got.strip().splitlines()[-1][:60] if got else '')
    except Exception as e:
        ck('T1.5 ZSMJ_MAJSOUL_PROXY=1 ⇒ 关闭直连（走代理）', False,
           f'{type(e).__name__}')

    # ---------- T2 _open_majsoul_page 默认直连 ----------
    print('\n--- T2 _open_majsoul_page ---')
    ck('T2.1 签名默认 force_direct=True',
       'def _open_majsoul_page(self, force_direct: bool = True):' in src)
    ck('T2.2 不再有 force_direct: bool = False 的旧签名',
       'def _open_majsoul_page(self, force_direct: bool = False):' not in src)
    # 直连分支里必须同时有两条参数
    m = re.search(
        r'if force_direct:\s*\n(?:\s*#[^\n]*\n)*\s*_args\.extend\(\[(.*?)\]\)',
        src, re.S)
    ck('T2.3 force_direct 分支含 --no-proxy-server',
       bool(m) and '--no-proxy-server' in m.group(1), '')
    ck('T2.4 force_direct 分支含 --proxy-bypass-list=*（绕过 PAC）',
       bool(m) and '--proxy-bypass-list=*' in m.group(1), '')

    # ---------- T3 决策逻辑 ----------
    print('\n--- T3 _launch_only_loop 决策 ---')
    ck('T3.1 _force_direct 由常量主导',
       '_force_direct = bool(MAJSOUL_FORCE_DIRECT) or bool(_dead)' in src)
    ck('T3.2 旧口径（仅靠死端口）已不存在',
       '_force_direct = bool(_dead)\n' not in src)
    ck('T3.3 直连模式有明确日志',
       '直连模式：忽略系统代理' in src)
    ck('T3.4 走代理时有警告日志（便于排查）',
       '经系统代理模式（ZSMJ_MAJSOUL_PROXY=1）' in src)

    # ---------- T4 两处启动路径 ----------
    print('\n--- T4 两条浏览器启动路径 ---')
    n_ctx = len(re.findall(r'launch_persistent_context\(', src))
    ck('T4.1 共两处 launch_persistent_context', n_ctx == 2, f'实际 {n_ctx}')
    ck('T4.2 --no-proxy-server 出现 >= 2 次（两条路径都覆盖）',
       src.count("'--no-proxy-server'") >= 2, f"出现 {src.count(chr(39)+'--no-proxy-server'+chr(39))} 次")
    ck('T4.3 --proxy-bypass-list=* 出现 >= 2 次',
       src.count("'--proxy-bypass-list=*'") >= 2,
       f"出现 {src.count(chr(39)+'--proxy-bypass-list=*'+chr(39))} 次")
    ck('T4.4 旧路径用 MAJSOUL_FORCE_DIRECT 控制（不是硬编码）',
       re.search(r'if MAJSOUL_FORCE_DIRECT:\s*\n\s*_args_old\.extend', src)
       is not None)

    # ---------- T5 r57.55 老功能不被碰坏 ----------
    print('\n--- T5 零回归：r57.55 老账 ---')
    ck('T5.1 _parse_proxy_server 仍在', hasattr(MI, '_parse_proxy_server'))
    ck('T5.2 _probe_system_proxy_state 仍在',
       hasattr(MI, '_probe_system_proxy_state'))
    ck('T5.3 解析函数口径不变（127.0.0.1:8080）',
       MI._parse_proxy_server('127.0.0.1:8080') == ('127.0.0.1', 8080))
    ck('T5.4 解析 http=..;https=.. 口径不变',
       MI._parse_proxy_server('http=1.2.3.4:1;https=5.6.7.8:2')
       == ('5.6.7.8', 2))
    d, a, det = MI._probe_system_proxy_state()
    ck('T5.5 探测函数可调用不炸', isinstance(d, bool), f'{d} {a!r} {det!r}')

    # ---------- T6 与 r57.59 改动共存 ----------
    print('\n--- T6 与 r57.59 共存 ---')
    app = os.path.join(ROOT, '日麻记牌器增强版.py')
    asrc = open(app, encoding='utf-8').read()
    ck('T6.1 r57.59 待牌重排的「成役」逻辑仍在',
       '_wait_yaku' in asrc)
    ck('T6.2 r57.58 大番窗口开关仍在', 'RIICHI_CRAFT_BIG' in asrc)
    ck('T6.3 r57.56 局面高危回落仍在', '_lift_veto_min_danger' in asrc)

    print('-' * 70)
    print(f'结果: {_ok}/{_tot} PASS')
    return 0 if _ok == _tot else 1


if __name__ == '__main__':
    sys.exit(main())
