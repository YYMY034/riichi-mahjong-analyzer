#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""调试：hex dump 原始 WebSocket payload + 用 liqi_pb2 解析"""

import struct
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import liqi_pb2
from google.protobuf.json_format import MessageToDict


def hex_dump(data, max_bytes=200, prefix="  "):
    for i in range(0, min(len(data), max_bytes), 16):
        hex_part = ' '.join(f'{b:02x}' for b in data[i:i+16])
        ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in data[i:i+16])
        print(f"{prefix}{i:04x}: {hex_part:<48} {ascii_part}", flush=True)


def on_frame(data, direction):
    try:
        if not data or len(data) < 2:
            return
        
        print(f"\n--- [{direction}] raw payload ({len(data)} bytes) ---", flush=True)
        hex_dump(data, max_bytes=300)
        
        msg_type = data[0]
        print(f"  msg_type byte: 0x{msg_type:02x}", flush=True)
        
        # 按照 majsoulrpa envelope.py 的方式解析
        if msg_type == 1:  # NOTICE
            wrapper_data = data[1:]
        elif msg_type in (2, 3):  # REQUEST / RESPONSE
            if len(data) < 3:
                return
            msg_index = struct.unpack('<H', data[1:3])[0]
            wrapper_data = data[3:]
            print(f"  request_number: {msg_index}", flush=True)
        else:
            print(f"  unknown msg_type: {msg_type}", flush=True)
            return
        
        # 解析 Wrapper
        wrapper = liqi_pb2.Wrapper()
        try:
            wrapper.ParseFromString(wrapper_data)
        except Exception as e:
            print(f"  Wrapper parse error: {e}", flush=True)
            return
        
        name = wrapper.name
        msg_data = wrapper.data
        
        if not name:
            print(f"  Wrapper: name is empty, data len={len(msg_data)}", flush=True)
            return
        
        print(f"  Wrapper name: {name}", flush=True)
        print(f"  Wrapper data len: {len(msg_data)}", flush=True)
        
        if name.startswith('.'):
            name = name[1:]
        
        # 如果是 ActionPrototype
        if 'ActionPrototype' in name:
            ap = liqi_pb2.ActionPrototype()
            try:
                ap.ParseFromString(msg_data)
            except Exception as e:
                print(f"  ActionPrototype parse error: {e}", flush=True)
                return
            
            action_name = ap.name
            action_data = ap.data
            step = ap.step
            
            print(f"  ActionPrototype: name={action_name}, step={step}, data_len={len(action_data)}", flush=True)
            if action_data:
                print(f"  action_data hex:", flush=True)
                hex_dump(action_data, max_bytes=300, prefix="    ")
            
            # 尝试用对应的消息类解析
            msg_class = None
            for cls_name in ['ActionNewRound', 'ActionDealTile', 'ActionDiscardTile', 
                           'ActionChiPengGang', 'ActionAnGangAddGang', 'ActionBaBei',
                           'ActionLiuJu', 'ActionHule', 'ActionNoTile', 'ActionSelectTile']:
                if cls_name in action_name:
                    msg_class = getattr(liqi_pb2, cls_name, None)
                    break
            
            if msg_class:
                msg = msg_class()
                try:
                    msg.ParseFromString(action_data)
                    d = MessageToDict(msg, preserving_proto_field_name=True,
                                      always_print_fields_with_no_presence=True)
                    print(f"  PARSED {action_name}: {d}", flush=True)
                except Exception as e:
                    print(f"  {action_name} parse error: {e}", flush=True)
                    # 尝试跳过第一个字节再解析
                    if len(action_data) > 1:
                        try:
                            msg.ParseFromString(action_data[1:])
                            d = MessageToDict(msg, preserving_proto_field_name=True,
                                              always_print_fields_with_no_presence=True)
                            print(f"  PARSED (skip 1 byte) {action_name}: {d}", flush=True)
                        except:
                            pass
            else:
                print(f"  No matching class for {action_name}", flush=True)
        
    except Exception as e:
        print(f"[{direction}] 解析异常: {e}", flush=True)


def main():
    from playwright.sync_api import sync_playwright
    import subprocess
    import time

    print("正在启动...", flush=True)
    subprocess.run("taskkill /f /im chrome.exe", shell=True, capture_output=True)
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

    def on_websocket(ws):
        print(f"\n*** WebSocket: {ws.url} ***", flush=True)
        ws.on("framesent", lambda p: on_frame(
            p if isinstance(p, (bytes, bytearray)) else
            p.encode('utf-8') if isinstance(p, str) else b'', '发送'))
        ws.on("framereceived", lambda p: on_frame(
            p if isinstance(p, (bytes, bytearray)) else
            p.encode('utf-8') if isinstance(p, str) else b'', '接收'))

    page.on("websocket", on_websocket)

    page.goto("https://game.maj-soul.com/", wait_until='domcontentloaded')
    print(f"已打开: {page.url}", flush=True)
    print(">>> 请登录并进入对局 <<<\n", flush=True)

    try:
        while True:
            try:
                page.evaluate("() => new Promise(r => setTimeout(r, 500))")
            except:
                pass
    except KeyboardInterrupt:
        print("退出...")
    finally:
        context.close()
        pw.stop()


if __name__ == "__main__":
    main()
