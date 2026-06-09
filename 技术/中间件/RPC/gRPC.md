---
title: gRPC
doc_id: 33ee48165f
---

# 1. gRPC 是什么

gRPC 是 Google 开发的高性能远程过程调用（RPC）框架。它做三件事：

1. **定义接口**：通过 `.proto` 文件严格声明服务有哪些方法、参数和返回值
2. **生成代码**：从 `.proto` 文件自动生成客户端和服务端的桩代码（stub），调用远程方法就像调用本地函数
3. **高效传输**：数据用 Protobuf 二进制序列化，基于 HTTP/2 传输，支持双向流式通信

一句话：gRPC = **Protobuf 契约 + 代码生成 + HTTP/2 传输**，三者缺一不可，共同构成一个完整的 RPC 框架。

# 2. 解决什么问题

## 2.1. 文本序列化的性能瓶颈

JSON 是文本格式，人类可读但机器低效：序列化/反序列化慢、数据体积大。对于微服务之间日调用量万亿次的企业级场景，文本格式的带宽和延迟成本不可忽视。

gRPC 使用 Protobuf 二进制格式，数据体积通常只有 JSON 的 1/3 ~ 1/10，解析速度快一个数量级。

## 2.2. 无契约的代价

没有强制接口定义时，服务间的调用依赖文档或口头约定。问题在于：

- **文档不同步**：后端改了接口，文档没更新，前端调用出错
- **运行时才发现**：参数类型传错、字段漏传，编译期不会报错，只有运行时才暴露
- **团队规模越大越痛**：10 个服务互相调用，每次上线都像拆盲盒

gRPC 的 `.proto` 文件就是强契约——调用方和服务方都基于同一份契约生成强类型代码。使用新字段、新方法时必须更新契约并重新生成代码；不兼容的修改也更容易在编译期或契约检查阶段暴露。

## 2.3. 缺乏原生流式通信

传统的请求-响应模式只能一来一回。但很多场景需要服务端持续推送数据：实时位置更新、日志流、大文件分块传输。如果没有原生流式支持，只能靠轮询或长连接 hack。

gRPC 基于 HTTP/2，原生支持四种通信模式：单向请求-响应、服务端流、客户端流、双向流。

# 3. 核心机制

## 3.1. Protobuf 序列化

Protocol Buffers（Protobuf）是 Google 的二进制序列化格式，核心特点：

- **二进制编码**：字段按编号顺序紧凑排列，没有 JSON 的括号、引号、逗号等冗余字符
- **强类型**：每个字段有明确的类型（int32、string、bool...），编译期检查
- **向后兼容**：新增字段不影响老代码解析；已编号的字段不会被复用

```protobuf
message User {
  int32 id = 1;       // 1 是字段编号，不是默认值
  string name = 2;
  string email = 3;
}
```

序列化后：`\x08\x01\x12\x05alice\x1a\x0falice@example.com`——人不可读，但机器解析极快。

## 3.2. 契约：.proto 文件

`.proto` 文件是 gRPC 的"宪法"，规定了服务端必须提供什么、客户端必须传什么。它包含两部分：

- **service**：定义有哪些 RPC 方法
- **message**：定义参数和返回值的数据结构

```protobuf
syntax = "proto3";

service UserService {
  rpc Register (RegisterRequest) returns (RegisterResponse);
  rpc GetUser (GetUserRequest) returns (GetUserResponse);
}

message RegisterRequest {
  string username = 1;
  string email = 2;
  string password = 3;
}

message RegisterResponse {
  int32 user_id = 1;
  string message = 2;
}
```

没有 `.proto` 文件，gRPC 服务无法编译——契约是强制的，不是可选的。

## 3.3. 代码生成

从 `.proto` 文件自动生成各语言的客户端和服务端代码：

```bash
# 生成 Go 代码
protoc --go_out=. --go-grpc_out=. user.proto

# 生成 Java 代码
protoc --java_out=. user.proto

# 生成 Python 代码
protoc --python_out=. --grpc_python_out=. user.proto
```

生成的代码包含：

- **服务端接口**：定义了必须实现的方法签名，未实现则编译报错
- **客户端 stub**：封装了网络通信细节，调用远程方法就像调用本地函数
- **消息类**：请求/响应的强类型数据结构，含序列化和反序列化逻辑

## 3.4. HTTP/2 传输

gRPC 强制使用 HTTP/2 作为传输协议，利用了它的三个关键能力：

