---
doc_id: 7c95aecb8c
---

# 1. ACP 是什么

**一句话直觉**：ACP 之于 AI 编码代理，就像 LSP 之于语言服务器 — 它让任何编辑器都能和任何 AI Agent 以统一的方式对话。

> [!tip] LSP 是什么？
> 这里的 LSP 指 **Language Server Protocol**（语言服务器协议），不是面向对象里的"里氏替换原则"。它把代码补全、跳转定义、查找引用、诊断报错、格式化等语言能力放到独立的 Language Server 中，编辑器只要按统一协议对接，就能复用不同语言服务器的能力。

**精确定义**：Agent Client Protocol（ACP）是一个基于 JSON-RPC 2.0 的应用层协议，定义了**代码编辑器**（Client）和 **AI 编码代理**（Agent）之间的标准通信方式。当前稳定版本为 v1。

> [!note] 版本说明
> 本文按 2026-05-25 访问的 ACP 官方文档整理。ACP 仍在演进，`session/resume`、`logout` 等能力都是后来稳定进入协议的，后续阅读时应以官方 schema 为准。

# 2. 为什么需要 ACP

在 ACP 出现之前，每个 AI 编码工具（Cursor、Windsurf、Claude Code 等）都有自己私有的一套 Agent 通信协议。这意味着：

- **编辑器厂商**：每接入一个 Agent 就要写一套适配代码
- **Agent 开发者**：每支持一个编辑器就要实现一套对接逻辑
- **用户**：被锁定在特定的编辑器-Agent 组合里

ACP 的核心动机和 LSP 一样 — **标准化接口，解耦实现**。只要编辑器和 Agent 都实现 ACP，就能自由组合。

# 3. 通信模型

## 3.1. 两个角色

| 角色 | 说明 | 典型实现 |
|------|------|---------|
| **Client** | 提供用户界面、管理环境、控制资源访问 | VS Code、JetBrains、Zed |
| **Agent** | 使用 LLM 自主修改代码的 AI 程序 | Claude Code、Cursor Agent、Cline |

Agent 作为 Client 的**子进程**运行，这是最核心的部署关系。

## 3.2. 全双工通信

ACP 在逻辑上是**全双工**的。虽然底层是 stdio（两条单向管道），但协议层允许双方随时发起调用：

```
Client ──session/prompt──→ Agent           (Client 发起请求)
Agent  ──fs/read_text_file──→ Client       (Agent 主动反向调用，不等 prompt 结束)
Client ──response──→ Agent
Agent  ──session/update──→ Client          (Agent 推送通知)
Agent  ──session/request_permission──→ Client (Agent 又发起一个请求)
Client ──response──→ Agent
Agent  ──session/prompt response──→ Client (最终响应最初的 prompt)
```

**辨析**：这和 HTTP 请求-响应模式（半双工）不同。在 prompt 处理期间，Agent 不是被动等 Client 来问，而是可以主动向 Client 发起文件读写、终端创建、权限请求等调用。

# 4. 报文格式

## 4.1. JSON-RPC 2.0 信封

所有消息都是 JSON 对象，以换行符 `\n` 分隔。三种消息类型：

### 4.1.1. Request（请求）— 有 `id`，期待响应

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "session/prompt",
  "params": {
    "sessionId": "sess-abc-123",
    "prompt": [
      { "type": "text", "text": "帮我修复这个bug" }
    ]
  }
}
```

### 4.1.2. Response（响应）— 匹配请求的 `id`

成功：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": { "stopReason": "end_turn" }
}
```

