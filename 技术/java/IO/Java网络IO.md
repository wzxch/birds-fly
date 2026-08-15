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
doc_id: "2fe5a8e5f9"
---

# 1. 先建立直觉

网络 IO 和文件 IO 都是 IO，但它们面对的“不确定性”完全不同。

文件 IO 通常是在本机或稳定存储上读写，核心问题偏向缓冲、编码、资源释放和吞吐；网络 IO 面对的是另一台机器和一条不稳定链路，核心问题变成了：连接什么时候建立、字节什么时候到、一次能读多少、对端什么时候关闭、线程要不要一直等。

所以网络 IO 不是单纯的“读写字节”，而是在三件事之间做平衡：

> [!abstract] 网络 IO 的核心
> 连接生命周期、数据边界、等待模型。

这三个词可以贯穿整篇：

- **连接生命周期**：建立连接、读写、半关闭、关闭、异常断开
- **数据边界**：TCP 只给字节流，应用层协议要自己定义消息边界
- **等待模型**：BIO 让线程等，NIO 借助操作系统多路复用能力等，Reactor 把事件分发给 Handler

# 2. Socket 是什么

`Socket` 可以理解为 Java 程序持有的“连接端点”。它不是一个 HTTP 请求，也不是一条业务消息，而是一个可以读写字节的 TCP 连接端点。

JDK 1.8.0_201 的 `Socket` 源码里维护了连接状态：

```java
private boolean created = false;
private boolean bound = false;
private boolean connected = false;
private boolean closed = false;
private boolean shutIn = false;
private boolean shutOut = false;
```

这说明 `Socket` 同时包含两层含义：

- **连接状态**：有没有创建、绑定、连接、关闭
- **字节通道**：通过 `InputStream` 读，通过 `OutputStream` 写

JDK 的 `Socket#getInputStream()` 和 `Socket#getOutputStream()` 会先检查连接是否关闭、是否已连接、输入或输出方向是否 shutdown，再返回真正的流对象。也就是说，流不是孤立存在的，它依附于 socket 的连接状态。

## 2.1. 一次读写发生了什么

一个简化的发送流程是：

```text
Java 程序
  |
  | out.write(bytes)
  v
JVM / native socket 调用
  |
  v
内核 socket 发送缓冲区
  |
  v
TCP 协议栈切分、重传、拥塞控制
  |
  v
网络
```

接收方向相反：

```text
网络
  |
  v
TCP 协议栈校验、排序、去重
  |
  v
内核 socket 接收缓冲区
  |
  | in.read(buffer)
  v
Java 程序的 byte[]
```

这里有两个很关键的缓冲区：

| 缓冲区 | 作用 | 影响 |
|--------|------|------|
| 发送缓冲区 | 暂存应用写出的字节，等待 TCP 发送 | 对端慢、网络慢时，写操作可能阻塞或只写出一部分 |
| 接收缓冲区 | 暂存已按序到达、可交给应用的数据 | 没有数据时，阻塞读会等待；非阻塞读可能返回 0 |

所以 `write()` 不是“数据已经到达对端应用”，而是“字节交给了本机协议栈”；`read()` 也不是“读一个请求”，而是“从内核接收缓冲区取一段当前可交付的字节”。

## 2.2. 阻塞到底在等什么

BIO 里的阻塞不是 JVM 在空转，而是线程进入内核等待某个条件满足：

| 操作 | 可能等待什么 |
|------|--------------|
| `connect()` | 三次握手完成或超时 |
| `accept()` | 有新连接完成握手并进入 accept 队列 |
| `read()` | 接收缓冲区出现可交付字节、对端关闭、超时或异常 |
| `write()` | 发送缓冲区有空间可写，或者发生异常 |

JDK `SocketInputStream#read(byte[], int, int)` 最终会走到 native 的 `socketRead0`，并且会根据返回结果区分：

- `n > 0`：读到了若干字节
- `-1`：EOF，对端正常关闭了输出方向
- `SocketTimeoutException`：设置了 `SO_TIMEOUT` 后，等待超时
- `SocketException: Connection reset`：连接被重置，常见于对端异常关闭或 RST

这也是为什么生产代码不能无限期阻塞。最少要考虑：

```java
socket.connect(address, 3000); // 连接超时
socket.setSoTimeout(5000);     // 读超时
```