- **多路复用**：一个 TCP 连接上并行传输多个请求/响应，无需排队
- **头部压缩**：HPACK 算法压缩 HTTP 头部，减少开销
- **流式传输**：HTTP/2 的 Stream 机制天然支持 gRPC 的四种通信模式

四种通信模式：

| 模式 | 说明 | 典型场景 |
|------|------|----------|
| Unary | 请求-响应，一来一回 | 查询用户、创建订单 |
| Server Streaming | 客户端发一个请求，服务端持续推送 | 实时位置、股票行情 |
| Client Streaming | 客户端持续发送，服务端收完后返回一次 | 文件上传、指标聚合 |
| Bidirectional Streaming | 双方同时持续收发 | 聊天、双向心跳 |

# 4. 为什么 gRPC 能跨语言通信

gRPC 能让 Go 写的服务端和 Java 写的客户端无缝通信，靠的是三层语言无关设计：

**第一层：.proto 契约是语言中立的**

`.proto` 文件不绑定任何编程语言。它描述的是"接口长什么样"，而不是"用什么语言实现"。同一份 `.proto` 文件，可以生成 Go、Java、Python、C++、Rust 等十几种语言的代码。

**第二层：代码生成保证各语言的调用方式一致**

无论哪种语言，`protoc` 生成的客户端 stub 都遵循相同的规则：按 `.proto` 定义构造请求 → 序列化为二进制 → 通过 HTTP/2 发送 → 接收二进制响应 → 反序列化为该语言的数据结构。调用方不需要关心对方用什么语言实现。

**第三层：Protobuf 二进制格式是语言无关的**

二进制编码只依赖字段编号和类型，不依赖任何语言的内存布局或对象模型。Go 序列化出的字节流，Python 能正确反序列化，反之亦然。

这和 JSON 的跨语言能力本质相同——JSON 也是语言无关的文本格式。但 Protobuf 在跨语言的基础上，额外提供了强类型和编译期检查。

# 5. 契约详解

## 5.1. 定义契约

一个完整的 `.proto` 文件包含服务定义和消息定义：

```protobuf
syntax = "proto3";

service OrderService {
  rpc CreateOrder (CreateOrderRequest) returns (CreateOrderResponse);
  rpc GetOrder (GetOrderRequest) returns (GetOrderResponse);
  rpc StreamOrders (StreamRequest) returns (stream Order);  // 服务端流
}

message CreateOrderRequest {
  int32 user_id = 1;
  repeated int32 item_ids = 2;  // 列表类型
}

message CreateOrderResponse {
  int32 order_id = 1;
  string status = 2;
}

message GetOrderRequest {
  int32 order_id = 1;
}

message GetOrderResponse {
  int32 order_id = 1;
  int32 user_id = 2;
  string status = 3;
  int64 created_at = 4;
}

message StreamRequest {
  int32 user_id = 1;
}

message Order {
  int32 order_id = 1;
  string status = 2;
}
```

注意 `stream` 关键字——加在返回类型前表示服务端流式响应。

## 5.2. 契约如何生效

以 Go 为例，完整工作流：

(1) 代码生成

```bash
protoc --go_out=. --go-grpc_out=. order.proto
```

(2) 服务端实现

```go
type OrderServer struct {
    pb.UnimplementedOrderServiceServer
}

// 编译器强制：方法签名必须匹配 .proto 定义
func (s *OrderServer) CreateOrder(ctx context.Context, req *pb.CreateOrderRequest) (*pb.CreateOrderResponse, error) {
    // req.UserId、req.ItemIds 类型确定，直接使用
    return &pb.CreateOrderResponse{OrderId: 123, Status: "created"}, nil
}
```

(3) 客户端调用

```go
conn, _ := grpc.Dial("localhost:50051", grpc.WithInsecure())
client := pb.NewOrderServiceClient(conn)

// 调用就像本地函数，参数类型编译期检查
resp, err := client.CreateOrder(ctx, &pb.CreateOrderRequest{
    UserId:  1,
    ItemIds: []int32{100, 200},
})
// resp.OrderId、resp.Status 类型确定
```

## 5.3. 契约变更与兼容性

**安全变更（向后兼容）**：

- 新增字段：老代码忽略未知字段，新代码访问新字段得到默认值
- 新增 RPC 方法：老客户端不调用，不影响

**危险变更（可能破坏）**：

- 删除字段：老客户端发送的已删除字段被服务端忽略，但语义可能丢失
- 修改字段编号：会导致二进制解析完全错乱，**绝对禁止**
- 修改字段类型：可能导致数据丢失或解析错误

最佳实践：**只增不改删**。需要废弃的字段标记为 `reserved`，防止编号被复用。