失败：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "error": { "code": -32602, "message": "Invalid params" }
}
```

### 4.1.3. Notification（通知）— 无 `id`，不期待响应

```json
{
  "jsonrpc": "2.0",
  "method": "session/update",
  "params": {
    "sessionId": "sess-abc-123",
    "update": {
      "sessionUpdate": "agent_message_chunk",
      "content": { "type": "text", "text": "我来帮你看看" }
    }
  }
}
```

**Request 和 Notification 的唯一区别**：有没有 `id` 字段。Agent 通过 `session/update` 通知流式推送消息块、工具调用状态、执行计划等。

## 4.2. 传输层帧格式

```
<JSON-RPC 消息>\n<JSON-RPC 消息>\n...
```

- 每条消息占一行，以 `\n` 分隔
- 消息内**不得**包含换行符
- 所有消息**必须** UTF-8 编码
- Agent 读 stdin、写 stdout；日志写 stderr
- Agent **不得**向 stdout 写非 ACP 消息，Client **不得**向 stdin 写非 ACP 消息

# 5. 初始化与能力协商

Client 和 Agent 通信的第一步是 `initialize`，这是**唯一不需要 sessionId 的方法**。

## 5.1. 握手流程

```
Client                          Agent
  │── initialize ──────────────→│  (带版本+能力)
  │←──────────────── initialize │  (返回协商版本+能力)
  │── session/new ─────────────→│  (正式开始工作)
```

## 5.2. initialize 请求

```json
{
  "jsonrpc": "2.0",
  "id": 0,
  "method": "initialize",
  "params": {
    "protocolVersion": 1,
    "clientCapabilities": {
      "fs": { "readTextFile": true, "writeTextFile": true },
      "terminal": true
    },
    "clientInfo": { "name": "my-client", "version": "1.0.0" }
  }
}
```

## 5.3. initialize 响应

```json
{
  "jsonrpc": "2.0",
  "id": 0,
  "result": {
    "protocolVersion": 1,
    "agentCapabilities": {
      "loadSession": true,
      "promptCapabilities": { "image": true, "audio": true, "embeddedContext": true },
      "mcpCapabilities": { "http": true, "sse": true },
      "sessionCapabilities": {
        "list": {},
        "resume": {},
        "close": {}
      },
      "auth": {
        "logout": {}
      }
    },
    "agentInfo": { "name": "my-agent", "version": "1.0.0" },
    "authMethods": []
  }
}
```

## 5.4. 版本协商规则

- Client 发送自己支持的**最新版本**
- 如果 Agent 支持该版本，**必须**返回相同版本
- 否则 Agent 返回自己支持的最新版本
- 如果 Client 不支持 Agent 返回的版本，**应该**关闭连接

**版本号只在有破坏性变更时才递增**（当前稳定版为 1）。非破坏性变更通过 capabilities 机制引入。

## 5.5. 能力体系

能力是 ACP 的核心设计 — **所有可选功能都通过能力声明来控制**，未声明的功能必须视为不支持。

### 5.5.1. Client 能力

| 能力 | 控制什么 |
|------|---------|
| `fs.readTextFile` | Agent 能否请求 Client 读取文件 |
| `fs.writeTextFile` | Agent 能否请求 Client 写入文件 |
| `terminal` | Agent 能否请求 Client 创建终端 |

### 5.5.2. Agent 能力

| 能力 | 控制什么 |
|------|---------|
| `loadSession` | 是否支持 `session/load` |
| `promptCapabilities.image` | 是否支持接收图片 |
| `promptCapabilities.audio` | 是否支持接收音频 |
| `promptCapabilities.embeddedContext` | 是否支持嵌入式资源 |
| `mcpCapabilities.http` | 是否支持 HTTP 传输的 MCP 服务器 |
| `sessionCapabilities.resume` | 是否支持 `session/resume` |
| `sessionCapabilities.close` | 是否支持 `session/close` |
| `sessionCapabilities.list` | 是否支持 `session/list` |
| `auth.logout` | 是否支持 `logout` |

**设计原则**：最小可行的 ACP 实现只需要 `initialize` + `session/new` + `session/prompt` + `session/cancel`，其他都是渐进增强。

# 6. 认证流程

`initialize` 响应里的 `authMethods` 用来告诉 Client：这个 Agent 是否需要认证、支持哪些认证方式。

```json
{
  "authMethods": [
    { "id": "agent-login", "name": "Agent Login", "description": "通过 Agent 自己的登录流程认证" }
  ]
}
```

如果 `authMethods` 为空，通常表示当前连接不需要额外认证，可以直接创建 Session。如果不为空，Client 应先展示这些认证方式，让用户选择后调用 `authenticate`。

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "authenticate",
  "params": { "methodId": "agent-login" }
}
```

