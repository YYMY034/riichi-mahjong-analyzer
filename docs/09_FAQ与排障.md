# 09 FAQ 与排障

**Q: 运行时提示找不到 `majsoul_interceptor.py` / `mahjong_analyzer_complete`？**
A: 这些文件必须和 `日麻记牌器增强版.py` 在同一目录（仓库根目录）。不要把它们移进子文件夹，也不要把主程序单独拷走。

**Q: 启动后 `browser_data` 没有/要重新登录？**
A: `browser_data/` 是本地浏览器 profile（登录 cookie/缓存），不随仓库分发；首次启动在弹出网页里扫码登录一次即可（之后保留在本机、勿提交）。

**Q: Mortal 引擎起不来/很慢/显存不足？**
A: 1) 需要把权重放到 `.workbuddy/mortal/weights/s42-inference.pth`（[6]）或 `.workbuddy/mortal/mortal_298k.pth`（默认名），或设 `ZSMJ_MORTAL_WEIGHTS`；
   2) 需要 PyTorch（CUDA 版更快；`ZSMJ_MORTAL_DEVICE=cpu` 可强制 CPU 但慢）；
   3) `lib/libriichi.pyd` 已内置（Python 3.14 / Windows 编译；其他 Python 版本请自行编译 libriichi）；
   4) 启动器 `[6]/[7]` 会自动做上述配置。

**Q: akochan 引擎报错找不到 system.exe？**
A: 确认 `.workbuddy/akochan_src/` 下有 `system.exe`、`ai.dll`、`params/` 与 `setup_mjai.json`、`_tactics_live.json`；这些文件在仓库里是有的。用 `[1]/[2]` 档位启动即可。

**Q: 抓牌谱返回 `{1: 540}` / `1004` / `503`？**
A: `540` 是雀魂 `fetchGameRecord` 的配额限制（连续大量抓牌后触发，过一段时间/次日恢复）；`1004` 是牌谱尚未生成（等 15s 再试，重试即可）；`503` 是服务端临时错误。抓取需要 `browser_data/` 登录态，且不能和主程序同时使用同一浏览器 profile。

**Q: 自动匹配被拒 `code=1004 / 1304 / 503`？**
A: 看 `logs/auto_debug_*.log` 里 `[MATCH]` 行。常见原因：同时开多个程序窗口互踩、上一局尚未结算完、或刚重启/刷新后的短暂冷却；程序会自动退避重试（约 30s），连续 3 次被拒会自动关闭自动匹配（手动点一次匹配确认能进后再打开即可）。

**Q: 预防性刷新/重连心跳会不会误伤？**
A: 预防性刷新只在「页面加载 ≥42 分钟 + 非局中 + 非匹配中 + 局后 ≥25 秒」触发，并在刷新前暂缓匹配帧；重连心跳只在牌局 WS 静默 ≥20 秒时注入一次缓存的心跳帧。可通过环境变量调/关（见文档 03）。

**Q: `解锁` 开关好像没生效？**
A: 确认浮窗 `☑ 解锁` 打开且 `ZSMJ_LOCAL_UNLOCK` 未设为 `0`；解锁只影响本地显示，需要刷新页面（或重新进对局/角色界面）后生效；页面内可在控制台查看 `window.__MS_UNLOCK_STATS`。

**Q: 某个 probe 脚本从 `tests/` 运行报路径错误？**
A: 这些探针原本在根目录、用相对 `__file__` 的层级算项目根；归档到 `tests/` 后路径层级变了。把它们临时拷回根目录运行，或按实际情况修改脚本里的 `ROOT` 级数。

**Q: 想改策略/参数怎么做比较稳？**
A: 参考 `docs/ARCHITECTURE.md` 的工作流：小改动先写/跑探针 → 离线同牌山配对评估 → 通过后再上桌；不要直接热改线上参数（账户风险与成绩波动大）。

**Q: 免责/封号风险？**
A: 使用第三方工具违反雀魂用户协议，可能被永久封禁。本项目仅为学习/研究用途，风险自担。