```protobuf
message User {
  reserved 3;           // 禁止使用编号 3
  reserved "old_field"; // 禁止使用字段名 old_field

  int32 id = 1;
  string name = 2;
  string email = 4;     // 跳过 3，用 4
}
```

## 5.4. 新增字段会不会让老调用方报错

假设服务 A 调用服务 B，服务 B 的请求对象从：

```protobuf
message QueryRequest {
  string user_id = 1;
}
```

变成：

```protobuf
message QueryRequest {
  string user_id = 1;
  string a1 = 2;
}
```

如果服务 A 还使用旧版生成代码调用服务 B，一般**不会报错**。原因是 Protobuf 的二进制解析依赖字段编号，新增字段是向后兼容的：

- 老客户端不知道 `a1`，所以不会传这个字段
- 新服务端可以解析老客户端发来的请求，`a1` 得到默认值，如空字符串、0、false
- 老客户端接收新服务端返回的响应时，也会忽略自己不认识的新字段

这里要区分"接口契约发生变化"和"调用方是否需要立刻升级"：

- **调用方要使用新能力**：必须升级 proto 版本，重新生成或重新引用生成代码，否则代码里没有 `setA1()`、`getA1()` 这类方法
- **发生不兼容变更**：调用方升级后可能编译失败；即使不升级，也可能在运行时出现解析错误、方法不存在或业务语义错误
- **只是新增普通字段**：老调用方可以继续用旧代码调用，只是感知不到新字段

真正容易出问题的是"兼容的字段变更"叠加了"不兼容的业务语义"。例如服务 B 新增了 `a1`，但马上把它当成必填条件来校验，老服务 A 没传 `a1` 就会被拒绝。此时 Protobuf 层面是兼容的，但业务层面已经不兼容。

## 5.5. 生产环境如何管理 proto

在服务 A 和服务 B 分属两个代码仓库、两个团队维护时，不推荐长期靠人工复制 `.proto` 文件。`.proto` 应该像 API 契约一样被版本化管理。

常见做法有三种：

| 模式 | 做法 | 适合场景 |
|------|------|----------|
| 独立 proto 仓库 | 所有服务的 `.proto` 集中在一个契约仓库中，统一评审、检查、发布 | 大中型团队、多语言微服务 |
| 服务仓库内 proto + 契约包 | 服务 B 在自己的仓库维护 proto，同时发布 `service-b-api` 包给调用方 | 服务边界清晰、Java 单语言或少语言团队 |
| Git submodule/subtree/源码依赖 | 调用方直接拉取 proto 源文件，在本仓库生成代码 | 小团队、基础设施不完善阶段 |

### 5.5.1. 独立 proto 仓库

独立 proto 仓库的核心思想是：**把接口契约从业务代码里抽出来，作为公司级 API 资产统一管理**。

```text
company-api-protos/
├── user/user.proto
├── order/order.proto
└── payment/payment.proto

service-a/
└── 依赖 company-api-protos-java:1.3.0

service-b/
└── 依赖 company-api-protos-java:1.4.0
```

典型流程是：

1. 服务 B 团队修改 `company-api-protos` 中自己负责的 proto 文件
2. 提交 MR/PR，由接口负责人、主要调用方或平台规则共同评审
3. CI 执行 proto lint 和 breaking change 检查，拦截修改字段编号、复用字段编号、删除仍在使用字段等危险变更
4. 合并后，CI 生成不同语言的 SDK/依赖包
5. 服务 B 升级新版本契约包，完成服务端实现并上线
6. 服务 A 如果暂时不用新字段，可以继续使用旧版本；如果要使用新能力，再升级依赖并重新编译

例如 CI 可以发布这些产物：

```text
company-user-proto-java:1.3.0
company-user-proto-go:v1.3.0
company-user-proto-python:1.3.0
```

这种模式下，服务 A 通常不直接复制 `.proto` 文件，而是依赖生成好的 SDK 包。Java 服务可能是 Maven 依赖，Go 服务可能是 Go module，Python 服务可能是内部 PyPI 包。

```xml
<dependency>
  <groupId>com.company.proto</groupId>
  <artifactId>user-api</artifactId>
  <version>1.3.0</version>
</dependency>
```

服务 A 是否升级，取决于它是否需要新能力：

- 如果服务 B 只是新增字段 `a1`，服务 A 暂时不用这个字段，可以继续依赖旧版本
- 如果服务 A 要传 `a1`，就升级到新版本依赖，然后重新编译
- 如果服务 B 做了不兼容变更，应该通过 CI 的 breaking change 检查拦截，而不是上线后让调用方踩坑

