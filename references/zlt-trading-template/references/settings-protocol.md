# 独立HTML与平台宿主通信

本协议来自随包来源版本，接入前核对目标平台是否支持。HTML不持有Token、策略目录、节点地址或账户凭据，不直接调用HTTP或IPC；由宿主绑定资源、身份、权限和保存位置。

## 页面统一调用

`postMessage`是浏览器固定方法名，负责窗口之间发消息，不是文件保存API。业务代码统一使用模板定义的`settingsApi`，无需重复拼装会话和请求字段：

```js
const current = await settingsApi.read();
await settingsApi.save(config); // config是完整配置对象，不是JSON字符串
await settingsApi.close();      // 可选：保存成功后请求宿主关闭
```

`settingsApi`是模板自己封装的对象，不是浏览器或平台自动注入的全局接口。随包骨架同时通过`window.settingsApi`暴露它。宿主协议不要求这个变量名；旧模板的`strategySettingsApi`或`settingsHost`属于同协议的其他封装，不需要为名称变化修改宿主。

仓库文档旧示例是`strategySettingsApi.save({settingsJson:JSON.stringify(config)})`，其包装层接受字符串载荷。这里的新包装层`settingsApi.save(config)`接受对象并在内部序列化。不要混用两种参数，否则会多包一层或存错内容。

## postMessage两个参数

```js
window.parent.postMessage(message, '*');
```

第一个参数`message`是可序列化的消息对象；第二个参数是目标窗口来源。本协议适配沙箱iframe使用`"*"`，接收方仍须验证消息来源、会话、请求和资源权限。

实际保存消息由包装层生成：

```js
window.parent.postMessage({
  type: 'strategy-settings-request',
  sessionId,                   // 宿主初始化时给出，不由策略猜测
  requestId: String(++sequence),// 本页每次请求唯一
  operation: 'save',
  payload: {
    settingsJson: JSON.stringify(config)
  }
}, '*');
```

| 字段 | 含义 |
| --- | --- |
| `type` | 固定消息类型，宿主据此识别协议 |
| `sessionId` | 当前设置会话，取宿主init |
| `requestId` | 匹配本次应答，不能每次写死同一个编号 |
| `operation` | `read`、`save`、`close` |
| `payload` | save仅含`settingsJson`字符串；read/close为`{}` |

业务层传完整对象→包装层序列化并发postMessage→宿主绑定目标并保存→按请求编号返回成功或失败。postMessage本身不会写JSON文件。

## 消息流

| 方向 | 消息 |
| --- | --- |
| 页面→父窗口 | `{type:"strategy-settings-ready"}` |
| 父窗口→页面 | `{type:"strategy-settings-init",sessionId,context}` |
| 页面→父窗口 | `{type:"strategy-settings-request",sessionId,requestId,operation,payload}` |
| 父窗口→页面 | `{type:"strategy-settings-response",sessionId,requestId,ok,data,error}` |

- 注册监听后才发送ready；顶层独立打开不发送，保持只读预览。
- `context.editable === true` 仅表示宿主允许编辑；`resourceType`用于展示，不据它自行推断写入路径。保存目标由宿主绑定。
- `operation`为`read`、`save`、`close`。read/close的payload是`{}`；save是`{settingsJson: JSON.stringify(完整配置)}`。
- sessionId取初始化消息；requestId每次唯一。接收消息必须验证`event.source === window.parent`、会话和未完成请求，不接受其他窗口响应。
- 沙箱可能是opaque origin，协议中postMessage的目标使用`"*"`；这不代替source/session核验，也不表示宿主可以省略资源权限校验。
- read成功的data为`{configExists:boolean,settingsJson?:string}`。不存在可用默认值；存在就必须解析JSON对象并校验，空字符串也算错误，不能当不存在。
- `ok:false`时展示`error.message`；超时提示失败并保留草稿，不自动重试save。
- 保存完整参数替换本资源JSON，成功后显示已保存或按宿主约定关闭。不启动/停止策略，不改历史快照。

## 状态与只读

未初始化、读取中、读取失败、请求中时禁用保存；只有编辑授权和成功读取后才允许保存。保存期间不重复提交。读取后再回填所有字段，不能把初始默认值覆盖宿主现有参数。

模板市场预览、标记版本和历史快照只读；用户复制到自己的策略后，宿主赋予编辑权限才可保存。只读权限必须由宿主再次校验；隐藏按钮不是安全边界。

配置保存通常下次启动读取生效；若算法支持热加载，应单独设计配置变更与已有任务/状态的兼容规则。

## 骨架接入

`assets/settings-shell.html`已实现会话匹配、超时、读写、只读、错误反馈和未保存标记。业务适配只需同时改：

1. 内置默认配置；
2. `validateConfig()`完整配置校验；
3. `renderConfig()`回填；
4. `collectConfig()`收集、保留其他有效字段；
5. 对应 Python 参数校验及 JSON 默认文件。

保存按钮使用`type="button"`，不要依赖沙箱中被禁止的原生form提交。前端校验不能替代Python业务校验。

## 联调最小闭环

独立浏览器打开→只读预览；模拟宿主→初始化/读取/保存/错误/超时/只读；实际平台从模板创建测试策略→修改保存→重新打开→核对实际settings.json。模拟宿主通过不等于平台落盘成功。
