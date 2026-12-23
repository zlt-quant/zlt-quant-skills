平台因子管理、计算、检测、查值与笔记仅在当前工具列表实际提供 `factor_*` 能力时执行；缺少时说明能力缺口，不推断原因。经 SDK `get_factor` 读取已有因子与查文档不依赖平台因子工具。

本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT 因子研究

## 先判云端只读还是本地引擎

- **云端因子库只读查询（免装本地引擎，不查/不装 ClientLite）**：查询公网已上架生产因子目录、按周期/基准/组合方式筛选并按 IC/IR/收益/换手排序的跟踪报告矩阵、传统跟踪列表或完整检测报告时，走 MCP 工具 `cloud_discover`（`resource="factors"`，独立 CLI 走 `cloud factors published` / `matrix` / `tracks` / `detect-detail`），公网因子库默认免登录即可只读查询，具体参数与枚举以工具/帮助自身说明为准。
- **云端「我的因子」只读查询（免装本地引擎）**：查询当前账号云端个人因子的列表、详情、版本、源码文件、成功计算数据记录与分页因子值时，走 MCP 工具 `cloud_discover`（`resource="my_factors"`，独立 CLI 走 `cloud factors my-list` / `my-detail` / `my-versions` / `my-files` / `my-read-file` / `my-records` / `my-values`），按需使用有效账号/云端凭据。
- **只读与渠道边界**：上述云端工具仅支持只读查询（不支持云端创建/改源码或触发计算）；若桌面端未直接展开该工具先按宿主工具搜索检索，若当前环境（如 `core` 或券商隔离渠道）未暴露则如实说明缺口，不硬调也不降级为引导安装本地引擎。
- **本地自建、计算、检测与策略复用（需本地引擎）**：需要新建/编辑自定义因子源码、跑本地计算或增量计算、发起 IC/分层检测、保存研究笔记或在策略里调用 `get_factor` 时，按下方本地工作流走 `factor_*` 与已安装 SDK。

## 解释已有结果与修订笔记

先从原结果区分“本次读到的值”“记录中转述的解释”和“尚缺的定义”。数值相同、量级、名称或某次实测不能替代字段口径。只更正当前证据足以支持的部分；涉及复权、跨证券／跨日期比较或计数含义而缺少对应定义和序列时，保留未知，不给确定的可用性结论。

先按记录区分程序简报、CLI 封装层判断和原始接口返回；字段出现在结果中，不足以证明它是原生接口标签。旧笔记里的接口行为和上游解释保留采样时点，当前未复验的部分写明未确认。用户仅要一段修订稿时，保留原记录数据，只交付需要替换的一段及必要能力限制，不复述整篇笔记。

## 定位当前 SDK 文档

已在本技能处理专项文档时，按下述顺序定位当前 wheel 文档，不先枚举环境变量、用户目录或安装盘，也不要求加载兄弟技能。

1. 优先复用当前任务已经确认的 runtime 安装根或有效 docs 联接（`../../docs/` 以技能根目录为锚点；独立安装或 `references/<skill-name>/` 嵌套技能不可机械拼接）。
2. 仍缺安装根时，只读取 `ZLT_CLIENT_ROOT`；仍缺失时才按当前宿主做一次只读诊断：

优先使用支持 `state` 的已选 CLI 运行 `state --sections runtime` 获取 `installRoot`/`docsPath`；旧版或未设置时，仅在当前提供方实际有只读 runtime doctor 时按其 schema 获取安装根；这是文档定位所需诊断，不是业务前置放行。不直接调用 reg.exe；缺少能力时报告文档定位缺口。

3. 优先直接使用 `state`/runtime 回执给出的 `docsPath`；缺该字段时，Windows 在安装根后拼接 `python/Lib/site-packages/zltquant/ZLTQuantSkills/docs`，macOS/Linux 在 `<root>/python/lib/python*/site-packages/zltquant/ZLTQuantSkills/docs` 下定位，再接 `../../docs/` 后的相对路径验证并读取（纯查文档不要求远程鉴权）。
4. 目标缺失或文档树不可用时仅在该 wheel 文档目录内查找或如实报告缺口，不猜盘符、不扫描其他 Python、不联网替代，也不将临时路径写入工作区记忆；参数与日期约束逐字段保留，宿主安全拒绝即停止。


## 工作流