# 3. TCP 和 HTTP 的层次

用 `Socket` 连 `example.com:80` 时，代码可能这样写：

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

这段代码容易让人误会：明明在讲 TCP，为什么写的是 HTTP？

原因是：`Socket` 只负责把字节送到 `example.com:80`，但 `80` 端口后面通常是 HTTP 服务器。HTTP 服务器期待收到 HTTP 请求格式，所以发送内容必须是：

```http
GET / HTTP/1.1
Host: example.com

```

分层关系是：

```text
TCP：负责可靠、有序地传输字节
HTTP：规定这些字节如何表示请求、响应、Header、Body
浏览器 Network 面板：把 HTTP 解析结果按请求维度展示出来
```

所以 Chrome Network 里看到的“一个请求”，不是 TCP 天然提供的边界，而是浏览器解析 HTTP 后展示出来的应用层视图。

> [!warning] 这个示例不是完整 HTTP 客户端
> `in.read(buffer)` 只演示 Socket 读写。真实 HTTP 响应可能需要多次 `read()`，并且要根据 HTTP 响应行、Header、`Content-Length`、`Transfer-Encoding: chunked` 等规则解析完整响应。

如果你自己写客户端和服务端，可以完全不用 HTTP。例如约定：

```text
PING\n
```

服务端返回：

```text
PONG\n
```

这就是一个极简的自定义应用层协议。Redis、MySQL、MQTT、Dubbo、自定义 RPC 都可以跑在 TCP 之上，它们的区别不在于 TCP，而在于 TCP 字节流里装的协议格式不同。

# 4. TCP 没有消息边界

TCP 是字节流协议。**它保证字节可靠、有序到达**，但不保证应用层 `write()` 和 `read()` 一一对应。

更准确地说：

> [!important]
> TCP 有传输层的 segment，但不会把应用层消息边界暴露给 `Socket.read()`。

假设客户端连续发送三条业务消息：

```text
A
B
C
```

服务端应用层可能读到：

```text
一次 read：A
一次 read：A + B
第一次 read：A 的前半段，第二次 read：A 的后半段 + B
一次 read：A + B + C 的一部分
```

但不会读到“跳过 A 的 B、C”。如果网络上 B、C 先到，A 还没到，TCP 协议栈会先缓存乱序数据，等 A 到达后再把连续有序的字节交给应用层。

所以这里要区分两个“边界”：

| 层次 | 有没有边界 | 应用能不能直接看到 |
|------|------------|--------------------|
| IP packet / TCP segment | 有 | 不能按业务消息方式依赖 |
| TCP 字节流 | 只有顺序，没有消息边界 | `Socket.read()` 看到的是这一层 |
| HTTP 请求 / Redis 命令 / RPC 请求 | 有 | 需要应用层协议解析出来 |

## 4.1. 粘包和半包

“粘包”和“半包”不是 TCP 出错，而是应用层把字节流当成消息流来读导致的现象。

错误直觉：

```java
// 错误：不能假设一次 read 就读到一条完整消息
int len = in.read(buffer);
handle(buffer, len);
```

可能出现：

- **粘包**：多条业务消息被一次 `read()` 读到
- **半包**：一条业务消息被多次 `read()` 才读完整

正确做法是定义应用层协议，也叫 framing：

| 协议方式 | 示例 | 适用场景 | 风险 |
|----------|------|----------|------|
| 固定长度 | 每条消息 128 字节 | 格式固定、设备协议 | 浪费空间，扩展性差 |
| 分隔符 | `\n` 结尾 | 文本协议、命令协议 | body 中出现分隔符要转义 |
| 长度前缀 | 前 4 字节表示 body 长度 | RPC、IM、网关协议 | 要限制最大长度，避免 OOM |

长度前缀协议的读取逻辑是：

```text
累积字节到 receiveBuffer
  |
  v
如果不足 4 字节，继续读
  |
  v
解析 bodyLength
  |
  v
如果剩余字节不足 bodyLength，继续读
  |
  v
切出一条完整消息
  |
  v
如果还有剩余字节，继续解析下一条
```

伪代码可以写成：

