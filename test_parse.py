#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""调试脚本：解析 ActionNewRound 的实际 Protobuf 字段结构"""

import struct

def parse_varint(data, offset):
    result = 0
    shift = 0
    while offset < len(data):
        b = data[offset]
        offset += 1
        result |= (b & 0x7f) << shift
        if not (b & 0x80):
            break
        shift += 7
    return result, offset

def parse_protobuf_fields(data):
    offset = 0
    fields = {}
    while offset < len(data):
        try:
            tag, offset = parse_varint(data, offset)
            field_number = tag >> 3
            wire_type = tag & 0x07
            if wire_type == 0:
                value, offset = parse_varint(data, offset)
            elif wire_type == 2:
                length, offset = parse_varint(data, offset)
                value = data[offset:offset + length]
                offset += length
            elif wire_type == 5:
                value = data[offset:offset + 4]
                offset += 4
            elif wire_type == 1:
                value = data[offset:offset + 8]
                offset += 8
            else:
                break
            if field_number in fields:
                if not isinstance(fields[field_number], list):
                    fields[field_number] = [fields[field_number]]
                fields[field_number].append(value)
            else:
                fields[field_number] = value
        except Exception:
            break
    return fields

def unwrap_wrapper(data):
    fields = parse_protobuf_fields(data)
    name = None
    msg_data = None
    if 1 in fields:
        try:
            name = fields[1].decode('utf-8') if isinstance(fields[1], bytes) else str(fields[1])
        except:
            name = str(fields[1])
    if 2 in fields:
        msg_data = fields[2] if isinstance(fields[2], bytes) else None
    return name, msg_data

def decode_string(val):
    if isinstance(val, bytes):
        try:
            return val.decode('utf-8')
        except:
            return str(val)
    return str(val)

def decode_string_list(val):
    if isinstance(val, list):
        return [decode_string(v) for v in val]
    return [decode_string(val)]

def decode_uint32(val):
    if isinstance(val, bytes):
        if len(val) == 4:
            return struct.unpack('<I', val)[0]
        elif len(val) == 8:
            return struct.unpack('<Q', val)[0]
        else:
            v, _ = parse_varint(val, 0)
            return v
    return int(val) if val is not None else 0

def print_fields(fields, indent=2):
    prefix = " " * indent
    for fn in sorted(fields.keys()):
        fv = fields[fn]
        if isinstance(fv, bytes):
            try:
                s = fv.decode('utf-8')
                print(f"{prefix}field {fn}: \"{s}\" (string)")
            except:
                # 尝试解析为嵌套 Protobuf
                try:
                    nested = parse_protobuf_fields(fv)
                    if nested:
                        print(f"{prefix}field {fn}: <nested protobuf, len={len(fv)}>")
                        print_fields(nested, indent + 4)
                    else:
                        print(f"{prefix}field {fn}: <bytes len={len(fv)}, hex={fv[:20].hex()}>")
                except:
                    print(f"{prefix}field {fn}: <bytes len={len(fv)}, hex={fv[:20].hex()}>")
        elif isinstance(fv, list):
            print(f"{prefix}field {fn}: list({len(fv)})")
            for i, item in enumerate(fv[:10]):
                if isinstance(item, bytes):
                    try:
                        s = item.decode('utf-8')
                        print(f"{prefix}  [{i}]: \"{s}\"")
                    except:
                        print(f"{prefix}  [{i}]: <bytes len={len(item)}, hex={item[:10].hex()}>")
                else:
                    print(f"{prefix}  [{i}]: {item}")
        else:
            print(f"{prefix}field {fn}: {fv}")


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
        name = None
        msg_data = None
        if msg_type == 1:
            name, msg_data = unwrap_wrapper(remaining)
        elif msg_type == 2:
            name, msg_data = unwrap_wrapper(remaining)
        elif msg_type == 3:
            _, msg_data = unwrap_wrapper(remaining)
            if msg_data is None:
                msg_data = remaining
        if name:
            if name.startswith('.'):
                name = name[1:]

        if name and 'ActionPrototype' in name:
            proto_fields = parse_protobuf_fields(bytes(msg_data)) if msg_data else {}
            action_name = decode_string(proto_fields.get(2, b''))
            if action_name in ('ActionNewRound', 'ActionDealTile', 'ActionDiscardTile', 'ActionChiPengGang'):
                print(f"\n{'='*70}")
                print(f"[{direction}] ActionPrototype -> action: {action_name}")
                print(f"  step: {decode_uint32(proto_fields.get(1, 0))}")
                action_data = proto_fields.get(3, b'')
                if action_data:
                    ad = bytes(action_data)
                    print(f"  action_data (len={len(ad)}):")
                    # hex dump 前 100 字节
                    for i in range(0, min(len(ad), 100), 16):
                        hex_part = ' '.join(f'{b:02x}' for b in ad[i:i+16])
                        ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in ad[i:i+16])
                        print(f"    {i:04x}: {hex_part:<48} {ascii_part}")
                    # 尝试解析 Protobuf
                    fields = parse_protobuf_fields(ad)
                    if fields:
                        print(f"  parsed fields:")
                        print_fields(fields)
                    else:
                        print(f"  (无法解析为 Protobuf)")
                print(f"{'='*70}", flush=True)
            elif action_name:
                print(f"[{direction}] {action_name}", flush=True)
        elif name and any(k in name for k in ['authGame', 'syncGame', 'fetchGamePlayerState']):
            print(f"\n{'='*70}")
            print(f"[{direction}] {name} (index={msg_index})")
            if msg_data:
                fields = parse_protobuf_fields(bytes(msg_data))
                print_fields(fields)
            print(f"{'='*70}", flush=True)
    except Exception as e:
        print(f"[{direction}] 解析异常: {e}", flush=True)


def main():
    from playwright.sync_api import sync_playwright
    import time

    print("正在启动...", flush=True)

    # 先杀掉可能残留的 Chrome 进程
    import subprocess
    subprocess.run("taskkill /f /im chrome.exe 2>nul", shell=True,
                   capture_output=True)
    import time
    time.sleep(2)

    pw = sync_playwright().start()

    import os
    data_dir = os.path.join(os.path.dirname(__file__), "browser_data")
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
        ws.on("framesent", lambda p: on_frame(p if isinstance(p, (bytes, bytearray)) else p.encode('utf-8') if isinstance(p, str) else b'', '发送'))
        ws.on("framereceived", lambda p: on_frame(p if isinstance(p, (bytes, bytearray)) else p.encode('utf-8') if isinstance(p, str) else b'', '接收'))

    page.on("websocket", on_websocket)

    page.goto("https://game.maj-soul.com/", wait_until='domcontentloaded')
    print(f"已打开: {page.url}", flush=True)
    print(">>> 请登录并进入对局，会打印详细的字段结构 <<<\n", flush=True)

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
