---
title: Java 网络 IO
date: 2026-05-29
tags:
  - Java
  - IO
  - 网络
  - NIO
aliases:
  - Network IO
  - Java Socket
doc_id: 2fe5a8e5f9
---

# 1. 先建立直觉

网络 IO 和文件 IO 都是 IO，但它们面对的“不确定性”完全不同。

文件 IO 通常是在本机或稳定存储上读写；网络 IO 面对的是另一台机器、链路延迟、丢包、半包、粘包、连接断开、对端处理慢等问题。

所以网络 IO 的核心问题不是“怎么读写字节”，而是：

> [!abstract] 网络 IO 的核心
> 如何在连接数量、线程数量、等待时间和数据边界之间取得平衡。

一个 TCP 连接在 Java 里通常表现为一个 `Socket`。`Socket` 提供输入流和输出流：

```text
远端发送数据 -> SocketInputStream -> Java 程序
Java 程序 -> SocketOutputStream -> 远端接收数据
```

# 2. Socket 是端点

JDK 1.8.0_201 的 `Socket` 注释里说，socket 是两台机器之间通信的 endpoint。源码里也能看到它维护了连接状态：

```java
private boolean created = false;
private boolean bound = false;
private boolean connected = false;
private boolean closed = false;
private boolean shutIn = false;
private boolean shutOut = false;
```

这说明 `Socket` 不是单纯的数据流对象，它还代表一个网络连接的生命周期。

客户端最简模型是：

```java
try (Socket socket = new Socket()) {
    socket.connect(new InetSocketAddress("example.com", 80), 3000);
    socket.setSoTimeout(5000);

    OutputStream out = socket.getOutputStream();
    InputStream in = socket.getInputStream();

    out.write("GET / HTTP/1.1\r\nHost: example.com\r\n\r\n"
            .getBytes(StandardCharsets.US_ASCII));
    out.flush();

    byte[] buffer = new byte[4096];
    int len = in.read(buffer);
    if (len != -1) {
        System.out.println(new String(buffer, 0, len, StandardCharsets.US_ASCII));
    }
}
```

这里有两个超时：

- `connect(endpoint, timeout)`：建立连接的超时
- `setSoTimeout(timeout)`：读操作等待数据的超时

没有超时的网络 IO 在生产中很危险，因为线程可能长期阻塞。

# 3. BIO 模型

传统 `Socket` + `InputStream` / `OutputStream` 是 BIO，也就是 blocking IO。

最直观的服务端写法是：

```java
try (ServerSocket serverSocket = new ServerSocket(8080)) {
    while (true) {
        Socket socket = serverSocket.accept();
        new Thread(() -> handle(socket)).start();
    }
}
```

它的执行模型是：

```text
accept() 阻塞等待连接
  |
  v
连接到来，创建 Socket
  |
  v
分配线程处理这个连接
  |
  v
read() 阻塞等待对端发送数据
```

BIO 的优点是简单，代码符合直觉；缺点是连接数上来之后，线程数量会成为瓶颈。

## 3.1. 一连接一线程的问题

如果一个连接对应一个线程，那么 1 万个连接就可能需要接近 1 万个线程。即使很多连接只是空闲等待，线程也会占用栈内存和调度资源。

这就是 BIO 不适合高并发长连接的根本原因：**线程被大量用来等待，而不是用来计算**。

但 BIO 并不是过时无用。它适合：

- 连接数少
- 请求处理逻辑简单
- 内部管理工具
- 学习网络协议原理
- 对性能要求不高的同步客户端

# 4. TCP 没有消息边界

很多 Java 网络 IO 问题，根源不在 Java，而在 TCP。

TCP 是字节流协议。它只保证字节有序、可靠地到达，不保证你 `write()` 一次，对方就 `read()` 一次。

所以可能出现：

- 粘包：多条业务消息被一次 `read()` 读到
- 半包：一条业务消息被多次 `read()` 才读完整

错误直觉：

```java
// 错误：不能假设一次 read 就读到一条完整消息
int len = in.read(buffer);
handle(buffer, len);
```

正确思路是自己定义应用层协议。常见方式有三种：

| 协议方式 | 示例 | 适用场景 |
|----------|------|----------|
| 固定长度 | 每条消息 128 字节 | 简单但浪费空间 |
| 分隔符 | `\n` 结尾 | 文本协议，如 Redis 协议的一部分 |
| 长度前缀 | 前 4 字节表示 body 长度 | RPC、IM、网关协议常用 |

长度前缀的读取逻辑大致是：

```text
先读固定 4 字节 -> 解析 bodyLength
再循环读 bodyLength 字节 -> 得到完整消息
```

> [!warning] `read()` 返回少于期望长度是正常现象
> 网络流里尤其不能假设一次读满。必须循环读取，直到达到协议声明的长度、遇到 EOF 或发生超时/异常。

# 5. NIO 解决什么问题

NIO 的关键不是“更快”，而是 **用少量线程管理大量连接**。

`SocketChannel` 支持非阻塞连接、读、写；`Selector` 负责多路复用。JDK 1.8.0_201 的 `Selector` 注释里明确描述了三类 key 集合：

| 集合 | 含义 |
|------|------|
| key set | 当前注册到 Selector 的所有 channel |
| selected-key set | 已经就绪、等待程序处理的 key |
| cancelled-key set | 已取消、等待下次选择时清理的 key |

NIO 的服务端模型可以理解为：

```text
一个 Selector 监听很多 Channel
  |
  v
select() 等待就绪事件
  |
  v
遍历 selectedKeys
  |
  v
根据事件类型 accept/read/write/connect
```

`SocketChannel.validOps()` 返回：

```java
SelectionKey.OP_READ | SelectionKey.OP_WRITE | SelectionKey.OP_CONNECT
```