```java
while (receiveBuffer.readableBytes() >= 4) {
    receiveBuffer.markReaderIndex();
    int bodyLength = receiveBuffer.readInt();

    if (bodyLength < 0 || bodyLength > MAX_FRAME_LENGTH) {
        throw new ProtocolException("bad frame length: " + bodyLength);
    }

    if (receiveBuffer.readableBytes() < bodyLength) {
        receiveBuffer.resetReaderIndex();
        break;
    }

    byte[] body = new byte[bodyLength];
    receiveBuffer.readBytes(body);
    handleMessage(body);
}
```

这个逻辑背后的关键不是“循环读满”四个字，而是：**应用层必须维护一个累积缓冲区和解析状态**。

# 5. 操作系统视角

Java 的 `Socket`、`ServerSocket`、`SocketChannel` 最终都要落到操作系统的 socket 和文件描述符上。理解这一层，线上排查时才知道自己看到的连接、端口、fd、队列分别对应什么。

## 5.1. Socket 在 OS 里是什么

在 Linux 里，socket 也是一种文件描述符。Java 代码里拿到的是对象，操作系统里真正参与调度和 IO 的是 fd。

可以这样理解：

```text
Java Socket / SocketChannel
  |
  v
JDK SocketImpl / native 方法
  |
  v
操作系统文件描述符 fd
  |
  v
内核 socket 结构、发送缓冲区、接收缓冲区、TCP 状态机
```

所以连接数高的时候，问题不只在 Java 堆内存，也可能出现在：

- 进程打开的 fd 数量
- 系统允许的最大 fd 数量
- TCP 连接状态堆积
- accept 队列或 SYN 队列
- 发送/接收缓冲区占用
- 端口耗尽或大量 `TIME_WAIT`

## 5.2. 服务器上怎么看连接情况

生产 Linux 机器上，最常用的是 `ss`。它比老的 `netstat` 更推荐。

查看监听端口：

```bash
ss -lntp
```

常见字段含义：

| 字段 | 含义 |
|------|------|
| `LISTEN` | 进程正在监听端口 |
| `Local Address:Port` | 本地监听地址和端口 |
| `Peer Address:Port` | 对端地址和端口，监听状态通常是 `*:*` |
| `Process` | 端口属于哪个进程 |

查看某个端口的连接：

```bash
ss -antp | grep ':8080'
```

按 TCP 状态统计：

```bash
ss -ant | awk 'NR > 1 {count[$1]++} END {for (s in count) print s, count[s]}'
```

常见状态要能解释：

| 状态 | 直觉 | 常见关注点 |
|------|------|------------|
| `LISTEN` | 服务端正在监听 | 端口是否启动、是否绑定到预期地址 |
| `ESTAB` | 连接已建立 | 长连接数量、是否异常偏高 |
| `SYN-SENT` | 本端发起连接，等待握手 | 下游不可达、网络抖动、连接超时 |
| `SYN-RECV` | 服务端收到 SYN，握手未完成 | SYN 队列压力、半连接堆积 |
| `CLOSE-WAIT` | 对端已关闭，本端还没关闭 | 应用可能没有及时 close |
| `TIME-WAIT` | 本端主动关闭后的等待状态 | 短连接过多、端口复用和连接池配置 |

> [!tip] 排查重点
> `CLOSE-WAIT` 多，优先查应用是否忘记关闭连接；`TIME-WAIT` 多，不一定是故障，要结合谁主动关闭、短连接比例、端口是否耗尽判断。

## 5.3. 怎么看进程 fd

先找进程：

```bash
jps -l
```

或者：

```bash
ps -ef | grep java
```

看进程打开了多少 fd：

```bash
ls /proc/<pid>/fd | wc -l
```

看 socket fd：

```bash
ls -l /proc/<pid>/fd | grep socket
```

看进程限制：

```bash
cat /proc/<pid>/limits | grep 'open files'
```

也可以用：

```bash
lsof -p <pid> | wc -l
lsof -iTCP -sTCP:ESTABLISHED -p <pid>
```

如果日志里出现：

```text
java.net.SocketException: Too many open files
```

通常说明进程 fd 打满了。排查方向包括：

- 连接没有关闭，导致 fd 泄漏
- 短时间连接数暴涨
- 文件、日志、jar、pipe 等非 socket fd 也占用了上限
- `ulimit -n` 或 systemd `LimitNOFILE` 太小

## 5.4. accept 队列和 backlog

服务端不是调用 `accept()` 后连接才开始出现。TCP 握手完成后，连接会先进入内核维护的队列，等待应用调用 `accept()` 取走。

