# 文档索引

| 文档 | 内容 |
|---|---|
| [01_主程序与协议拦截.md](01_主程序与协议拦截.md) | `日麻记牌器增强版.py` 的模块结构、启动/运行流程、`majsoul_interceptor.py` 协议拦截、浮窗、配置 |
| [02_引擎接入_Mortal与akochan.md](02_引擎接入_Mortal与akochan.md) | 双引擎架构：akochan（默认）与 Mortal v4（mortal_pipe / libriichi / vendored），权重放置与参数 |
| [03_自动匹配与连接自愈.md](03_自动匹配与连接自愈.md) | `match_flow*.json`、`match_frames.json`、直达帧、局间预防刷新、重连心跳/断线看门狗 |
| [04_本地解锁皮肤与装扮.md](04_本地解锁皮肤与装扮.md) | `majsoul_local_unlock.js` 原理、开关、可配置项与免责声明 |
| [05_牌谱与Mortal表工具链.md](05_牌谱与Mortal表工具链.md) | 抓牌谱 → 解码 mjson → mortal_table → 审计/排名/回放/diff 工具 |
| [06_离线研究与评估.md](06_离线研究与评估.md) | `oppnet*`、`hoad_h0`、`majsoul_south`、`search_mvp` 研究脚本与评估报告清单 |
| [07_探针与测试.md](07_探针与测试.md) | 行为级探针/回归测试、根目录 probe 脚本、`.workbuddy/tools` 工具集 |
| [08_目录文件说明.md](08_目录文件说明.md) | 仓库目录树与各目录/重要文件用途 |
| [09_FAQ与排障.md](09_FAQ与排障.md) | 权重/登录/540 配额/路径/常见问题 |

其他：
- `docs/ARCHITECTURE.md` — 开发与研究的完整工程笔记（r57 → r67.78 迭代、实验数据、结论与踩坑记录；内容很长，作为技术档案）
- `docs/使用说明.txt` — 主程序用户手册
- `docs/何切.txt` / `docs/日麻学.txt` / `docs/厂风.txt` / `docs/碰牌逻辑.txt` — 何切/牌效评分与规则设计笔记
- `docs/测试场景参考库.md` — 探针测试场景参考
- `docs/诊断报告_20261020_两局分析.md` — 一次实盘诊断记录
- `docs/mjai转换使用说明.txt` — mjai 牌谱格式说明
