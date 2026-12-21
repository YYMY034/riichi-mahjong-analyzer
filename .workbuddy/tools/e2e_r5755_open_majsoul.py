# -*- coding: utf-8 -*-
"""r57.55 端到端验证：走真实 MajsoulInterceptor.launch_browser() 路径

验证链路：
  _probe_system_proxy_state() 检测到死代理
    → _launch_only_loop 判定 force_direct=True
    → Chromium 带 --no-proxy-server 启动
    → goto 雀魂成功
    → _browser_launched=True
    → 页面上出现 canvas

这是对「打不开雀魂网页」最直接的验证。
跑完自动关闭浏览器，不留窗口。
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import majsoul_interceptor as MI

LOGS = []


def main():
    print("=" * 70)
    print("r57.55 端到端：真实 launch_browser() 路径")
    print("=" * 70)

    # 先看代理探测
    dead, addr, detail = MI._probe_system_proxy_state()
    print(f"系统代理探测: dead={dead} addr={addr!r} detail={detail!r}")
    if dead:
        print(f"  ⇒ 预期程序会自动走直连（--no-proxy-server）")
    else:
        print(f"  ⇒ 预期程序走正常路径（继承系统代理）")

    ic = MI.MajsoulInterceptor(
        on_hand_data=lambda d: None,
        on_status_change=lambda s: None,
        log_callback=lambda m: (LOGS.append(str(m)), print(f"  [日志] {m}")),
    )

    print("\n调用 launch_browser()（最多等 50 秒）...")
    t0 = time.time()
    ok = ic.launch_browser()
    dt = time.time() - t0
    print(f"\nlaunch_browser 返回: {ok}  耗时 {dt:.2f}s")
    print(f"_browser_launched = {ic._browser_launched}")
    print(f"_launch_error     = {ic._launch_error!r}")

    if not ok:
        print("\n✗ 浏览器启动失败 —— 修复未生效")
        _dump_logs()
        return 1

    # 检查页面与画布
    print("\n检查页面状态...")
    found = False
    try:
        page = ic._page
        print(f"  URL   : {page.url}")
        print(f"  标题  : {page.title()!r}")
        for i in range(30):
            info = page.evaluate("""() => {
                const cs = Array.from(document.querySelectorAll('canvas'));
                return {n: cs.length, sizes: cs.map(c => c.width+'x'+c.height),
                        ready: document.readyState};
            }""")
            if info['n'] > 0:
                print(f"  ✅ 第 {i}s 检测到 {info['n']} 个 canvas: {info['sizes']} "
                      f"(readyState={info['ready']})")
                found = True
                break
            if i % 5 == 0:
                print(f"  [{i:2d}s] 暂无 canvas (readyState={info['ready']})")
            time.sleep(1)
    except Exception as e:
        print(f"  检查异常: {e}")

    print("\n关闭浏览器...")
    try:
        ic.stop()
    except Exception:
        pass
    try:
        ic._cleanup_playwright()
    except Exception:
        pass

    print("-" * 70)
    if found:
        print("✅ 端到端通过：浏览器成功打开雀魂并渲染出画布")
    else:
        print("⚠️ 浏览器启动了但 30 秒内没看到 canvas（可能加载慢/需要登录页）")
    _dump_logs()
    return 0 if found else 2


def _dump_logs():
    print("\n--- 拦截器日志 ---")
    for m in LOGS:
        print(f"  {m}")


if __name__ == '__main__':
    sys.exit(main())