1. 用 `factor_inspect`（`view="categories"`）取一个 `leaf=true` 的分类，再用 `factor_manage`（`action="create"`）建因子；查已有自建因子的 `workspacePath` 用 `factor_inspect`（`view="list"`，`view="detail"` 不返回目录路径；legacy/系统因子可能不含 `workspacePath`），修改元信息用 `factor_manage`（`action="update"`）。若服务端返回因子服务未启用或 Linux 需先执行 `runtime prepare-data`，如实报告并停止，不私自切换运行时。
2. **先读创建返回的 `workspacePath` 下的源码骨架。** 它是服务端按当前 SDK 现生成的，加载器要求的结构都已经在里面。**但只有 `name` 跟着因子名走**：`max_window` 恒为 5、`dependencies` 恒为 `["close"]`、`calc` 恒为对窗口求均值，这三样都要按因子语义自己改。改的时候**只动计算逻辑，保留骨架的其余结构**——不要照文档或记忆重写整个文件。
3. **`calc(self, data)` 每次调用只产出一个截面，返回值必须是 index=证券代码 的 Series。** 入参 `data[字段]` 是一张 index=时间（长度 `max_window`）、columns=证券 的 DataFrame，引擎只采用最后一行。所以要在窗口上降维，不要返回整帧：N 日动量写 `close.iloc[-1] / close.iloc[0] - 1` 并把 `max_window` 设成 N+1。`close / close.shift(N) - 1`、`.rolling()`、`.diff()` 返回的都是 DataFrame，**计算不会当场拒绝，而是一路跑到数据拉完才以 `'DataFrame' object has no attribute 'to_frame'` 失败**，白等一轮。骨架里的 `close.mean()` 能跑，是因为它正好把窗口降成了 Series，不是因为整帧运算可用。这条契约在 factor 文档的 `calc(data)` 参数表和返回值表里也写着。
4. 骨架的形态不够用、要查依赖字段、或者要在策略里读因子值时，才读 wheel 文档：`../../docs/api/zltquant/api/functions/factor.md`。**那是一个一次 `read` 读不完的单文件，中段是大字段表，到输出上限就静默截断，且截断点之后的小节直接看不见（查询接口就在靠后的位置）**：先 `grep -n '^## '` 列出小节，再按 offset 定点读，不要顺序通读。**定位用 `^## ` 行号或唯一符号名，别 grep 常见英文词**——那张字段表有几百行 `return_*` / `close_*` / `inc_*`，`return`、`close` 这类词翻出来全是表格行；`ExampleMomentum10` 这种唯一符号名则可以直接搜。示例以当前 wheel 内容为准，照抄之前先拿第 3 条的契约核一遍。
5. 计算、等待、检测、查值的裸名与顺序以各工具 schema 和当前 `cliUsage` 为准：计算启动用 `factor_calculate`（全量 `mode="full"` / 增量 `mode="incremental"`），检测启动用 `factor_detect`，结果与查值用 `factor_results`（`view` 支持 `calc_history` / `calc_latest` / `calc_detail` / `values` / `detect_history` / `detect_detail`），停止计算或检测用 `task_control`（`kind="factor_calculate"` / `"factor_detect"`），等待或单次检查运行态用 `task_wait`（`kind="factor"`，`mode="wait"` / `"peek"`）。当前 CLI 已托管因子启动后的等待时保持同一命令存活，终态已返回就不再调用 `task_wait`。原生 MCP 或旧 CLI 仅返回启动回执时，对原 `executionId` 等待；中断/未知时保留它及 calculate/detect 记录 ID，检查原任务，不重新提交启动。成功计算后再用其真实记录查值和检测，不把启动回执或文件存在当成成功。
6. 需要使用因子的经典策略模板时，调用 `strategy_list`（`kind="templates"`）；只有用户选定模板后才调用 `strategy_manage`（`action="create"` 并传 `templateItemVal`）。需要 JIT 策略示例时，切换到 `../zlt-jit-strategy/guide.md`。

## 已有检测、研究笔记与快照

已有检测只读 `factor_results`（`view="detect_detail"`），不为说明结果重算／重检。当前 CLI 若返回 `cliFactor.state=ready`，简要交付和笔记底稿使用程序证据简报；更深入的问题才沿已返回的 `availableReportSections` 定向传 `reportSections` 取证。`verifyPassed` 必须结合阈值应用状态解释，中性化未启用时的零缺失计数不证明数据齐全。预热、复权、历史成分、样本外和成本口径没有本次依据就保留未知，不从统计指标反推日期数或把现有zscore再次作为新信号。

笔记新建可用 `factor_manage`（`action="save_note"`），列表／正文分别用 `factor_inspect`（`view="notes"` / `"note_detail"`）。修改原笔记需要当前工具明确支持按 noteId 更新；缺少时停止这条修改路径并交付修订稿，不猜参数或内部接口。更正备注需说明引用的原笔记，沿用原检测关联，且符合用户允许的保存方式；不能把新笔记说成已更新原笔记。