认证成功后，Client 才继续调用 `session/new`、`session/load` 或 `session/resume`。如果跳过认证直接访问受保护能力，Agent 可以返回 `-32000`，表示需要先认证。

如果 Agent 声明了 `agentCapabilities.auth.logout`，Client 还可以调用 `logout` 退出当前认证状态。退出后，再访问需要认证的能力时，Agent 应重新要求认证。

# 7. Session 生命周期

Session 是 ACP 中最核心的状态单元 — 一次对话就是一个 Session。

## 7.1. 生命周期全景

```
                    initialize
                        │
                        ▼
              ┌─── session/new ───┐
              │                    │
              │   (正常对话中)      │
              │   session/prompt   │
              │   session/cancel   │
              │                    │
              │   ┌────────────────┤
              │   │  连接断开/进程退出  │
              │   │        │       │
              │   │        ▼       │
              │   │  session/load  │◄── 重放历史恢复
              │   │   或           │
              │   │  session/resume│◄── 不重放历史，直接恢复
              │   │        │       │
              │   │        ▼       │
              │   │  (继续对话)     │
              │   └────────────────┤
              │                    │
              ├── session/close ──►│  释放资源，session 结束
              └────────────────────┘
```

## 7.2. 创建 Session — `session/new`（baseline）

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "session/new",
  "params": {
    "cwd": "/home/user/project",
    "mcpServers": [
      {
        "name": "filesystem",
        "command": "/path/to/mcp-server",
        "args": ["--stdio"]
      }
    ]
  }
}
```

| 字段 | 说明 |
|------|------|
| `cwd` | 工作目录，**绝对路径**，必填 |
| `mcpServers` | MCP 服务器列表，Agent 会连接这些获取外部工具 |

响应返回 `sessionId`、初始 modes、configOptions 等。

## 7.3. Prompt 回合 — `session/prompt`（baseline）

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "session/prompt",
  "params": {
    "sessionId": "sess-abc-123",
    "prompt": [
      { "type": "text", "text": "帮我修复这个bug" }
    ]
  }
}
```

**关键点：`prompt` 只传当前这一轮用户消息，不需要传历史对话。** Agent 是有状态的，Session 本身就是上下文的载体。

这和 LLM API（如 OpenAI Chat Completions）有本质区别 — LLM API 无状态，每次请求要带完整 messages 数组；ACP 的 Agent 自己维护对话历史。

## 7.4. 取消操作 — `session/cancel`（baseline，通知）

```json
{
  "jsonrpc": "2.0",
  "method": "session/cancel",
  "params": { "sessionId": "sess-abc-123" }
}
```

注意这是**通知**（无 `id`），不期待响应。Agent 收到后应立即停止 LLM 请求和工具调用，最终以 `stopReason: "cancelled"` 响应原始的 `session/prompt`。

Client **必须**对所有待处理的 `session/request_permission` 请求返回 `cancelled` 结果。

## 7.5. 恢复 Session — 两种方式

### 7.5.1. `session/load` — 加载并回放历史（需 `loadSession` 能力）

Client 告诉 Agent 要加载哪个已有 Session。Agent 负责恢复上下文，并把完整历史通过 `session/update` 通知重新流式回放给 Client。

```json
{
  "method": "session/load",
  "params": {
    "sessionId": "sess-abc-123",
    "cwd": "/home/user/project",
    "mcpServers": [...]
  }
}
```

