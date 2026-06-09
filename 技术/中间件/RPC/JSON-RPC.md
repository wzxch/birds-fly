---
title: JSON-RPC
doc_id: f50a5ee414
---

# 1. 一句话理解

JSON-RPC 就是一份"接口传参规范"——它只规定请求和响应的 JSON 该怎么写（要有 version、method、params、id 等字段），但不管这些 JSON 通过什么方式传输。

打个比方：如果把网络通信比作寄信，传输协议（HTTP、TCP、WebSocket）是**邮政系统**，决定信怎么寄出去；JSON-RPC 是**信封格式规范**，规定收件人写在哪、邮票贴在哪、正文怎么排版；而 JSON 里的具体数据就是**信的内容**。换一家邮局（换一种传输协议），信封格式不用变。

# 2. 协议栈中的定位

JSON-RPC 是应用层通信规范，和 REST、SOAP 处在同一层。它不是传输协议。

| 层次       | 职责                | 例子                      |
| -------- | ----------------- | ----------------------- |
| 传输层      | 负责数据从 A 到 B 的可靠传输 | TCP、UDP                 |
| 应用层-传输协议 | 负责连接管理、路由、安全等     | HTTP、HTTPS、WebSocket    |
| 应用层-通信规范 | 规定消息的格式和语义        | JSON-RPC、REST、SOAP      |
| 应用层-RPC框架 | 规范 + 代码生成 + 运行时的完整方案 | gRPC、Dubbo         |

关键点：JSON-RPC **不关心数据怎么传**，它只关心传过来的 JSON 长什么样。因此它可以跑在 HTTP、WebSocket、TCP 甚至 Unix Socket 上——任何能传输字符串的通道都能承载 JSON-RPC。

# 3. 消息格式

JSON-RPC 2.0 是当前最广泛使用的版本（1.0 已基本被取代），规范本身非常小巧，几分钟就能读完。

## 3.1. 请求

```json
{
    "jsonrpc": "2.0",
    "method": "subtract",
    "params": [42, 23],
    "id": 1
}
```

四个字段：

- **jsonrpc**：协议版本，必须是 `"2.0"`
- **method**：要调用的方法名
- **params**：参数，可以是数组（位置参数）或对象（命名参数）
- **id**：请求标识符，用于匹配响应，可为数字、字符串或 `null`

## 3.2. 响应

成功时：

```json
{
    "jsonrpc": "2.0",
    "result": 19,
    "id": 1
}
```

失败时：

```json
{
    "jsonrpc": "2.0",
    "error": {
        "code": -32600,
        "message": "Invalid Request",
        "data": "optional details"
    },
    "id": 1
}
```

- **result**：调用成功时存在
- **error**：调用失败时存在，包含 `code`（错误码）、`message`（错误描述）、`data`（可选附加信息）
- result 和 error **二选一**，不会同时出现

## 3.3. 通知

```json
{
    "jsonrpc": "2.0",
    "method": "update",
    "params": [1, 2, 3]
}
```

通知是**不需要响应**的请求，特征是没有 `id` 字段。客户端发出后不期待服务端回复，适用于日志上报、事件推送等场景。

## 3.4. 批处理

可以在一次请求中发送多个调用，服务端返回对应数量的响应数组：

```json
[
    {"jsonrpc": "2.0", "method": "add", "params": [1, 2], "id": 1},
    {"jsonrpc": "2.0", "method": "subtract", "params": [42, 23], "id": 2}
]
```

响应：

```json
[
    {"jsonrpc": "2.0", "result": 3, "id": 1},
    {"jsonrpc": "2.0", "result": 19, "id": 2}
]
```

## 3.5. 一个完整的 HTTP 示例

请求（curl）：

```bash
curl -X POST http://localhost:8545 \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"eth_blockNumber","params":[],"id":1}'
```

响应：

```json
{"jsonrpc": "2.0", "result": "0x4b7", "id": 1}
```

这是以太坊节点真实的 JSON-RPC 调用方式——所有请求都 POST 到同一个端点，通过 `method` 字段区分要调用的方法。

# 4. 与 REST 对比

JSON-RPC 和 REST 是同层级的对手，都是应用层通信规范，但设计哲学完全不同。

| 维度 | JSON-RPC | REST |
|------|----------|------|
| 风格 | 动作调用（RPC 风格） | 资源操作（资源导向） |
| 端点 | 通常一个端点 `/api` | 多个端点对应不同资源 |
| 语义 | `method` 字段指定动作 | URL + HTTP 方法决定操作 |
| HTTP 方法 | 通常只用 POST | GET、POST、PUT、DELETE 等 |
| 缓存 | 不友好 | 天然支持 HTTP 缓存 |
| 调试 | curl 构造 JSON 即可 | URL 直观，浏览器可测 |

**核心区别**：JSON-RPC 是"一个 URL 干所有事，靠 body 里的 method 字段区分动作"；REST 是"不同 URL 对应不同资源，靠 HTTP 方法区分操作"。

```json
// JSON-RPC：都 POST 到 /api，body 里写方法名
POST /api
{"jsonrpc": "2.0", "method": "getUser", "params": {"id": 123}, "id": 1}
```

```
// REST：URL 本身就表达资源和操作
GET /users/123
```

# 5. 与 gRPC 对比

JSON-RPC 和 gRPC 虽然名字里都有 "RPC"，但层次和重量完全不同。JSON-RPC 是一页纸的规范，gRPC 是一整套工程化框架。

| 维度 | JSON-RPC | gRPC |
|------|----------|------|
| 本质 | 纯规范（几页纸的文档） | 完整框架（代码生成器 + 运行时库） |
| 数据格式 | JSON（文本、自描述） | Protobuf（二进制、更紧凑） |
| 传输协议 | 任意（HTTP、TCP、WebSocket...） | 强制 HTTP/2 |
| 接口定义 | 可选（写文档或口头约定） | 强制（.proto 文件） |
| 代码生成 | 无（手写序列化逻辑） | 有（自动生成客户端/服务端代码） |
| 性能 | 中等（JSON 解析慢、体积大） | 高（二进制 + HTTP/2 多路复用） |
| 浏览器支持 | 原生支持（JSON 直接解析） | 需要代理（gRPC-Web） |
| 学习曲线 | 低（5 分钟上手） | 高（需学 Protobuf、HTTP/2、生成代码） |
| 类型安全 | 无（运行时动态解析） | 有（编译期强类型检查） |

**一句话总结**：JSON-RPC 是"口头约定"——灵活方便，但出错了只能运行时才发现；gRPC 是"法律合同"——有 .proto 契约 + 代码生成 + 编译检查，任何不兼容的修改在编译期就能拦截。

# 6. 选型指南

| 场景                  | 推荐       | 原因                  |
| ------------------- | -------- | ------------------- |
| 对外 API（App、浏览器、第三方） | REST     | 通用、穿透性强、缓存友好        |
| 对内简单通信、快速原型         | JSON-RPC | 轻量、5 分钟上手、curl 直接调试 |
| 对内高性能微服务（多语言混合）     | gRPC     | 二进制序列化 + 强契约 + 流式传输 |
| 纯 Java 技术栈 + 需要治理能力 | Dubbo    | 服务发现、熔断、限流开箱即用      |

**记忆口诀**：对外 REST，对内轻量用 JSON-RPC，对内重型用 gRPC，Java 全家桶用 Dubbo。
