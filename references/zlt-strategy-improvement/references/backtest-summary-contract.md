# `scripts/backtest_summary.py` 摘要脚本契约

脚本只读回测 CSV、`strategy_user.log` 和证据文件元数据，依赖 Python 标准库。自动尝试 `utf-8-sig` → `utf-8` → `gbk` → `gb18030` → `cp936` 解码，顺序与脚本里的 `ENCODINGS` 一致。实测回测产物 CSV 全是 UTF-8（带 BOM），GBK 分支只是旧产物与 `strategy_user.log` 的兜底，不要把它当默认口径。所有列按规范化中文表头匹配，不允许按位置读列。

## 调用参数

| 参数 | 必填 | 说明 |
|---|---|---|
| `--backtest-dir <path>` | 条件必填 | 回测运行目录；自动读取 `log/zlt_backtest_profit_detail.csv`、`zlt_entrust.csv`、`zlt_daily_position_profit.csv`、`strategy_user.log` 和 `results/results.db` |
| `--backtest-id <id>` | 目录模式必填 | MCP 返回的真实回测 ID |
| `--csv-detail <path>` | 条件必填 | CSV 模式的收益明细；不用 `--backtest-dir` 时必须与另两项一起提供 |
| `--csv-entrust <path>` | 条件必填 | CSV 模式的委托明细 |
| `--csv-position <path>` | 条件必填 | CSV 模式的每日持仓 |
| `--strategy-log <path>` | 否 | CSV 模式下的 `strategy_user.log` |
| `--results-db <path>` | 否 | CSV 模式下的 `results.db` |
| `--compact` | 否 | stdout 只输出指标、成交数、证券数、交易日持有期直方图、期末持仓、失败分类、门禁和证据路径；与 `--output-json` 同用时，落盘文件仍是完整摘要 |
| `--max-examples <n>` | 否 | 每类示例上限，默认 5 |
| `--tradesetting <path>` | 强烈建议 | `.vscode/tradesetting.json`。两个用途：填充 `effective_config` 成本配置快照（不验证初始化覆盖后的生效值）；并在收益明细缺「总资产」列时用 `initial_capital` 兜底 |
| `--initial-capital <float>` | 否 | 只覆盖初始资金兜底，优先级高于 `--tradesetting`；不产生 `effective_config` |
| `--output-json <path>` | 否 | 将完整摘要 JSON 保存到 `<strategy_workspace>\analysis\summaries\<backtest_id>_summary.json` |
| `--output-md <path>` | 否 | 可选调试输出；仅保存 `report_markdown` 摘要快照，不作为完整分析报告或质量门禁输入 |

省略 `--tradesetting` 会让摘要缺少 `effective_config`，HTML 报告的成本假设随之退回「配置未捕获」，只能照抄调用方申明的费率，无法对账。`tradesetting.json` 会被之后的回测覆盖，事后补读拿到的可能是另一次回测的配置，所以这份快照必须在生成摘要时一起取。字段与单位见 `summary-schema.md`。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | 成功，stdout 是 `ok == true` 的 JSON |
| 1 | 证据不足（CSV 缺必备列 / 数据行为空 / 全部编码均无法解码），stdout 仍是 JSON，含 `reason` |
| 2 | 调用错误（文件不存在等），stderr 给出原因 |

## 调用模板

直接读取回测运行目录，供回测完成后的快速验收：

```text
<python> <skill_dir>/scripts/backtest_summary.py \
    --backtest-dir <backtest_run_dir> \
    --backtest-id <RN-id> \
    --compact \
    --output-json <strategy_workspace>/analysis/summaries/<RN-id>_summary.json \
    --max-examples 5
```

stdout 保持 compact，供 Agent 快速验收；`--output-json` 写出的完整摘要直接供 `report_html.py` 使用，不要为生成 HTML 再解析一次 CSV。`analysis_gate.status=blocked` 时停止收益解读；`review_required` 时先核对未分类日志或证据缺口。`open_positions.count` 以末日持仓 CSV 为准；`unclosed_buy_lots` 只是委托 FIFO 配对结果，两者不一致时必须保留 warning，不得强行改成相同。

已导出 CSV 三件套并需要完整分析/归档时：

```text
<python> <skill_dir>/scripts/backtest_summary.py \
    --csv-detail   <strategy_workspace>/csv-data/BT-<id>_detail_<ts>.csv \
    --csv-entrust  <strategy_workspace>/csv-data/BT-<id>_entrust_<ts>.csv \
    --csv-position <strategy_workspace>/csv-data/BT-<id>_position_<ts>.csv \
    --tradesetting <strategy_workspace>/.vscode/tradesetting.json \
    --output-json  <strategy_workspace>/analysis/summaries/BT-<id>_summary.json
```