**适用场景**：Client 需要重新展示完整历史，例如重新打开编辑器后恢复一条已有对话。历史不是 Client 喂给 Agent，而是 Agent 回放给 Client。

### 7.5.2. `session/resume` — 不重放历史恢复（需 `sessionCapabilities.resume` 能力）

请求结构和 `session/load` 几乎一样，但语义不同 — Agent 恢复上下文后直接让 Session 回到可继续对话的状态，**不会**把历史消息重新通过 `session/update` 回放给 Client。

```json
{
  "method": "session/resume",
  "params": {
    "sessionId": "sess-abc-123",
    "cwd": "/home/user/project",
    "mcpServers": [...]
  }
}
```

**适用场景**：Client 已经有历史展示，或者只需要继续一个已有会话，不需要 Agent 再把旧消息重播一遍。

**辨析 load vs resume**：
- `load`：Agent 恢复 Session 后，**向 Client 回放完整历史**，方便 Client 重建聊天视图
- `resume`：Agent 恢复 Session 后，**不回放历史**，直接进入可继续对话状态
- 一个偏向"恢复上下文 + 重建 UI 历史"，一个偏向"恢复上下文 + 继续工作"

## 7.6. 关闭 Session — `session/close`（需 `sessionCapabilities.close` 能力）

```json
{
  "method": "session/close",
  "params": { "sessionId": "sess-abc-123" }
}
```

Agent 必须：先取消该 session 所有进行中的工作，再释放资源。关闭后 sessionId 不可再用。

## 7.7. 列出 Session — `session/list`（需 `sessionCapabilities.list` 能力）

```json
{
  "method": "session/list",
  "params": {
    "cwd": "/home/user/project",
    "cursor": "next-page-token"
  }
}
```

支持按工作目录过滤和游标分页。

## 7.8. 生命周期方法与能力对照

| 方法 | 能力要求 | 必须？ |
|------|---------|--------|
| `session/new` | baseline | 是 |
| `session/prompt` | baseline | 是 |
| `session/cancel` | baseline | 是 |
| `session/load` | `loadSession` | 否 |
| `session/resume` | `sessionCapabilities.resume` | 否 |
| `session/close` | `sessionCapabilities.close` | 否 |
| `session/list` | `sessionCapabilities.list` | 否 |

# 8. 内容类型

ACP 的 `ContentBlock` 定义了 5 种内容类型，用于 `session/prompt` 的输入和 `session/update` 的输出：

| 类型 | 必须支持？ | 条件 | 传输方式 |
|------|-----------|------|---------|
| `text` | 是 | baseline | 原文 |
| `resource_link` | 是 | baseline | URI 引用 |
| `image` | 否 | `promptCapabilities.image` | Base64 内联 |
| `audio` | 否 | `promptCapabilities.audio` | Base64 内联 |
| `resource` | 否 | `promptCapabilities.embeddedContext` | 内嵌内容 |

## 8.1. 图片和音频

以 Base64 编码内联传输：

```json
{ "type": "image", "data": "iVBORw0KGgo...", "mimeType": "image/png" }
```

```json
{ "type": "audio", "data": "//uQxAAAAA...", "mimeType": "audio/mp3" }
```

Agent 通过 `promptCapabilities` 告知 Client 自己支持哪些类型，Client 据此调整 UI — 如果 Agent 不支持图片，Client 就不应该让用户粘贴图片。

## 8.2. 嵌入式资源 vs 资源链接

- `resource_link`：只给一个 URI，Agent 需要自己去获取内容（需要额外 round-trip）
- `resource`：直接把内容嵌在消息里，Agent 无需再请求

**协议推荐**：当内容可用时，优先使用 `resource`，因为省去了额外的请求往返。

# 9. 工具调用与权限控制

## 9.1. 工具调用流程

当 LLM 决定执行一个操作时，Agent 通过 `session/update` 通知 Client：

