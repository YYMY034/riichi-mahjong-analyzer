#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""使用 liqi_pb2 正确解析雀魂 WebSocket 消息"""

import struct
import sys
import os

# 添加当前目录到 path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import liqi_pb2
from google.protobuf.json_format import MessageToDict


def on_frame(data, direction):
    try:
        if not data or len(data) < 2:
            return
        
        msg_type = data[0]
        offset = 1
        msg_index = None
        
        if msg_type in (2, 3):
            if len(data) < 3:
                return
            msg_index = struct.unpack('<H', data[1:3])[0]
            offset = 3
        
        remaining = data[offset:]
        
        # 解析外层 Wrapper
        wrapper = liqi_pb2.Wrapper()
        try:
            wrapper.ParseFromString(remaining)
        except Exception as e:
            return
        
        name = wrapper.name
        msg_data = wrapper.data
        
        if not name:
            return
        
        if name.startswith('.'):
            name = name[1:]
        
        # 如果是 ActionPrototype，再解一层
        if 'ActionPrototype' in name:
            ap = liqi_pb2.ActionPrototype()
            try:
                ap.ParseFromString(msg_data)
            except:
                return
            
            action_name = ap.name
            action_data = ap.data
            step = ap.step
            
            if not action_name:
                return
            
            # 根据 action_name 选择对应的 Protobuf 消息类
            msg_class = None
            if 'ActionNewRound' in action_name:
                msg_class = liqi_pb2.ActionNewRound
            elif 'ActionDealTile' in action_name:
                msg_class = liqi_pb2.ActionDealTile
            elif 'ActionDiscardTile' in action_name:
                msg_class = liqi_pb2.ActionDiscardTile
            elif 'ActionChiPengGang' in action_name:
                msg_class = liqi_pb2.ActionChiPengGang
            elif 'ActionAnGangAddGang' in action_name:
                msg_class = liqi_pb2.ActionAnGangAddGang
            elif 'ActionBaBei' in action_name:
                msg_class = liqi_pb2.ActionBaBei
            elif 'ActionLiuJu' in action_name:
                msg_class = liqi_pb2.ActionLiuJu
            elif 'ActionHule' in action_name:
                msg_class = liqi_pb2.ActionHule
            elif 'ActionNoTile' in action_name:
                msg_class = liqi_pb2.ActionNoTile
            elif 'ActionSelectTile' in action_name:
                msg_class = liqi_pb2.ActionSelectTile
            
            if msg_class:
                msg = msg_class()
                try:
                    msg.ParseFromString(action_data)
                except Exception as e:
                    print(f"[{direction}] {action_name} step={step}: 解析失败: {e}", flush=True)
                    return
                
                # 转成 dict 输出
                d = MessageToDict(msg, preserving_proto_field_name=True, 
                                  always_print_fields_with_no_presence=True)
                print(f"\n{'='*70}", flush=True)
                print(f"[{direction}] {action_name} (step={step})", flush=True)
                print(f"  {d}", flush=True)
                print(f"{'='*70}", flush=True)
            else:
                print(f"[{direction}] {action_name} (step={step})", flush=True)
        
        elif any(k in name for k in ['authGame', 'syncGame', 'fetchGamePlayerState']):
            print(f"\n{'='*70}", flush=True)
            print(f"[{direction}] {name} (index={msg_index})", flush=True)
            # 尝试 hex dump
            if msg_data:
                for i in range(0, min(len(msg_data), 100), 16):
                    hex_part = ' '.join(f'{b:02x}' for b in msg_data[i:i+16])
                    ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in msg_data[i:i+16])
                    print(f"  {i:04x}: {hex_part:<48} {ascii_part}", flush=True)
            print(f"{'='*70}", flush=True)
        
    except Exception as e:
        print(f"[{direction}] 解析异常: {e}", flush=True)


def main():
    from playwright.sync_api import sync_playwright
    import subprocess
    import time

    print("正在启动...", flush=True)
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