简化理解：

```text
客户端 SYN
  |
  v
SYN 队列：半连接，握手还没完全完成
  |
  v
accept 队列：握手完成，等待应用 accept
  |
  v
ServerSocket.accept()
```

如果应用线程卡住，或者 accept 处理太慢，队列可能堆积。表现可能是：

- 客户端连接超时
- 服务端连接建立慢
- `SYN-RECV` 偏多
- 监听端口存在，但请求进不来

Java 里 `ServerSocket` 可以传 backlog：

```java
ServerSocket serverSocket = new ServerSocket(8080, 1024);
```

但 backlog 不是越大越好，它还受操作系统参数影响，例如 Linux 的 `somaxconn`。面试里可以记住一句：**backlog 是应用层 accept 速度和内核排队能力之间的缓冲，不是解决慢业务的根本方案**。

## 5.5. IO 多路复用借了什么能力

IO 多路复用解决的问题是：一个线程怎么同时等待很多 fd 的 IO 就绪。

没有多路复用时，直觉上只能这样：

```text
线程 A 阻塞等 fd1
线程 B 阻塞等 fd2
线程 C 阻塞等 fd3
```

多路复用后，可以这样：

```text
一个线程把 fd1、fd2、fd3... 交给内核
  |
  v
内核帮忙等待这些 fd 的就绪状态
  |
  v
有 fd 就绪后，线程被唤醒，处理对应 fd
```

Linux 常见能力包括 `select`、`poll`、`epoll`：

| 机制 | 直觉 | 主要问题 |
|------|------|----------|
| `select` | 传一组 fd 给内核，内核告诉哪些可读写 | fd 数量限制，集合拷贝和扫描成本高 |
| `poll` | 用数组描述 fd，突破部分数量限制 | 仍然需要线性扫描 |
| `epoll` | 先注册 fd，后续等待就绪事件 | 更适合大量连接，尤其是大量空闲连接 |

Java NIO 的 `Selector` 是跨平台抽象，底层在不同系统上会映射到不同实现。在 Linux 上常见是 epoll，在 macOS/BSD 上常见是 kqueue。

> [!important]
> 多路复用等待的是 fd 的“就绪”，不是帮你完成业务协议解析。`Selector` 告诉你某个 `SocketChannel` 可读，应用仍然要自己 `read()`、累积字节、拆包、处理半包粘包。

# 6. BIO 模型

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

执行模型是：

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

BIO 的优势是简单，代码符合直觉；问题是连接数上来后，线程数量会先成为瓶颈。

## 6.1. 一连接一线程的问题

如果一个连接对应一个线程，那么 1 万个长连接就可能需要接近 1 万个线程。即使很多连接只是空闲等待，线程也会占用：

- 栈内存
- 调度资源
- 上下文切换成本
- 排查复杂度

这就是 BIO 不适合高并发长连接的根本原因：**大量线程被用来等待 IO，而不是执行业务计算**。

但 BIO 并不是过时无用。它适合：

- 连接数少
- 请求处理逻辑简单
- 内部管理工具
- 同步客户端
- 学习网络协议原理

# 7. NIO 改变了等待模型

NIO 的关键不是“单次读写更快”，而是 **用少量线程管理大量连接的就绪事件**。

BIO 的等待方式是：

```text
线程 1 等连接 A
线程 2 等连接 B
线程 3 等连接 C
```

NIO 的等待方式是：

```text
一个 Selector 等很多 Channel
哪个 Channel 就绪，就处理哪个
```

`SocketChannel` 支持非阻塞连接、读、写；`Selector` 负责多路复用。JDK 1.8.0_201 的 `Selector` 注释里描述了三类 key 集合：

| 集合 | 含义 |
|------|------|
| key set | 当前注册到 Selector 的所有 channel |
| selected-key set | 已经就绪、等待程序处理的 key |
| cancelled-key set | 已取消、等待下次选择时清理的 key |

服务端模型可以理解为：

```text
ServerSocketChannel 注册 OP_ACCEPT
SocketChannel 注册 OP_READ / OP_WRITE
  |
  v
Selector.select()
  |
  v
遍历 selectedKeys
  |
  v
根据 readyOps 执行 accept/read/write
  |
  v
处理完从 selectedKeys 移除 key
```

`SocketChannel.validOps()` 返回：