```
Agent ──tool_call (pending)──→ Client     (告知用户"我要执行X")
Agent ──tool_call_update (in_progress)──→ Client  (正在执行)
Agent ──tool_call_update (completed)──→ Client    (执行完成)
```

### 9.1.1. ToolCall 结构

| 字段 | 说明 |
|------|------|
| `toolCallId` | 会话内唯一标识 |
| `title` | 人类可读的描述 |
| `kind` | 分类：`read`/`edit`/`delete`/`move`/`search`/`execute`/`think`/`fetch`/`switch_mode`/`other` |
| `status` | 状态：`pending`→`in_progress`→`completed`/`failed` |
| `content` | 产生的内容（文本、diff、终端输出等） |
| `locations` | 涉及的文件路径，用于"跟随"功能 |

## 9.2. 权限请求

对于敏感操作，Agent 可以请求用户授权：

```
Agent ──session/request_permission──→ Client
                                       (展示选项给用户)
Client ──response (用户选择)──→ Agent
```

请求示例：

```json
{
  "method": "session/request_permission",
  "params": {
    "sessionId": "sess-abc-123",
    "toolCall": { "toolCallId": "call-001", "status": "pending" },
    "options": [
      { "optionId": "allow-once", "name": "允许一次", "kind": "allow_once" },
      { "optionId": "allow-always", "name": "始终允许", "kind": "allow_always" },
      { "optionId": "reject-once", "name": "拒绝", "kind": "reject_once" },
      { "optionId": "reject-always", "name": "始终拒绝", "kind": "reject_always" }
    ]
  }
}
```

**四种权限选项**：`allow_once`（仅本次允许）、`allow_always`（允许并记住）、`reject_once`（仅本次拒绝）、`reject_always`（拒绝并记住）。

# 10. Session 模式

Agent 可以在不同模式下工作，影响系统提示、可用工具和权限行为。

```json
{
  "currentModeId": "code",
  "availableModes": [
    { "id": "ask", "name": "Ask", "description": "只回答问题，不修改代码" },
    { "id": "code", "name": "Code", "description": "自主修改代码" },
    { "id": "architect", "name": "Architect", "description": "规划和设计" }
  ]
}
```

切换方式：
- **Client 驱动**：调用 `session/set_mode`
- **Agent 驱动**：通过 `session/update` 发送 `current_mode_update`

# 11. Session 更新通知

`session/update` 是 Agent 向 Client 推送进度的核心通知，包含多种更新类型：

| 更新类型 | 说明 |
|---------|------|
| `agent_message_chunk` | Agent 回复的文本块（流式） |
| `user_message_chunk` | 用户消息的文本块（流式） |
| `agent_thought_chunk` | Agent 内部推理的文本块（流式） |
| `tool_call` | 新的工具调用开始 |
| `tool_call_update` | 工具调用状态/结果更新 |
| `plan` | 执行计划更新 |
| `current_mode_update` | 模式切换 |
| `config_option_update` | 配置选项变更 |
| `session_info_update` | 会话元数据更新（标题、时间戳等） |
| `available_commands_update` | 可用斜杠命令更新 |

# 12. MCP 集成

ACP 支持在创建 session 时传入 MCP (Model Context Protocol) 服务器，让 Agent 获得外部工具和数据源。

## 12.1. MCP 传输类型

| 传输 | 是否必须支持 | 条件 |
|------|------------|------|
| stdio | 是 | baseline |
| HTTP | 否 | `mcpCapabilities.http` |
| SSE | 否 | `mcpCapabilities.sse`（MCP 规范已弃用） |

stdio 示例：

```json
{
  "name": "filesystem",
  "command": "/path/to/mcp-server",
  "args": ["--stdio"],
  "env": [{ "name": "API_KEY", "value": "secret123" }]
}
```

HTTP 示例：

