
# JIT 架构与排查路由

本文件不维护 SDK 内部 Python/C++ 源码路径与类映射副本（避免与已安装 `zltquant` wheel 版本漂移），也不绑定开发机绝对路径。

## 按问题查阅当前 Wheel 文档

- **公开入口与导出 API**：`../../docs/api/zltquant/jit/api.md`
- **类封装与上下文对象**：`../../docs/api/zltquant/jit/class-usage.md`
- **运行时链路与 C ABI 边界**：`../../docs/api/zltquant/jit/runtime-architecture.md`
- **Runner / 因子编译约定**：`../../docs/api/zltquant/jit/runner-factor.md`
- **加载失败排查与验收清单**：`../../docs/api/zltquant/jit/validation.md`

## 通用排查顺序

1. 先核对策略使用的导入路径与符号是否属于当前 wheel 文档声明的公开 API。
2. 核对回调签名、行情视图消费顺序与数据类型是否满足 JIT 编译要求。
3. 若涉及 C ABI / 结构体布局或加载报错，对照 `runtime-architecture.md` 与 `validation.md` 逐步定位。
4. 若怀疑是交易下单或状态对象接口差异，核对 `class-usage.md` 与 `api.md` 中的当前版本契约。