```java
SelectionKey.OP_READ | SelectionKey.OP_WRITE | SelectionKey.OP_CONNECT
```

而 `ServerSocketChannel` 主要关心 `OP_ACCEPT`。

## 7.1. 和 epoll 的关系

`Selector` 是 Java 层抽象，`epoll` 是 Linux 内核提供的 IO 多路复用能力。可以粗略对应成：

```text
channel.register(selector, OP_READ)
  |
  v
把 fd 和关心的事件注册到内核多路复用机制

selector.select()
  |
  v
线程阻塞，等待内核返回就绪 fd

selectedKeys
  |
  v
Java 把就绪 fd 包装回 SelectionKey / Channel 给应用处理
```

这也是为什么 NIO 能用少量线程管理大量连接：线程不需要逐个连接阻塞等待，而是把“等谁可读、谁可写”的工作交给操作系统。

## 7.2. 就绪不等于完成

NIO 最容易误解的是“就绪事件”的含义。

| 事件 | 含义 | 不代表什么 |
|------|------|------------|
| `OP_ACCEPT` | 有连接可以 accept | 后续请求已经完整到达 |
| `OP_READ` | 读操作有机会推进 | 一条完整业务消息已经到达 |
| `OP_WRITE` | 写操作有机会推进 | 待发送数据可以一次写完 |
| `OP_CONNECT` | 非阻塞连接可以继续完成 | 连接已经天然可用，仍要 `finishConnect()` |

非阻塞 `read()` 的返回值也要区分：

| 返回值 | 含义 |
|--------|------|
| `n > 0` | 读到 n 个字节 |
| `0` | 当前没有读到数据，非阻塞模式下常见 |
| `-1` | 对端正常关闭输出方向 |

非阻塞 `write(buffer)` 也不保证一次写完。内核发送缓冲区空间不足时，它可能只写出一部分，甚至返回 0。

## 7.3. ByteBuffer 状态切换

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

`clear()` 不会清空数组内容，只是重置 `position`、`limit`、`mark`，让旧数据可以被覆盖。

如果还有未处理完的数据，不能直接 `clear()`，要用 `compact()` 把未读数据移动到前面，再继续接收新数据。

## 7.4. 写事件为什么更容易写错

多数时候 socket 都是“可写”的。如果一直注册 `OP_WRITE`，Selector 可能频繁唤醒，导致 CPU 空转。

正确思路是：

- 没有待发送数据时，不注册 `OP_WRITE`
- 有数据没写完时，注册 `OP_WRITE`
- 写完后，取消 `OP_WRITE`

也就是说，`OP_WRITE` 更像“发送缓冲区从满变得可继续写”的通知，而不是每个连接默认都长期关注的事件。

## 7.5. Selector 常见坑

手写 NIO 容易踩的坑通常不在 API 名字，而在状态管理：

- 遍历 `selectedKeys` 后要 `remove()`，否则下次循环可能重复处理
- `interestOps` 表示你关心什么事件，`readyOps` 表示这次实际就绪什么事件
- key 被 `cancel()` 后不会立刻从所有集合消失，而是在后续选择操作中清理
- 业务处理不能长期占用 selector 线程，否则其他连接的事件无法及时处理
- 非阻塞读写要配合每个连接自己的输入缓冲区、输出队列和协议解析状态

# 8. Reactor 模型

NIO 只是提供了非阻塞 Channel 和 Selector。Reactor 是在 NIO 之上的编程模型，它解决的是：**就绪事件来了之后，怎么分发、由谁处理、业务逻辑放在哪里**。

最小 Reactor 流程：

```text
Selector.select()
  |
  v
事件就绪
  |
  v
Reactor 分发事件
  |
  v
Handler 执行 accept/read/write
```

## 8.1. 三种常见形态

| 模型 | 结构 | 优点 | 问题 |
|------|------|------|------|
| 单 Reactor 单线程 | 一个线程处理 accept、read、write、业务 | 简单 | 任意慢操作都会拖住全部连接 |
| 单 Reactor 多线程 | Reactor 做 IO，业务丢给线程池 | IO 和业务分离 | 单个 Reactor 仍负责所有连接事件 |
| 主从 Reactor 多线程 | boss 接收连接，worker 处理读写 | 扩展性更好 | 线程模型和状态管理更复杂 |

