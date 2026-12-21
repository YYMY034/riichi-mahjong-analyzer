# 05 牌谱抓取与 Mortal 表工具链

工具位置：`.workbuddy/mortal/lab/`、`.workbuddy/mortal/`（均为 Python 脚本，工作目录建议为项目根目录）。

## 1. 抓牌谱（雀魂协议 `fetchGameRecord`）
- `lab/fetch_records.py`：列出账号牌谱记录（写 `logs/paipu/index.jsonl`）并抓取缺失的 `.bin` 到 `logs/paipu/`。常配合 `--list-only` 只刷新索引。
- `lab/fetch_list_meta.py`：通过 `fetchGameRecordListV2` 获取更详细牌谱列表元数据（含玩家名次/段位等）。
- `lab/fetch_n.py`：按队列批量抓（`--queue`、`--limit`）；`lab/fetch_one.py`：单局抓取（带重试/等待）。
- 注意：需要 `browser_data/` 登录态（首次用主程序扫码）；且雀魂对 `fetchGameRecord` 有配额限制（超限返回 `code 540`，连续大量抓取会触发）。
- 原始数据：`logs/paipu/{uuid}.bin`；索引：`logs/paipu/index.jsonl`。

## 2. 解码全明牌事件流
- `lab/decode_paipu.py --src logs/paipu --out logs/paipu/mjai`：
  把 `.bin` 解成 `.mjson`（mjai 风格 JSONL：`start_kyoku` 四家手牌、`tsumo`/`dahai`/`chi`/`pon`/`kakan`/`ankan`/`reach`/`hora`/`ryukyoku` 等事件）。
- 格式参考 `docs/mjai转换使用说明.txt`。

## 3. 冻结 S42 逐手 Mortal 表
- `lab/mortal_table.py --src <mjson目录> --out <add.jsonl> --summary <add.json>`：
  用冻结 S42 权重（默认 `.workbuddy/mortal/weights/s42-inference.pth`）对每局每位玩家每步计算 `actual / mortal / agree / mortal_type / top(Q)`；
  生成 `logs/paipu/mortal_table.jsonl`。
- `oppnet_search/merge_table.py <add.jsonl> <tag>`：增量合并到主表，自动备份旧表并校验 UUID 不重叠。
- 相关：`rank_weights.py`（比较权重在人类牌谱上的同意率）、`accept_replay.py`（实盘接受度回放）、`audit_my_paipu.py`（分房复盘/放铳归因）、`data_scan.py` 等。

## 4. 出牌间隔 dt 影子采集与两层校验
- `.workbuddy/tools/lag_reader.py`：由拦截器事件流统计舍牌→下一事件的服务端时间差 dt（`lag_reads_*.jsonl` 卡顿记录 + `dt_shadow_*.jsonl` 全量影子记录；`ZSMJ_DT_SHADOW=0` 关闭影子）。
- `.workbuddy/mortal/eval_dt_shadow.py`：对 `dt_shadow` 与全明牌 mjson 做对齐、物理真值（可碰/可吃/荣和）、Mortal 临界手对账；输出 markdown/json 报告。
- `.workbuddy/mortal/eval_lag_reads.py`：旧版读卡顿统计评估。

## 5. 常用命令
```bash
# 刷新索引（需要浏览器登录态）
python -I .workbuddy/mortal/lab/fetch_records.py --out logs/paipu --list-only
# 抓缺失的 .bin（可按队列/限量）
python -I .workbuddy/mortal/lab/fetch_n.py --out logs/paipu --limit 60
# 解码
python -I .workbuddy/mortal/lab/decode_paipu.py --src logs/paipu --out logs/paipu/mjai
# 生成 Mortal 表（新建局），再合并
python -I .workbuddy/mortal/lab/mortal_table.py --src <新局mjson目录> --out logs/paipu/mortal_table_add.jsonl --summary logs/paipu/mortal_summary_add.json
python -I .workbuddy/mortal/oppnet_search/merge_table.py logs/paipu/mortal_table_add.jsonl 20261221
```
