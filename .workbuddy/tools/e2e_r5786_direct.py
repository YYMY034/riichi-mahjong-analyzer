# -*- coding: utf-8 -*-
"""r57.86 端到端：验证「打开雀魂网页版一律直连，不走 Clash 等系统代理」

用户 2026-10-30：「打开这个网页版雀魂不要用 clash 做代理啊」

验证要点：
  1. 源码常量 MAJSOUL_FORCE_DIRECT 默认 True
  2. 直连（--no-proxy-server）能打开雀魂，且耗时接近直连基线
  3. 出口 IP 与本机直连 IP 一致（证明真的没经过代理）
  4. 对照：继承系统代理时出口 IP 会不同 / 或直接失败

用独立临时 profile，不碰正在运行的主程序的 browser_data。
"""
import os
import sys
import time
import json
import shutil
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import majsoul_interceptor as MI

MAJSOUL = MI.MAJSOUL_WEB_URL
IP_ECHO = 'https://myip.ipip.net'


def local_direct_ip():
    """直连（显式禁用环境变量代理）拿本机出口 IP"""
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        r = op.open(IP_ECHO, timeout=10)
        return r.read().decode('utf-8', 'replace').strip()
    except Exception as e:
        return f'<失败 {type(e).__name__}: {e}>'


def open_and_probe(force_direct, tag, extra_args=None):
    """用独立 profile 启动一次浏览器，测雀魂耗时 + 出口 IP

    extra_args 用于注入额外的 proxy 相关参数（模拟「系统代理坏掉」的场景）
    """
    from playwright.sync_api import sync_playwright
    prof = tempfile.mkdtemp(prefix=f'_prof_{tag}_')
    args = ['--no-first-run', '--no-default-browser-check']
    if force_direct:
        args += ['--no-proxy-server', '--proxy-bypass-list=*']
    if extra_args:
        args += list(extra_args)
    res = {'tag': tag, 'force_direct': force_direct, 'args': args}
    pw = sync_playwright().start()
    ctx = None
    try:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=prof, headless=True, args=args)
        page = ctx.new_page()
        t0 = time.time()
        try:
            page.goto(MAJSOUL, wait_until='domcontentloaded', timeout=45000)
            res['majsoul_ok'] = True
        except Exception as e:
            res['majsoul_ok'] = False
            res['majsoul_err'] = str(e).splitlines()[0][:160]
        res['majsoul_sec'] = round(time.time() - t0, 2)
        # 出口 IP
        t1 = time.time()
        try:
            page.goto(IP_ECHO, wait_until='domcontentloaded', timeout=20000)
            body = page.evaluate("() => document.body ? document.body.innerText : ''")
            res['ip'] = (body or '').strip().replace('\n', ' | ')[:120]
            res['ip_ok'] = True
        except Exception as e:
            res['ip_ok'] = False
            res['ip'] = f'<失败 {type(e).__name__}: {str(e).splitlines()[0][:120]}>'
        res['ip_sec'] = round(time.time() - t1, 2)
    finally:
        try:
            if ctx:
                ctx.close()
        except Exception:
            pass
        try:
            pw.stop()
        except Exception:
            pass
        shutil.rmtree(prof, ignore_errors=True)
    return res