主从 Reactor 可以理解为：

```text
Boss Reactor
  |
  | accept 新连接
  v
Worker Reactor 1 / Worker Reactor 2 / Worker Reactor N
  |
  | read / decode / encode / write
  v
业务线程池
```

核心原则是：**IO 线程不要做耗时业务**。如果在 IO 线程里查数据库、调下游 RPC、执行复杂计算，就会让这个线程负责的所有连接一起变慢。

# 9. Netty 把复杂度工程化

真实项目里通常不会直接手写复杂 NIO，而是使用 Netty、Tomcat、Undertow 等成熟框架。

Netty 的价值不是“替你调用 `Selector.select()`”，而是把网络程序里反复出现的复杂度抽象出来：

| 底层问题 | Netty 抽象 |
|----------|------------|
| 一个线程管理多个连接 | `EventLoop` |
| 一个连接的生命周期 | `Channel` |
| 入站/出站处理链 | `ChannelPipeline` |
| 业务处理单元 | `ChannelHandler` |
| 字节缓冲和引用计数 | `ByteBuf` |
| 半包粘包 | `ByteToMessageDecoder`、各种 frame decoder |
| 出站排队和写入 | outbound handler、write buffer |

## 9.1. EventLoop

`EventLoop` 本质上是一个事件循环线程。一个 `EventLoop` 可以绑定多个 `Channel`，但一个 `Channel` 通常只绑定到一个 `EventLoop`。

这样做的好处是：同一个连接上的 IO 事件天然串行，很多状态不需要加锁；代价是不能在 EventLoop 线程里执行耗时任务。

## 9.2. Pipeline

`ChannelPipeline` 把网络处理拆成一串 Handler：

```text
字节流
  |
  v
拆包 Decoder
  |
  v
协议对象 Decoder
  |
  v
业务 Handler
  |
  v
编码 Encoder
  |
  v
字节流写回
```

这就是为什么 Web 框架能让你直接拿到 Request 对象：底层已经有人帮你完成了字节读取、协议解析、对象封装。

## 9.3. 背压和慢客户端

高性能网络程序不仅要会读，还要知道什么时候别继续写。

如果对端读取很慢，本端发送缓冲区和应用层待发送队列会堆积。轻则内存上涨，重则 OOM。Netty 通过写缓冲区水位线、`Channel.isWritable()`、异步 write future 等机制，让应用有机会做限流、丢弃、降级或断开连接。

# 10. 关闭连接的细节

网络连接关闭不只是 `close()` 一个动作。要区分几个状态：

| 场景 | 表现 | 说明 |
|------|------|------|
| 对端正常关闭输出 | `read()` 返回 `-1` | TCP FIN，表示对端不会再发送数据 |
| 本端主动关闭 | `socket.close()` / `channel.close()` | 关闭连接资源 |
| 半关闭 | `shutdownOutput()` / `shutdownInput()` | 只关闭一个方向 |
| 异常断开 | `Connection reset`、超时、网络不可达 | 通常要按异常路径清理连接 |

JDK 的 `Socket` 注释说明，关闭 `getInputStream()` 返回的输入流会关闭关联 socket；`getOutputStream()` 也类似。因此不要随意只关闭 socket 的输入流或输出流，除非你确实希望连接结束。

生产服务还要考虑：

- 空闲连接清理
- 心跳和读超时
- 写超时或发送队列上限
- 优雅关闭时不再接收新连接，等待存量请求结束
- 连接泄漏和文件描述符耗尽

# 11. BIO、NIO、AIO 怎么选

| 模型 | 直觉 | 优点 | 代价 | 适用场景 |
|------|------|------|------|----------|
| BIO | 一个连接主要由一个线程等 | 简单、易调试 | 连接多时线程成本高 | 少量连接、同步客户端、教学 |
| NIO | 少量线程等大量连接事件 | 扩展性好 | 编程复杂，半包/状态机难写 | 高并发网络服务、框架底层 |
| AIO | 操作系统完成后回调 | 理论上更异步 | 平台差异和 Java 服务端生态较弱 | Java 服务端较少直接使用 |

生产选型更直接：

- 写普通 HTTP 服务：用 Spring MVC、Tomcat、Undertow，不直接碰底层 Socket
- 写高性能 TCP 服务：优先 Netty
- 写简单同步客户端：BIO Socket 足够
- 学网络底层：手写 BIO 和 NIO 各一版 echo server