读取当前产物和验证历史快照是两个结果。记录关联ID、重复读取一致或原生checksum相同均不自动证明不可变；未知checksum算法不能用单文件SHA替代。接口未提供快照读取／校验契约或明确 `immutableSnapshotVerified=false` 时如实说明，保留现有产物，不通过重算来试探覆盖行为。

## 策略内高级窗口与截面计算

用户要在策略里临时计算序列、截面或复杂窗口信号，而不是创建平台持久因子时，使用安装 SDK 提供的数据引擎能力：

- 用 `DataEngine` 组织股票池、字段和时间推进；每个回调先以 `engine.advance(context.current_dt)` 对齐当前可见时点。
- 单股票临时时间序列用 `ZVector`；多股票当前截面用 `Section`；多股票单字段历史窗口用 `Panel`。
- 多处复用或需要批量导出的简单指标用 `Formula`；复杂窗口核用 `DataEngine.add_cfunc_factor()`，它注册的是独立字段因子，不是事件策略入口，也不是 Formula 语法。
- 批量筛选优先 `engine.select()`，不要逐股票 Python 扫描。zltlib 未覆盖的查询、调度和交易仍使用 `zltquant`，`get_price` 不是废弃接口。
- 精确签名与字段列表从 `../../docs/api/zltlib/` 选择对应文档核对；不要根据内部 Provider、DataCube、pybind 或 C++ 名称猜用户 API。

## 容易踩空的连接

- **数据覆盖检查不含预热。** `data_inspect`（`views=["range"]`）说某区间已覆盖，只说明该区间本身有数据；计算还会在起始日之前多取一段历史做预热，那部分可能仍要现下。实际范围和预热需求须在授权内；进度为 0 时按真实阶段、日志与工具的 nextAction 判断，不仅凭百分比断言正常或卡死，也不自行重发任务。
- **产物存在不等于因子值正确——这是两件事，都要办，但不能混着说。** ①**产物证据一定要给**：计算成功后调一次 `factor_results`（`view="values"`），把 `artifact` 里的文件数与字节数写进报告。只报 `status=2` 不够，那是任务终态，不是产出落地的证据。当前 CLI/MCP 的 `factor_results`（`view="values"`）支持单日 `tradeDate` 或 Parquet 区间 `startDate`/`endDate` 与 `stockCodes` 过滤；当返回 `verdict='values-returned'` 时直接引用 `rows` 与 `artifactRead`（不以原生 `metadata` 的历史 `EDMS`/0 行标签覆盖 `artifactRead`/`rows`）；仅 `verdict='artifact-only'` 才表示当前仅确认产物存在而读不出明细（属于接口/产物读取限制，不是因子为空）。②**有效性判断一定不给**：文件数和字节数**不得**表述成「因子算对了」。要判断计算逻辑写对没有，只能跑一次因子检测看 IC 是否非退化；用户只要求「算一下」时不必自己补检测，但那就**一个字都不要说因子有没有效**。
- **要读因子值，按用途选最短通路**：①**单日或区间明细查值**：优先直接调 `factor_results`（`view="values"`），不建策略不跑回测；②**策略内使用**：回测/策略里直接调 `get_factor`（受日线 T-1 可见边界约束）；③**多日自定义统计分析**：优先用当前 CLI 的 `research exec` 执行只读脚本（`--mode sdk` 自动完成研究初始化、关闭静默自动下载且要求 `--end-date` 早于北京时间当日；Linux x64 ClientLite 需先完成 `runtime prepare-data`；旧版 CLI 再手动 `from zltquant.zlt_research import init_research`，未初始化直接调 `get_factor` 可能崩溃）。分类参数传分类**名称**（非 `CAT_` id），不要解析私有 MDZ 文件。
- **先核实价格字段口径，再比较因子值**：按当前 SDK 文档、因子 `dependencies` 及实际序列核对复权与单位，不凭字段名或单点比值猜测；证据不足时如实说明。
- **已有因子直接复用，但须自补新股窗口保护**：已算好的因子用 `get_factor` 读取而非重算；但因子引擎对有效历史不足 `max_window` 的新股照样出值，必须在策略/筛选侧按上市日期或有效 K 线根数显式过滤。
- **已有产出的因子不可向前换更早区间**：起始日早于历史末日会被引擎拒绝并清空既有产出且不可逆（新版 CLI 已前置确定性拦截），如需计算更早区间必须新建因子；向后追加从历史末日或之后开始即可（全新未算过的因子任意区间均合法）。