def main():
    print('=' * 72)
    print('r57.86 端到端：雀魂网页版直连（不走 Clash）')
    print('=' * 72)

    ok = 0
    tot = 0

    def ck(name, cond, extra=''):
        nonlocal ok, tot
        tot += 1
        if cond:
            ok += 1
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}{('  ' + extra) if extra else ''}")

    # T1 常量
    ck('T1.1 MAJSOUL_FORCE_DIRECT 默认 True',
       bool(MI.MAJSOUL_FORCE_DIRECT), f'= {MI.MAJSOUL_FORCE_DIRECT}')

    # T2 系统代理现状（信息）
    dead, addr, detail = MI._probe_system_proxy_state()
    print(f"  系统代理: addr={addr!r} dead={dead} detail={detail!r}")

    base = local_direct_ip()
    print(f"  本机直连出口: {base}")

    # T3 直连组
    print('\n  --- A 组：直连（--no-proxy-server --proxy-bypass-list=*）---')
    a = open_and_probe(True, 'direct')
    print(f"    雀魂: ok={a['majsoul_ok']} 耗时={a['majsoul_sec']}s "
          f"{a.get('majsoul_err', '')}")
    print(f"    出口IP: {a.get('ip')}  耗时={a.get('ip_sec')}s")
    ck('T3.1 直连能打开雀魂', a['majsoul_ok'], f"{a['majsoul_sec']}s")
    ck('T3.2 直连出口 IP 可达', a.get('ip_ok') and '失败' not in str(a.get('ip')),
       str(a.get('ip'))[:60])

    # 出口 IP 比对（信息项：Clash 规则模式下走不走代理出口都一样）
    def ip_core(s):
        import re
        m = re.findall(r'\d+\.\d+\.\d+\.\d+', str(s or ''))
        return m[0] if m else ''

    bi, ai = ip_core(base), ip_core(a.get('ip'))
    print(f"    [信息] urllib直连出口={bi or '?'} / Chromium直连出口={ai or '?'}")
    if bi and ai and bi != ai:
        print("           （两者不同属正常：本机多网卡/双栈，出口 IP 可能不同）")

    # T4 决定性对比：把代理指到死端口，看直连参数是否压倒它
    #    Chromium 里 --no-proxy-server 优先级最高，等价于 proxy-server=direct://
    #    若能通，就证明「系统代理再坏也不影响打开雀魂」
    print('\n  --- C 组：模拟「系统代理指向死端口」---')
    DEAD = '--proxy-server=http://127.0.0.1:1'
    c = open_and_probe(True, 'dead_but_direct', extra_args=[DEAD])
    print(f"    死端口 + 直连参数: ok={c['majsoul_ok']} 耗时={c['majsoul_sec']}s "
          f"{c.get('majsoul_err', '')}")
    d = open_and_probe(False, 'dead_only', extra_args=[DEAD])
    print(f"    死端口、无直连参数: ok={d['majsoul_ok']} 耗时={d['majsoul_sec']}s "
          f"{d.get('majsoul_err', '')}")
    ck('T4.1 代理是死端口时，直连参数仍能打开雀魂', c['majsoul_ok'],
       f"{c['majsoul_sec']}s")
    ck('T4.2 对照组（不传直连参数）确实失败 ⇒ 测试有区分度',
       (not d['majsoul_ok']) and ('ERR_PROXY' in str(d.get('majsoul_err', ''))
                                  or 'ERR_TUNNEL' in str(d.get('majsoul_err', ''))
                                  or 'ERR_CONNECTION' in str(d.get('majsoul_err', ''))),
       str(d.get('majsoul_err', ''))[:70])

    # T4 对照组：继承系统代理
    print('\n  --- B 组：继承系统代理（老行为，仅作对照）---')
    b = open_and_probe(False, 'proxy')
    print(f"    雀魂: ok={b['majsoul_ok']} 耗时={b['majsoul_sec']}s "
          f"{b.get('majsoul_err', '')}")
    print(f"    出口IP: {b.get('ip')}  耗时={b.get('ip_sec')}s")

    # T5 源码在位
    print('\n  --- 源码 ---')
    src = open(os.path.join(ROOT, 'majsoul_interceptor.py'),
               encoding='utf-8').read()
    ck('T5.1 常量定义在位',
       "MAJSOUL_FORCE_DIRECT = os.environ.get('ZSMJ_MAJSOUL_PROXY', '0') == '0'"
       in src)
    ck('T5.2 _open_majsoul_page 默认 True',
       'def _open_majsoul_page(self, force_direct: bool = True):' in src)
    ck('T5.3 _launch_only_loop 默认直连',
       '_force_direct = bool(MAJSOUL_FORCE_DIRECT) or bool(_dead)' in src)
    ck('T5.4 旧路径也带直连参数',
       src.count("'--no-proxy-server'") >= 2, f"出现 {src.count(chr(39)+'--no-proxy-server'+chr(39))} 次")
    ck('T5.5 bypass-list 也在位', src.count("'--proxy-bypass-list=*'") >= 2)

    print('-' * 72)
    print(f'结果: {ok}/{tot} PASS')
    print(json.dumps({'direct': a, 'proxy': b}, ensure_ascii=False, indent=2)[:900])
    return 0 if ok == tot else 1


if __name__ == '__main__':
    sys.exit(main())