面试里更重要的是解释“为什么”：

- 连接数少、请求短、同步调用多：BIO 成本低，足够简单
- 长连接多、空闲等待多：NIO/Reactor 更合适
- 协议复杂、吞吐要求高：Netty 比手写 NIO 更可靠
- 瓶颈在数据库或下游 RPC：换 NIO 不会自动提升整体吞吐

# 12. 面试追问

## 12.1. BIO 和 NIO 的本质区别是什么

BIO 是线程等待 IO；NIO 是 Selector 等待多个连接的就绪事件。区别不只是 API，而是等待模型不同。

BIO 中，线程和连接容易绑定；NIO 中，线程和连接解耦，一个线程可以管理很多连接。

## 12.2. NIO 一定比 BIO 快吗

不一定。连接数少、逻辑简单时，BIO 的代码路径更直接，调试成本更低。NIO 的优势主要在大量连接和大量等待场景。

如果瓶颈是业务计算、数据库、下游 RPC，换成 NIO 不会自动解决问题。

## 12.3. 为什么 TCP 要自己处理半包粘包

因为 TCP 只提供字节流，不提供业务消息边界。消息边界属于应用层协议的责任。HTTP、Redis、MySQL、Dubbo 都是在 TCP 之上定义自己的协议格式。

更准确地说，不是“TCP 要自己处理”，而是“基于 TCP 的应用层协议要自己处理”。

## 12.4. 为什么浏览器能按请求展示

因为浏览器不是直接展示 TCP 字节流，而是解析了 HTTP 协议。Chrome Network 面板里的 request/response 是应用层视图；底层同样经历了 socket 读写、HTTP 解析、body 组装这些步骤。

## 12.5. OP_WRITE 为什么不能一直注册

因为 socket 大多数时候都是可写的。一直关注 `OP_WRITE` 会让 Selector 频繁返回，造成无意义的循环。只有存在没写完的待发送数据时，才需要关注写事件。

## 12.6. Netty 为什么重要

手写 NIO 要处理非阻塞读写、连接生命周期、半包粘包、buffer 管理、线程模型、背压、异常传播等大量细节。Netty 把这些通用复杂度封装成 `Channel`、`EventLoop`、`Pipeline`、`Handler`、`ByteBuf` 等模型，让业务更关注协议和处理逻辑。

## 12.7. 服务器上怎么判断连接是否异常

先用 `ss -lntp` 确认端口是否在监听，再用 `ss -antp | grep ':端口'` 看连接状态分布。

如果 `ESTAB` 很多，要判断是不是正常长连接；如果 `CLOSE-WAIT` 很多，优先怀疑应用没有及时关闭连接；如果 `SYN-RECV` 很多，要关注握手和队列压力；如果 `TIME-WAIT` 很多，要结合短连接比例和主动关闭方判断。

同时要看进程 fd：

```bash
ls /proc/<pid>/fd | wc -l
cat /proc/<pid>/limits | grep 'open files'
```

连接问题最后经常会落到三个方向：连接状态是否异常、fd 是否耗尽、应用是否及时 accept/read/write/close。

## 12.8. IO 多路复用到底复用了什么

复用的不是业务线程，也不是业务请求，而是**一个线程等待多个 fd 就绪的能力**。

`select`、`poll`、`epoll` 都是操作系统提供的多路复用机制。Java NIO 的 `Selector` 把这些能力封装成跨平台 API。应用注册感兴趣的事件，线程调用 `select()` 阻塞等待，内核在 fd 就绪时唤醒线程。

# 13. 总结

学习 Java 网络 IO 时，要抓住一条递进链：

```text
Socket 是连接端点
  |
  v
TCP 提供可靠有序的字节流
  |
  v
应用层协议定义消息边界
  |
  v
操作系统用 fd、socket 缓冲区和 TCP 状态机承载连接
  |
  v
BIO 用线程等待 IO
  |
  v
NIO 用 Selector 借助 OS 多路复用等待多个连接事件
  |
  v
Reactor 组织事件分发和线程职责
  |
  v
Netty 把这些复杂度工程化
```

如果只记 API，很容易停在“会写 demo”；如果能讲清楚连接、缓冲、边界、等待和线程模型，就能应对 2-2/P7 常见的网络 IO 追问。
