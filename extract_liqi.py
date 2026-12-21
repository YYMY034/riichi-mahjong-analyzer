#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提取雀魂的 liqi.json 协议定义文件"""

import os
import time

def main():
    from playwright.sync_api import sync_playwright

    print("正在启动...", flush=True)

    import subprocess
    subprocess.run("taskkill /f /im chrome.exe 2>nul", shell=True, capture_output=True)
    time.sleep(2)

    pw = sync_playwright().start()

    data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_data")
    os.makedirs(data_dir, exist_ok=True)

    context = pw.chromium.launch_persistent_context(
        user_data_dir=data_dir,
        headless=False,
        no_viewport=True,
        args=['--disable-blink-features=AutomationControlled', '--start-maximized'],
    )

    page = context.new_page()

    # 监听所有网络响应，寻找 liqi.json
    liqi_content = [None]

    def on_response(response):
        url = response.url
        if 'liqi' in url.lower() and (url.endswith('.json') or 'liqi' in url):
            print(f"\n*** 找到 liqi 文件: {url} ***", flush=True)
            try:
                body = response.body()
                liqi_content[0] = body
                print(f"  大小: {len(body)} 字节", flush=True)
                # 保存到文件
                out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "liqi.json")
                with open(out_path, 'wb') as f:
                    f.write(body)
                print(f"  已保存到: {out_path}", flush=True)
            except Exception as e:
                print(f"  读取失败: {e}", flush=True)

    page.on("response", on_response)

    print("正在打开雀魂网页版...", flush=True)
    page.goto("https://game.maj-soul.com/", wait_until='domcontentloaded')
    print(f"已打开: {page.url}", flush=True)
    print(">>> 等待 liqi.json 加载...（通常在页面加载时会自动获取）<<<", flush=True)

    # 等待 60 秒
    for i in range(120):
        try:
            page.evaluate("() => new Promise(r => setTimeout(r, 500))")
        except:
            pass
        if liqi_content[0]:
            print("\n*** liqi.json 已获取! ***", flush=True)
            break

    if not liqi_content[0]:
        print("\n未找到 liqi.json，可能需要登录后才会加载", flush=True)
        print("请在浏览器中登录，然后等待...", flush=True)
        for i in range(120):
            try:
                page.evaluate("() => new Promise(r => setTimeout(r, 500))")
            except:
                pass
            if liqi_content[0]:
                print("\n*** liqi.json 已获取! ***", flush=True)
                break

    context.close()
    pw.stop()

    if liqi_content[0]:
        print(f"\n成功! liqi.json 已保存", flush=True)
    else:
        print("\n未找到 liqi.json", flush=True)

if __name__ == "__main__":
    main()
