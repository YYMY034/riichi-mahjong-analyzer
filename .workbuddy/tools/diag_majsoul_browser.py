# -*- coding: utf-8 -*-
"""诊断：Playwright 能否打开雀魂网页版并出现画布

用途：用户报「打不开雀魂网页了」，程序日志显示「页面里找不到雀魂画布」。
本脚本用与 majsoul_interceptor._launch_only_loop 相同的启动参数复现，
逐步打印：playwright 启动 → 浏览器启动 → 页面打开 → 画布检测。

不写真实 browser_data（用临时目录），不干扰正在运行的程序。
"""
import os
import sys
import time
import tempfile
import traceback

MAJSOUL_WEB_URL = "https://game.maj-soul.com/"


def main():
    print("=" * 70)
    print("雀魂网页版浏览器启动诊断")
    print("=" * 70)
    print(f"Python: {sys.version.split()[0]}  ({sys.executable})")

    # ---- Step 1: playwright 可导入 ----
    try:
        from playwright.sync_api import sync_playwright
        print("[1/5] playwright 导入 OK")
    except Exception as e:
        print(f"[1/5] ✗ playwright 导入失败: {e}")
        return 1

    # ---- Step 2: 浏览器可执行文件 ----
    try:
        from playwright.sync_api import sync_playwright as _sp
        with _sp() as _p:
            exe = _p.chromium.executable_path
        print(f"[2/5] Chromium 可执行文件: {exe}")
        if not os.path.exists(exe):
            print(f"      ✗ 文件不存在！")
            return 1
        print(f"      存在，大小 {os.path.getsize(exe)} 字节")
    except Exception as e:
        print(f"[2/5] ✗ 查询可执行文件失败: {e}")
        traceback.print_exc()
        return 1

    # ---- Step 3~5: 真正启动 ----
    pw = None
    ctx = None
    tmpdir = tempfile.mkdtemp(prefix="majsoul_diag_")
    try:
        print(f"[3/5] 启动 Playwright（临时 user_data_dir={tmpdir}）...")
        t0 = time.time()
        pw = sync_playwright().start()
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=tmpdir,
            headless=False,
            no_viewport=True,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--no-first-run',
                '--no-default-browser-check',
                '--start-maximized',
                # 【r57.55】强制直连：绕过 Windows 系统代理
                # （系统代理可能指向已退出的代理软件端口）
                '--no-proxy-server',
            ]
        )
        print(f"      浏览器已启动，耗时 {time.time() - t0:.2f}s")

        page = ctx.new_page()
        print(f"[4/5] 导航到 {MAJSOUL_WEB_URL} ...")
        t1 = time.time()
        resp = page.goto(MAJSOUL_WEB_URL, wait_until='domcontentloaded', timeout=90000)
        print(f"      domcontentloaded 完成，耗时 {time.time() - t1:.2f}s")
        print(f"      HTTP 状态: {resp.status if resp else 'N/A'}")
        print(f"      最终 URL : {page.url}")
        print(f"      页面标题 : {page.title()!r}")

        # ---- Step 5: 等待画布出现（模拟程序的轮询） ----
        print("[5/5] 轮询画布（最多 60 秒，每秒一次）...")
        found_at = None
        for i in range(60):
            try:
                info = page.evaluate("""() => {
                    const cs = Array.from(document.querySelectorAll('canvas'));
                    return {
                        n: cs.length,
                        sizes: cs.map(c => c.width + 'x' + c.height),
                        readyState: document.readyState,
                        bodyLen: (document.body ? document.body.innerHTML.length : -1),
                        url: location.href,
                    };
                }""")
                if i % 4 == 0 or info['n'] > 0:
                    print(f"      [{i:2d}s] canvas={info['n']} "
                          f"尺寸={info['sizes']} ready={info['readyState']} "
                          f"bodyLen={info['bodyLen']} url={info['url'][:60]}")
                if info['n'] > 0:
                    found_at = i
                    break
            except Exception as e:
                print(f"      [{i:2d}s] evaluate 异常: {e}")
            time.sleep(1)

        print("-" * 70)
        if found_at is not None:
            print(f"✓ 画布在 {found_at}s 后出现 ⇒ 浏览器侧正常，问题在程序侧逻辑")
        else:
            print("✗ 40 秒内始终没有 canvas ⇒ 浏览器侧加载失败")
            # 抓页面 HTML 前 800 字，看是不是错误页
            try:
                html = page.content()
                print(f"  页面 HTML 长度: {len(html)}")
                print(f"  前 800 字: {html[:800]}")
            except Exception as e:
                print(f"  取 HTML 失败: {e}")
        return 0 if found_at is not None else 2

    except Exception as e:
        print(f"✗ 启动过程异常: {e}")
        traceback.print_exc()
        return 1
    finally:
        try:
            if ctx:
                ctx.close()
        except Exception:
            pass
        try:
            if pw:
                pw.stop()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
