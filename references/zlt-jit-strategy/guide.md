本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT JIT 策略

## 定位当前 SDK 文档

已在本技能处理专项文档时，按下述顺序定位当前 wheel 文档，不先枚举环境变量、用户目录或安装盘，也不要求加载兄弟技能。

1. 优先复用当前任务已经确认的 runtime 安装根或有效 docs 联接（`../../docs/` 以技能根目录为锚点；独立安装或 `references/<skill-name>/` 嵌套技能不可机械拼接）。
2. 仍缺安装根时，只读取 `ZLT_CLIENT_ROOT`；仍缺失时才按当前宿主做一次只读诊断：

优先使用支持 `state` 的已选 CLI 运行 `state --sections runtime` 获取 `installRoot`/`docsPath`；旧版或未设置时，仅在当前提供方实际有只读 runtime doctor 时按其 schema 获取安装根；这是文档定位所需诊断，不是业务前置放行。不直接调用 reg.exe；缺少能力时报告文档定位缺口。

3. 优先直接使用 `state`/runtime 回执给出的 `docsPath`；缺该字段时，Windows 在安装根后拼接 `python/Lib/site-packages/zltquant/ZLTQuantSkills/docs`，macOS/Linux 在 `<root>/python/lib/python*/site-packages/zltquant/ZLTQuantSkills/docs` 下定位，再接 `../../docs/` 后的相对路径验证并读取（纯查文档不要求远程鉴权）。
4. 目标缺失或文档树不可用时仅在该 wheel 文档目录内查找或如实报告缺口，不猜盘符、不扫描其他 Python、不联网替代，也不将临时路径写入工作区记忆；参数与日期约束逐字段保留，宿主安全拒绝即停止。

## 先读什么

按任务选择最小文档集，直接读表里的目标文档（本 skill 不抄录 SDK 导出清单或内部源码路径，避免与已安装 wheel 版本漂移）：

| 任务 | 读取 |
|---|---|
| JIT 文档总览与入口导航 | `../../docs/api/zltquant/jit/index.md` |
| 新写 JIT 策略或查公开 API | `../../docs/api/zltquant/jit/README.md`、`../../docs/api/zltquant/jit/api.md` |
| 面向对象封装与上下文状态读写 | `../../docs/api/zltquant/jit/class-usage.md` |
| Runner / cfunc 因子执行与编译约定 | `../../docs/api/zltquant/jit/runner-factor.md` |
| 找示例或迁移普通策略热路径 | `../../docs/api/zltquant/jit/examples.md` |
| 查运行时链路与 C ABI 边界 | `../../docs/api/zltquant/jit/runtime-architecture.md` 和 `references/jit-code-map.md` |
| 做验收或排查加载失败 | `../../docs/api/zltquant/jit/validation.md` |

## 编写纪律

1. **先读文档再写代码**：禁止凭记忆猜测 JIT 导入路径、装饰器、行情数组读取方式、上下文或下单接口；严格以当前 wheel 的 `api.md`、`class-usage.md` 与 `examples.md` 为准。
2. **避开 legacy / 内部兼容旧名**：凡文档标注为仅旧指标注册链路或 Runner 内部兼容的名称，不得作为新事件策略公开 API 使用。
3. **热路径数据与数值护栏**：仅使用当前 bar 及之前可见的历史数据；在查询下一标的或下单前先消费完当前借用视图；做好样本长度不足、`NaN`、零/负价格与总资产有效性检查。
4. **忠实保留策略语义**：普通策略改写为 JIT 时，保留原标的集合、信号窗口、清仓顺序与仓位分配口径，不擅自删减条件或改用动态未受支持容器。

## 和字段因子路径的边界

字段因子（`cfunc` factor）用于将复杂窗口信号注册为普通字段，不是事件驱动交易策略入口。用户要创建、计算、检测因子或实现复杂窗口 / 截面信号时，切换到 `../zlt-factor-research/guide.md`；只查普通 API 精确签名时切换到 `../zlt-api-reference/guide.md`；直接按条件产出股票名单时切换到 `../zlt-stock-screener/guide.md`。

## 参考

- `references/jit-code-map.md`