而 `ServerSocketChannel` 主要关心 `OP_ACCEPT`。

# 6. Reactor 模型

NIO 常和 Reactor 模型一起出现。Reactor 的直觉是：**不要让每个连接占一个线程等待，而是让一个事件分发器等所有连接的就绪事件**。

最小 Reactor 流程：

```text
Selector.select()
  |
  v
事件就绪
  |
  v
分发给对应 Handler
  |
  v
Handler 执行 accept/read/write
```

单 Reactor 单线程结构简单，但业务处理不能太慢，否则会阻塞所有连接的事件处理。

常见演进路径是：

1. 单 Reactor 单线程：学习模型，低并发可用
2. 单 Reactor 多线程：IO 事件一个线程处理，业务逻辑丢给线程池
3. 主从 Reactor 多线程：主 Reactor 处理连接建立，从 Reactor 处理读写事件

Netty 就是基于 Reactor 思想构建的高性能网络框架。真实项目里通常不会直接手写复杂 NIO，而是使用 Netty、Tomcat、Undertow 等成熟框架。

# 7. ByteBuffer 的状态切换

NIO 使用 `ByteBuffer` 作为数据容器。初学者最容易卡在 `flip()`、`clear()`、`compact()`。

可以记成一句话：

> [!tip] Buffer 状态切换
> Channel 往 Buffer 写数据后，程序要读 Buffer，先 `flip()`；程序读完后，想继续让 Channel 写入，调用 `clear()` 或 `compact()`。

典型读取：

```java
ByteBuffer buffer = ByteBuffer.allocate(4096);
int n = channel.read(buffer);
if (n == -1) {
    channel.close();
    return;
}

buffer.flip();
while (buffer.hasRemaining()) {
    byte b = buffer.get();
    // 解析协议
}
buffer.clear();
```

`clear()` 不会清空数组内容，只是重置位置标记，让旧数据可以被覆盖。

# 8. 写事件为什么更复杂

读事件的直觉比较简单：有数据来了就读。

写事件更容易误用，因为多数时候 socket 都是“可写”的。如果一直注册 `OP_WRITE`，Selector 可能频繁唤醒，导致 CPU 空转。

正确思路是：

- 没有待发送数据时，不注册 `OP_WRITE`
- 有数据没写完时，注册 `OP_WRITE`
- 写完后，取消 `OP_WRITE`

原因是非阻塞 `write(buffer)` 不保证一次写完。内核发送缓冲区满时，本次可能只写出一部分，甚至写出 0 字节。

# 9. 关闭连接的细节

网络连接关闭不只是 `close()` 一个动作。要区分几个状态：

- 对端正常关闭：读到 `-1`
- 本端主动关闭：调用 `socket.close()` 或 `channel.close()`
- 半关闭：只关闭输入或输出方向，如 `shutdownOutput()`
- 异常断开：连接重置、超时、网络不可达等

JDK 的 `SocketInputStream.close()` 中，如果关联了 `Socket`，关闭输入流会进一步关闭 socket。这意味着不要随意只关闭 socket 的输入流，除非你确实希望整个连接结束。

# 10. BIO、NIO、AIO 怎么选

| 模型 | 直觉 | 优点 | 代价 | 适用场景 |
|------|------|------|------|----------|
| BIO | 一个连接主要由一个线程等 | 简单、易调试 | 连接多时线程成本高 | 少量连接、同步客户端、教学 |
| NIO | 少量线程等大量连接事件 | 扩展性好 | 编程复杂，半包/状态机难写 | 高并发网络服务 |
| AIO | 操作系统完成后回调 | 理论上更异步 | 平台差异和生态较弱 | Java 服务端较少直接使用 |

生产选型更直接：

- 写普通 HTTP 服务：用 Spring MVC、Tomcat、Undertow，不直接碰底层 Socket
- 写高性能 TCP 服务：优先 Netty
- 写简单同步客户端：BIO Socket 足够
- 学网络底层：手写 BIO 和 NIO 各一版 echo server

# 11. 面试追问

## 11.1. BIO 和 NIO 的本质区别是什么

BIO 是线程等待 IO；NIO 是 Selector 等待多个连接的就绪事件。区别不只是 API，而是等待模型不同。

BIO 中，线程和连接容易绑定；NIO 中，线程和连接解耦，一个线程可以管理很多连接。

## 11.2. NIO 一定比 BIO 快吗

不一定。连接数少、逻辑简单时，BIO 的代码路径更直接，调试成本更低。NIO 的优势主要在大量连接和大量等待场景。

如果瓶颈是业务计算、数据库、下游 RPC，换成 NIO 不会自动解决问题。

## 11.3. 为什么 TCP 要自己处理半包粘包

因为 TCP 只提供字节流，不提供业务消息边界。消息边界属于应用层协议的责任。HTTP、Redis、MySQL、Dubbo 都是在 TCP 之上定义了自己的协议格式。

## 11.4. 为什么 Netty 重要

手写 NIO 要处理非阻塞读写、连接生命周期、半包粘包、buffer 管理、线程模型、背压、异常传播等大量细节。Netty 把这些通用复杂度封装成 Channel、EventLoop、Pipeline、Handler、ByteBuf 等模型，让业务更关注协议和处理逻辑。

# 12. 总结

学习 Java 网络 IO 时，要抓住三条线：

1. 连接生命周期：创建、连接、读写、半关闭、关闭
2. 数据边界：TCP 是字节流，业务协议必须自己定义消息边界
3. 等待模型：BIO 让线程等连接，NIO 让 Selector 等事件

文件 IO 重点在数据单位、缓冲和资源释放；网络 IO 重点在连接、协议和并发模型。把这两个差异想清楚，Java IO 的学习路径就会清晰很多。
