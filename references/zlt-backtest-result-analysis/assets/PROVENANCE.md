# assets/ 产物来源与校验

本文件记录报告渲染资源的维护源。唯一维护源位于
`skills/zlt-backtest-result-analysis/assets/`；本文件同步到其他技能时只传递来源契约，
不表示该技能也携带全部校验副本。换件必须连同本文件一起改：记版本、上游 URL 与
SHA-256，`ci.tests.test_report_html` 会逐个核对。这套仪式沿自 `mcp/PROVENANCE.md`
（该目录已于 2026-08-31 随 MCP 改走 npm 而退役）。

## 品牌资产（第一方）

两个都取自插件仓 `packages/claw-host/out/views/images/`。**那棵树是受保护的交付资产
（views 由李扬交付），本仓只读取、从不写回**；这里放的是唯一一组派生校验副本。

| 维护源文件 | 上游 | SHA-256 | 字节数 |
| --- | --- | --- | --- |
| `zlt-wordmark.png` | `logo-r-c.png`（3217×569）等比缩到 660×117 | `778F296FE7A1B632BCF904B1B7A69164B47DF60C1E6F44B0F2F3F0D228D4A399` | 22,673 |
| `zlt-glyph-64.png` | `zlt-bg-icon-64.svg` 里嵌的那张 64×64 PNG | `A037C65D169E5AF8E030758FC029833FDABE06FE9757883B4DE5076DCB90D1B3` | 4,583 |

字标是**完整字标**（红蓝标记 + 「智量通科技」蓝色字样），用在报告报头；标记是同一套
里的单独图形，用在页脚。`report_html.py` 内嵌两者的精确 base64 字节，运行时不读取这些
PNG 文件。canonical 构建主动排除这两个 PNG，避免 SkillHub 上传时提示禁止二进制文件；
源码仍保留校验副本。不要因此搜索副本、生成占位图或修改安装目录。

只有 `zlt-backtest-result-analysis/assets/` 保留这两个 PNG 校验副本。同步到
`zlt-run-backtest-from-workspace` 的 `report_html.py` 继续使用内嵌字节，不复制 PNG。

两处刻意的处理：

- **字标缩到 660px。** 报头只占 38px 高，3217px 原件 base64 进 HTML 是 230 KB 的纯浪费；
  660px 留了近 2x 余量，压到 22 KB。
- **不用那个 `.svg`。** `zlt-bg-icon-64.svg` 是 Pixelmator 导出的壳：里面是同一张 PNG
  嵌了两遍（其中一张 `visibility="hidden"`），12,649 字节里一半是废的。直接取里面
  那张 PNG，4,583 字节，像素完全一致。

配色以字标为准，并与插件仓 `packages/shell-ui/src/styles/tokens.css` 对过：
logo 蓝 `#1B469A`、logo 红 `#D62C26`、ink `#231916`。

## `echarts.common.min.js` —— 图表库（第三方）

| 项 | 值 |
| --- | --- |
| 上游 | npm `echarts@5.5.1`，取自 registry.npmjs.org 官方 tarball 的 `dist/echarts.common.min.js` |
| npm tarball integrity | `sha512-Fce8upazaAXUVUVsjgV6mBnGuqgO+JNDlcgF79Dksy4+wgGpQB2lmYoO4TSweFg/mZITdpGHomw/cNBJZj1icA==` |
| npm tarball shasum | `8dc9c68d0c548934bedcb5f633db07ed1dd2101c` |
| 本文件 SHA-256 | `66F17003724D5B6C4C2348B907290AFE98363C6E7BEB4A594FDB616F00496D55` |
| 字节数 | 662,026（纯 LF，零 CRLF） |

取件方式（可复现）：

```powershell
npm pack echarts@5.5.1 --registry https://registry.npmjs.org
tar -xzf echarts-5.5.1.tgz
# package/dist/echarts.common.min.js 即本文件
```

## 为什么是 `common` 而不是 `simple` 或完整版

2026-08-30 实测三个 build 里各组件的出现频次（偶然提及 vs 真正打包）：

| build | 体积 | dataZoom | toolbox | markLine |
| --- | --- | --- | --- | --- |
| `echarts.simple.min.js` | 457 KB | 4（仅提及） | 5（仅提及） | 3（仅提及） |
| **`echarts.common.min.js`** | **647 KB** | **72** | **19** | **13** |
| `echarts.min.js` | 1007 KB | 72 | 24 | 13 |

`simple` 没有 dataZoom，一条 1128 交易日的净值曲线不能缩放就只是一张糊图；完整版
多出来的 360 KB 是 visualMap / 地图这些本报告用不到的东西。`common` 是够用的最小档。

## 字节保真

本目录自己的 `.gitattributes` 用 `* -text` 钉住全部资产，它是唯一必须随产物一起发布的
规则：无论整棵技能树进入哪条 lane，规则都会跟着本目录落地。仓库根与
`ci/static/.gitattributes` 的路径规则只是源仓和 master lane 的冗余保险，不能替代这里。
2026-08-31 Build 11873 实测过遗漏目录内规则的后果：master clone 里的
`echarts.common.min.js` 是 662026 B、与 provenance 一致；同一次构建的 docs-from-sdk clone
被 `core.autocrlf=true` 把 45 行 LF 换成 CRLF，变成 662071 B。字节一变，本页哈希就失效。

## 为什么入库而不是走 CDN

`report_html.py` 把本文件**内联**进输出的 HTML，产出单文件、离线可开。研报是交付物：
会被拷进共享盘、发邮件、在没有外网的机器上打开。2026-08-28 那份手写研报从
https CDN 加载 ECharts，在上述任一场景里都是白页。
