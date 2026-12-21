#!/usr/bin/env python3
"""诊断 WebSocket hook 状态"""
import subprocess, json, os, time, sys

cli = os.path.join(os.environ['LOCALAPPDATA'], 'Tabbit', 'LocalAgent', 'bin', 'tabbit-cli.exe')

def run_tabbit(js, req_id):
    r = subprocess.run(
        [cli, 'nodejs', '--task', 'MajsoulGame', '--request-id', req_id, '--timeout-ms', '60000'],
        input=js, capture_output=True, text=True, timeout=70
    )
    if r.stdout:
        for line in r.stdout.strip().split('\n'):
            if line.startswith('{'):
                try:
                    return json.loads(line)
                except:
                    pass
    return None

# 1. 检查页面状态
print("=== 1. 检查页面状态 ===")
r = run_tabbit("return {url: page.url(), title: await page.title()};", "diag-1")
if r:
    val = r.get('result', {}).get('value', {})
    print(f"URL: {val.get('url')}")
    print(f"Title: {val.get('title')}")
else:
    print("无法获取页面状态")
    sys.exit(1)

# 2. 检查 WebSocket hook 状态
print("\n=== 2. 检查 WebSocket hook 状态 ===")
r2 = run_tabbit("""const result = await page.evaluate(() => {
  return {
    hooked: window._majsoulWsHooked || false,
    msgCount: (window._majsoulWsMsgs || []).length,
    wsExists: typeof WebSocket !== 'undefined',
    wsInstances: typeof window._majsoulWsCount !== 'undefined' ? window._majsoulWsCount : 'not tracked'
  };
});
return result;
""", "diag-2")
if r2:
    val = r2.get('result', {}).get('value', {})
    print(f"Hooked: {val.get('hooked')}")
    print(f"消息数量: {val.get('msgCount')}")
    print(f"WebSocket存在: {val.get('wsExists')}")
else:
    print("无法检查 hook 状态")

# 3. 检查页面上有没有 WebSocket 连接
print("\n=== 3. 检查 WebSocket 连接 ===")
r3 = run_tabbit("""const result = await page.evaluate(() => {
  // 检查是否有 WebSocket 连接
  let wsInfo = [];
  
  // 方法1: 检查 window 上是否有 WS 相关属性
  if (window._majsoulWsMsgs) {
    wsInfo.push({source: 'hook_msgs', count: window._majsoulWsMsgs.length});
  }
  
  // 方法2: 尝试通过 performance entries 检查 WS 连接
  let perfEntries = performance.getEntriesByType('resource').filter(e => e.name.includes('ws') || e.name.includes('websocket'));
  wsInfo.push({source: 'perf_entries', count: perfEntries.length, urls: perfEntries.slice(0, 5).map(e => e.name.substring(0, 100))});
  
  // 方法3: 检查 document 上的信息
  wsInfo.push({source: 'url', url: window.location.href});
  
  return {info: wsInfo, hooked: window._majsoulWsHooked};
});
return result;
""", "diag-3")
if r3:
    val = r3.get('result', {}).get('value', {})
    print(json.dumps(val, indent=2, ensure_ascii=False))
else:
    print("无法检查 WS 连接")