独立 proto 仓库的优势是契约集中、跨语言友好、容易做统一治理；代价是流程更重，需要维护统一仓库、版本发布、权限归属和多语言生成流水线。大中型公司、跨语言微服务体系更适合这种模式。

### 5.5.2. 服务仓库内 proto + 契约包

服务仓库内 proto 的核心思想是：**谁提供服务，谁维护自己的接口契约；但调用方不复制源码，而是消费服务方发布的契约包**。

```text
service-b/
├── src/main/proto/user.proto
├── service-b-server/
└── service-b-api/        # 由 proto 生成的契约包

service-a/
└── 依赖 service-b-api:1.3.0
```

典型流程是：

1. 服务 B 团队在 `service-b` 仓库内修改 `src/main/proto/user.proto`
2. B 仓库 CI 执行 proto 检查，并生成 `service-b-api` 契约包
3. B 团队发布 `service-b-api:1.3.0`
4. B 服务端依赖同一个 `service-b-api:1.3.0` 完成实现并上线
5. 服务 A 如果需要新字段或新方法，升级 `service-b-api` 版本并重新编译
6. 服务 A 如果不需要新能力，可以继续停留在旧版本

这种方式在 Java 体系里很常见。调用方看到的不是 `.proto` 文件，而是一个普通依赖包：

```xml
<dependency>
  <groupId>com.company.service</groupId>
  <artifactId>service-b-api</artifactId>
  <version>1.3.0</version>
</dependency>
```

它的好处是服务边界清楚：服务 B 的接口定义、服务端实现、契约包发布都在一个仓库里，开发流程更贴近服务团队自己的节奏。它的代价是全局治理能力弱一些：如果公司有几十个服务仓库，每个仓库都各自发布 proto 契约包，就需要额外的平台能力来统一做版本索引、兼容性检查和调用方影响分析。

### 5.5.3. 调用方是否需要自己生成代码

调用方拿到 proto 契约后，生成代码有两种方式：

| 方式 | 调用方怎么用 | 特点 |
|------|--------------|------|
| 拉 proto 源文件，本地生成 | 构建时由 Maven、Gradle、Bazel、Go generate 等自动运行 `protoc` | 灵活，但每个仓库都要配置生成插件 |
| 依赖生成好的 SDK 包 | 直接升级 Maven/Go/Python 依赖版本 | 调用方最省心，更适合企业内部统一治理 |

因此，"重新生成代码"在生产里通常不是开发者手动执行 `protoc`，而是被构建系统或 proto 仓库的 CI 隐藏起来。开发者真正做的是：**升级契约依赖版本，重新编译服务代码**。

# 6. 与 Dubbo 对比

gRPC 和 Dubbo 经常被放在一起比较，但定位有本质区别：gRPC 是"高性能通信专家"，Dubbo 是"全家桶治理方案"。

| 维度 | gRPC | Dubbo |
|------|------|-------|
| 核心定位 | 专注于高效、多语言的远程通信 | 微服务治理全家桶（通信 + 服务发现 + 熔断 + 限流） |
| 语言生态 | 天生多语言（Go、Java、Python、C++...） | 深度绑定 Java，其他语言支持弱 |
| 协议 | 仅 gRPC 协议（HTTP/2 + Protobuf） | 支持多协议（dubbo/TCP、triple/gRPC、rest） |
| 治理能力 | 无内置，需集成 Istio 等外部方案 | 内置服务发现、负载均衡、熔断、限流 |
| 接口契约 | 强制 .proto 文件 | 可选（接口 + XML/注解） |

一句话：**多语言混合技术栈选 gRPC，纯 Java + 需要治理能力选 Dubbo**。另外，Dubbo 3.x 的 triple 协议已经兼容了 gRPC 协议，两者不是互斥关系，可以共存。

# 7. 选型指南

| 场景 | 推荐 | 原因 |
|------|------|------|
| 对外 API（App、浏览器、第三方） | REST | 通用、穿透性强、缓存友好、浏览器原生支持 |
| 对内简单通信、快速原型 | JSON-RPC | 轻量、5 分钟上手、curl 直接调试 |
| 对内高性能微服务（多语言混合） | gRPC | Protobuf 序列化 + 强契约 + 流式传输 + 跨语言 |
| 纯 Java 技术栈 + 需要治理能力 | Dubbo | 服务发现、熔断、限流开箱即用 |

**记忆口诀**：对外 REST，对内轻量用 JSON-RPC，对内重型多语言用 gRPC，Java 全家桶用 Dubbo。
