#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通过浏览器 JS 上下文提取雀魂的 liqi.proto / protobuf 定义"""

import os
import time
import json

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

    # 方法1：监听所有网络响应，寻找 .json 或 protobuf 相关文件
    found_urls = []

    def on_response(response):
        url = response.url
        ct = response.headers.get('content-type', '')
        # 寻找所有 JSON 响应
        if 'json' in ct or url.endswith('.json'):
            found_urls.append(url)
            print(f"[JSON] {url[:120]}", flush=True)
        # 寻找 protobuf 相关
        if 'proto' in url.lower():
            print(f"[PROTO] {url[:120]}", flush=True)
            try:
                body = response.body()
                out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "liqi_proto.json")
                with open(out, 'wb') as f:
                    f.write(body)
                print(f"  -> 已保存 ({len(body)} bytes)", flush=True)
            except Exception as e:
                print(f"  读取失败: {e}", flush=True)

    page.on("response", on_response)

    print("正在打开雀魂网页版...", flush=True)
    page.goto("https://game.maj-soul.com/", wait_until='domcontentloaded')
    print(f"已打开: {page.url}", flush=True)
    print(">>> 请登录并进入游戏主界面 <<<\n", flush=True)

    # 等待用户操作
    for i in range(240):
        try:
            page.evaluate("() => new Promise(r => setTimeout(r, 500))")
        except:
            pass

    # 方法2：在 JS 上下文中寻找 protobuf 定义
    print("\n正在从 JS 上下文中搜索 protobuf 定义...", flush=True)
    try:
        result = page.evaluate("""() => {
            // 查找 protobufjs 的 Root 或 liqi 定义
            const results = [];

            // 检查 window 对象上的 protobuf 相关属性
            for (let key of Object.keys(window)) {
                let kl = key.toLowerCase();
                if (kl.includes('proto') || kl.includes('liqi') || kl.includes('msg')) {
                    results.push('window.' + key);
                }
            }

            // 检查是否有全局 protobuf 库
            if (typeof protobuf !== 'undefined') {
                results.push('protobuf global found');
            }

            // 尝试找到 __liqi 或 app.net 等对象
            if (typeof app !== 'undefined') {
                results.push('app object found');
                if (app.net) results.push('app.net found');
            }

            // 检查 Game, net 等全局变量
            try {
                if (typeof Game !== 'undefined') results.push('Game found');
                if (typeof net !== 'undefined') results.push('net found');
                if (typeof u !== 'undefined' && u.Net) results.push('u.Net found');
                if (typeof u !== 'undefined' && u.liqi) results.push('u.liqi found');
            } catch(e) {}

            return results;
        }""")
        print(f"JS 全局搜索结果: {result}", flush=True)
    except Exception as e:
        print(f"JS 搜索失败: {e}", flush=True)

    # 方法3：尝试从 webpack chunks 中搜索
    try:
        result2 = page.evaluate("""() => {
            // 尝试获取 webpack 中的模块
            const chunks = [];
            try {
                if (typeof webpackChunk !== 'undefined') {
                    chunks.push('webpackChunk found');
                    // 尝试获取模块列表
                    for (let chunk of webpackChunk) {
                        if (chunk[1] && typeof chunk[1] === 'object') {
                            for (let k of Object.keys(chunk[1])) {
                                let kl = k.toLowerCase();
                                if (kl.includes('liqi') || kl.includes('proto') || kl.includes('msg') || kl.includes('net')) {
                                    chunks.push('  module: ' + k);
                                }
                            }
                        }
                    }
                }
            } catch(e) { chunks.push('webpack error: ' + e.message); }
            return chunks;
        }""")
        print(f"Webpack 搜索结果: {result2}", flush=True)
    except Exception as e:
        print(f"Webpack 搜索失败: {e}", flush=True)

    # 方法4：监听 WebSocket 上发送的请求，尝试拦截 decode 函数
    print("\n尝试从 WebSocket 拦截 liqi...", flush=True)
    try:
        # 注入脚本，劫持 WebSocket 的 send/onmessage
        page.evaluate("""() => {
            window._liqi_msgs = [];
            const origWS = window.WebSocket;
            window._origWS = origWS;
            window.WebSocket = function(...args) {
                const ws = new origWS(...args);
                const origSend = ws.send.bind(ws);
                ws.send = function(data) {
                    if (data instanceof ArrayBuffer || data instanceof Uint8Array) {
                        window._liqi_msgs.push({type: 'send', data: Array.from(new Uint8Array(data)).slice(0, 50)});
                    }
                    return origSend(data);
                };
                ws.addEventListener('message', function(e) {
                    if (e.data instanceof Blob) {
                        e.data.arrayBuffer().then(buf => {
                            window._liqi_msgs.push({type: 'recv', data: Array.from(new Uint8Array(buf)).slice(0, 50)});
                        });
                    } else if (e.data instanceof ArrayBuffer) {
                        window._liqi_msgs.push({type: 'recv', data: Array.from(new Uint8Array(e.data)).slice(0, 50)});
                    }
                });
                return ws;
            };
            window.WebSocket.prototype = origWS.prototype;
            return 'WebSocket hooked';
        }""")
        print("WebSocket 已劫持", flush=True)
    except Exception as e:
        print(f"WebSocket 劫持失败: {e}", flush=True)

    # 等待一会收集消息
    time.sleep(10)
    try:
        msgs = page.evaluate("() => window._liqi_msgs || []")
        print(f"\n收集到 {len(msgs)} 条 WebSocket 消息", flush=True)
        for m in msgs[:5]:
            print(f"  {m['type']}: {m['data'][:20]}", flush=True)
    except:
        pass

    # 方法5：尝试从全局变量提取 liqi.proto
    print("\n尝试方法5: 深度搜索全局对象...", flush=True)
    try:
        result5 = page.evaluate("""() => {
            const found = [];
            function search(obj, path, depth) {
                if (depth > 3) return;
                if (!obj || typeof obj !== 'object') return;
                try {
                    const keys = Object.keys(obj);
                    for (let k of keys) {
                        try {
                            let kl = k.toLowerCase();
                            if (kl.includes('liqi') || (kl.includes('proto') && depth < 2)) {
                                found.push(path + '.' + k + ' (type=' + typeof obj[k] + ')');
                            }
                            if (depth < 2 && typeof obj[k] === 'object') {
                                search(obj[k], path + '.' + k, depth + 1);
                            }
                        } catch(e) {}
                    }
                } catch(e) {}
            }
            search(window, 'window', 0);
            return found;
        }""")
        print(f"深度搜索结果: {result5}", flush=True)
    except Exception as e:
        print(f"深度搜索失败: {e}", flush=True)

    # 方法6：寻找所有 JS 脚本 URL
    print("\n方法6: 寻找所有 script src...", flush=True)
    try:
        scripts = page.evaluate("""() => {
            return Array.from(document.querySelectorAll('script[src]')).map(s => s.src);
        }""")
        print(f"找到 {len(scripts)} 个脚本:", flush=True)
        for s in scripts:
            print(f"  {s}", flush=True)
    except Exception as e:
        print(f"脚本搜索失败: {e}", flush=True)

    # 方法7：直接搜索 JS 源码中的 liqi 或 proto 字符串
    print("\n方法7: 在已加载的 JS 中搜索 liqi...", flush=True)
    try:
        for s in scripts:
            if 'vendor' in s or 'main' in s or 'app' in s or 'game' in s:
                print(f"  检查: {s[:80]}", flush=True)
    except:
        pass

    print("\n所有找到的 JSON URL:", flush=True)
    for u in found_urls:
        print(f"  {u}", flush=True)

    print("\n完成!", flush=True)
    context.close()
    pw.stop()

if __name__ == "__main__":
    main()