```json
{
  "type": "http",
  "name": "api-server",
  "url": "https://api.example.com/mcp",
  "headers": [{ "name": "Authorization", "value": "Bearer token123" }]
}
```

## 12.2. MCP-over-ACP（实验性）

允许 MCP 服务器通过已有的 ACP 通道通信，而非独立的 stdio/HTTP 连接。Agent 通过 `mcp/connect`、`mcp/message`、`mcp/disconnect` 三个方法管理 MCP-over-ACP 连接。

# 13. 错误处理

ACP 遵循标准 JSON-RPC 2.0 错误语义：

| 错误码 | 名称 | 说明 |
|--------|------|------|
| -32700 | ParseError | JSON 解析失败 |
| -32600 | InvalidRequest | 不是合法的 Request 对象 |
| -32601 | MethodNotFound | 方法不存在或不可用 |
| -32602 | InvalidParams | 参数无效 |
| -32603 | InternalError | 内部错误 |
| -32000 | Authentication required | 需要认证 |
| -32002 | ResourceNotFound | 资源未找到 |

ACP 自定义错误使用 JSON-RPC 保留范围 **-32000 到 -32099**。

错误响应示例：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "error": {
    "code": -32602,
    "message": "Invalid params",
    "data": { "field": "sessionId", "reason": "not found" }
  }
}
```

# 14. 可扩展性

ACP 提供了三层扩展机制，使其在不修改协议本身的情况下支持定制化需求。

## 14.1. `_meta` 字段

协议中**所有类型**都包含可选的 `_meta` 字段（类型为 `{ [key: string]: unknown }`），用于附加自定义元数据。

```json
{
  "sessionId": "sess-abc-123",
  "prompt": [...],
  "_meta": {
    "traceparent": "00-80e1afed08e019fc1110464cfa66635c-7a085853722dc6d2-01",
    "zed.dev/debugMode": true
  }
}
```

**关键规则**：
- 实现不得在协议类型的根层级添加自定义字段（根名称保留给未来协议版本）
- 自定义数据必须放在 `_meta` 里
- 保留的 `_meta` 根键：`traceparent`、`tracestate`、`baggage`（W3C 追踪上下文）

## 14.2. 扩展方法

方法名以 `_` 开头的是扩展方法，保留给自定义实现：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "_zed.dev/workspace/buffers",
  "params": { "language": "rust" }
}
```

- 不认识的扩展请求**必须**返回 `MethodNotFound`（-32601）错误
- 不认识的扩展通知**应该**忽略

## 14.3. 自定义能力声明

扩展通过能力对象的 `_meta` 字段在初始化时声明：

```json
{
  "agentCapabilities": {
    "loadSession": true,
    "_meta": {
      "zed.dev": { "workspace": true, "fileNotifications": true }
    }
  }
}
```

# 15. Prompt 回合的完整流程

把前面所有知识点串起来，一个完整的 prompt 回合如下：

```
Client                          Agent
  │── session/prompt ──────────→│  (1) 用户提问
  │                             │
  │←── session/update ─────────│  (2) Agent 流式输出文本
  │    (agent_message_chunk)    │
  │                             │
  │←── session/update ─────────│  (3) Agent 发起工具调用
  │    (tool_call: pending)     │
  │                             │
  │←── session/request_permission──│ (4) 请求用户授权
  │                             │
  │── permission response ─────→│  (5) 用户授权
  │                             │
  │←── session/update ─────────│  (6) 工具执行中
  │    (tool_call_update:       │
  │     in_progress)            │
  │                             │
  │←── fs/read_text_file ──────│  (7) Agent 反向调用 Client
  │── file content ───────────→│  (8) Client 响应
  │                             │
  │←── session/update ─────────│  (9) 工具执行完成
  │    (tool_call_update:       │
  │     completed)              │
  │                             │
  │←── session/prompt response │  (10) 回合结束，返回 stopReason
  │    (stopReason: end_turn)   │
```