# 4. 重新安装 hook 并等待消息
print("\n=== 4. 重新安装 hook (清除旧状态) ===")
r4 = run_tabbit("""const result = await page.evaluate(() => {
  // 清除旧状态
  window._majsoulWsHooked = false;
  window._majsoulWsMsgs = [];
  
  // 重新安装
  window._majsoulWsMsgs = [];
  window._majsoulWsHooked = true;
  
  // hook WebSocket 构造函数，追踪所有新连接
  const OriginalWebSocket = window._OriginalWebSocket || WebSocket;
  window._OriginalWebSocket = OriginalWebSocket;
  window._majsoulWsCount = 0;
  
  window.WebSocket = function(url, protocols) {
    window._majsoulWsCount++;
    const ws = protocols ? new OriginalWebSocket(url, protocols) : new OriginalWebSocket(url);
    
    // 记录连接
    window._majsoulWsMsgs.push({dir: 'connect', payload: 'url:' + url, ts: Date.now()});
    
    // hook onmessage
    ws.addEventListener('message', function(event) {
      try {
        let payloadStr;
        if (event.data instanceof ArrayBuffer) {
          const arr = new Uint8Array(event.data);
          payloadStr = 'hex:' + Array.from(arr).map(b => b.toString(16).padStart(2, '0')).join('');
        } else if (event.data instanceof Blob) {
          payloadStr = 'blob:' + event.data.size;
        } else {
          payloadStr = String(event.data);
        }
        if (payloadStr.length > 1000) payloadStr = payloadStr.substring(0, 1000);
        window._majsoulWsMsgs.push({dir: 'received', payload: payloadStr, ts: Date.now()});
      } catch(e) {
        window._majsoulWsMsgs.push({dir: 'error', payload: 'recv_err:' + e.message, ts: Date.now()});
      }
    });
    
    // hook send
    const origSend = ws.send.bind(ws);
    ws.send = function(data) {
      try {
        let payloadStr;
        if (data instanceof ArrayBuffer) {
          const arr = new Uint8Array(data);
          payloadStr = 'hex:' + Array.from(arr).map(b => b.toString(16).padStart(2, '0')).join('');
        } else if (data instanceof Blob) {
          payloadStr = 'blob:' + data.size;
        } else {
          payloadStr = String(data);
        }
        if (payloadStr.length > 1000) payloadStr = payloadStr.substring(0, 1000);
        window._majsoulWsMsgs.push({dir: 'sent', payload: payloadStr, ts: Date.now()});
      } catch(e) {
        window._majsoulWsMsgs.push({dir: 'error', payload: 'send_err:' + e.message, ts: Date.now()});
      }
      return origSend(data);
    };
    
    return ws;
  };
  // 保持原型链
  window.WebSocket.prototype = OriginalWebSocket.prototype;
  window.WebSocket.CONNECTING = OriginalWebSocket.CONNECTING;
  window.WebSocket.OPEN = OriginalWebSocket.OPEN;
  window.WebSocket.CLOSING = OriginalWebSocket.CLOSING;
  window.WebSocket.CLOSED = OriginalWebSocket.CLOSED;
  
  return {status: 'reinstalled', existingMsgs: 0};
});
return result;
""", "diag-4")
if r4:
    val = r4.get('result', {}).get('value', {})
    print(f"状态: {val.get('status')}")
else:
    print("重新安装失败")

# 5. 等待 10 秒后检查消息
print("\n=== 5. 等待 10 秒后检查消息 ===")
time.sleep(10)
r5 = run_tabbit("""const result = await page.evaluate(() => {
  const msgs = window._majsoulWsMsgs || [];
  const wsCount = window._majsoulWsCount || 0;
  // 只取前 20 条消息的摘要
  const summary = msgs.slice(0, 20).map(m => ({
    dir: m.dir,
    payloadLen: m.payload ? m.payload.length : 0,
    payloadPreview: m.payload ? m.payload.substring(0, 100) : ''
  }));
  return {totalMsgs: msgs.length, wsConnections: wsCount, summary: summary};
});
return result;
""", "diag-5")
if r5:
    val = r5.get('result', {}).get('value', {})
    print(f"总消息数: {val.get('totalMsgs')}")
    print(f"WebSocket连接数: {val.get('wsConnections')}")
    summary = val.get('summary', [])
    for i, m in enumerate(summary):
        print(f"  [{i+1}] dir={m['dir']} len={m['payloadLen']} preview={m['payloadPreview'][:80]}")
else:
    print("无法获取消息")

# 6. 如果有消息，看看原始内容
print("\n=== 6. 获取原始消息内容 ===")
r6 = run_tabbit("""const result = await page.evaluate(() => {
  const msgs = window._majsoulWsMsgs || [];
  // 取前 5 条消息的完整内容
  return msgs.slice(0, 5).map(m => ({
    dir: m.dir,
    payload: m.payload ? m.payload.substring(0, 300) : ''
  }));
});
return result;
""", "diag-6")
if r6:
    val = r6.get('result', {}).get('value', [])
    for i, m in enumerate(val):
        print(f"  [{i+1}] {m['dir']}: {m['payload'][:200]}")
else:
    print("无法获取原始消息")

print("\n=== 诊断完成 ===")