**stopReason 取值**：`end_turn`（正常结束）、`max_tokens`（达到 token 上限）、`max_turn_requests`（达到回合上限）、`refusal`（拒绝）、`cancelled`（被取消）。

# 16. 参考资料

- [ACP 官方 Schema](https://agentclientprotocol.com/protocol/schema)
- [ACP Session Setup](https://agentclientprotocol.com/protocol/session-setup)
- [ACP Authentication](https://agentclientprotocol.com/protocol/authentication)
- [ACP Tool Calls](https://agentclientprotocol.com/protocol/tool-calls)
- [LSP 3.17 Specification](https://ntaylormullen.github.io/language-server-protocol/specifications/specification-3-17/)

# 17. QA

## 17.1. ACP 和 MCP 的关系是什么？

**ACP 是编辑器和 Agent 之间的协议，MCP 是 Agent 和外部工具/数据源之间的协议。** 它们处于不同的层级：

```
编辑器 (Client) ←── ACP ──→ AI Agent ←── MCP ──→ 外部工具/数据源
```

ACP 在创建 Session 时可以传入 MCP 服务器列表，Agent 会自动连接这些服务器。MCP-over-ACP 则是一种实验性方案，让 MCP 消息通过 ACP 通道传输，减少独立连接的开销。

## 17.2. ACP 和 LSP 的异同？

相同点：
- 都是标准化协议，目标都是解耦客户端和服务端
- 都基于 JSON-RPC
- 都有初始化和能力协商机制

不同点：
- LSP 的主场景是编辑器请求语言能力，如补全、跳转定义、查找引用；ACP 的主场景是编辑器驱动 AI Agent 完成一个可能包含多步工具调用的任务
- LSP 也允许 Server 向 Client 发起请求（如 `workspace/applyEdit`），但 ACP 更强调 Agent 在一个 prompt 回合中持续反向调用 Client 能力，如读写文件、创建终端、请求权限
- ACP 有权限控制（`request_permission`），LSP 没有
- ACP 有面向 Agent 工作过程的流式通知（`session/update`），可以表达消息块、工具调用、计划、模式切换等状态；LSP 的通知更偏向语言服务事件和编辑器状态同步

## 17.3. session/load 和 session/resume 的核心区别？

- `load`：Agent 加载已有 Session 后，向 Client 回放完整历史 — 适合重建聊天界面
- `resume`：Agent 加载已有 Session 后，不回放历史，直接恢复到可继续对话状态 — 适合只接着干活

选择哪个取决于 Client 是否需要历史回放，以及 Agent 声明了哪些能力。如果 Client 需要恢复完整聊天视图，优先用 `load`；如果历史已经在 Client 本地，或者只想快速续接，可以用 `resume`。

## 17.4. 为什么 session/prompt 不需要传历史对话？

因为 ACP 的 Agent 是**有状态的**。Session 创建后，Agent 自己维护对话上下文。每次 `session/prompt` 只需要传当前这一轮的用户消息。

这和 LLM API 不同 — OpenAI Chat Completions 是无状态的，每次请求要带完整 messages 数组；ACP 的 Agent 在进程内持有了对话历史。

## 17.5. 如果 Agent 不支持某个能力，Client 发了对应请求会怎样？

Agent 会返回 JSON-RPC 错误，通常是 `MethodNotFound`（-32601）。正确的做法是 Client 在 `initialize` 时记录 Agent 声明的 capabilities，之后只调用 Agent 声明支持的方法。

## 17.6. `_meta` 字段和扩展方法分别用于什么场景？

- **`_meta`**：给现有消息附加元数据，如追踪 ID、调试标志等。接收方可以忽略不认识的 key
- **扩展方法**：定义全新的操作，如 `_zed.dev/workspace/buffers`。需要发送方和接收方都理解才能工作

简单说：`_meta` 是"给现有信件加备注"，扩展方法是"定义新的信件类型"。
