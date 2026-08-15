---
title: Java 文件 IO
date: 2026-05-29
tags:
  - Java
  - IO
  - 文件系统
aliases:
  - File IO
  - Java IO流
doc_id: "503acd0079"
---

# 1. 先建立直觉

文件 IO 的本质不是“读写文件”这么简单，而是：**Java 程序通过一套抽象，把磁盘上的字节搬进内存，或者把内存里的字节刷到磁盘**。

可以把它想成一条水管：

- `InputStream` 是从外部流向程序的管道，负责“读”
- `OutputStream` 是从程序流向外部的管道，负责“写”
- `Reader` / `Writer` 是在字节之上加了一层字符解码/编码
- `BufferedInputStream` / `BufferedReader` 是给管道加水箱，减少频繁访问底层系统资源
- `FileChannel` 是另一种通道模型，围绕 `ByteBuffer` 和文件位置进行读写

> [!tip] 先记住一句话
> Java 文件 IO 可以先按两条主线理解：**BIO 面向流，适合顺序读写；NIO 面向 Channel 和 Buffer，适合更强的位置控制和吞吐优化**。

# 2. BIO：用流顺序读写文件

BIO 的直觉是：程序调用 `read()` / `write()` 后，线程会等待这次 IO 完成，然后继续往下执行。它简单、直接，也最符合“从文件里读一段、往文件里写一段”的顺序处理场景。

对于普通文件处理，BIO 并不落后。读取配置、处理日志、拷贝中小文件、逐行解析文本，用流模型往往更清晰。真正要警惕的是：不要把慢文件 IO 放在核心请求线程里，也不要用没有缓冲的小粒度读写去放大系统调用成本。

## 2.1. 字节流处理原始数据

`InputStream` / `OutputStream` 面向的是 `byte`。图片、视频、压缩包、PDF、网络协议报文，本质都是字节，所以优先用字节流。

JDK 1.8.0_201 中 `InputStream` 的核心方法非常克制：

```java
public abstract int read() throws IOException;

public int read(byte b[]) throws IOException {
    return read(b, 0, b.length);
}
```

`read()` 返回 `int` 而不是 `byte`，是为了能表达两类信息：

- `0 ~ 255`：读到的真实字节
- `-1`：流已经结束

如果返回 `byte`，就无法区分真实数据 `0xFF` 和结束标记 `-1`。

## 2.2. 字符流处理文本

`Reader` / `Writer` 面向的是字符。它们适合处理 `.txt`、`.csv`、`.json`、`.xml`、日志等文本文件。

但磁盘上没有“字符”，只有字节。所谓字符流，本质是：

```text
磁盘字节 -> Charset 解码 -> Java char/String
Java char/String -> Charset 编码 -> 磁盘字节
```

因此，字符流最容易出问题的地方不是 API，而是 **字符集**。

```java
try (BufferedReader reader = Files.newBufferedReader(
        Paths.get("app.log"),
        StandardCharsets.UTF_8)) {
    String line;
    while ((line = reader.readLine()) != null) {
        System.out.println(line);
    }
}
```

> [!warning] 不要依赖平台默认字符集
> `FileReader` 和 `FileWriter` 使用平台默认字符集。面试和生产中更推荐 `Files.newBufferedReader(path, charset)`、`InputStreamReader(input, charset)` 这类显式指定字符集的写法。

## 2.3. 从 FileInputStream 看底层

`FileInputStream` 是文件字节输入流。源码里有几个关键字段：

```java
private final FileDescriptor fd;
private final String path;
private FileChannel channel = null;
private volatile boolean closed = false;
```

这说明它不是把文件内容一次性读进来，而是持有一个 **文件描述符**。文件描述符可以理解为操作系统打开文件后返回给进程的“句柄”。之后的读操作，都是通过这个句柄向操作系统请求数据。

`FileInputStream(File file)` 的创建过程大致是：

1. 检查安全权限
2. 检查路径是否合法
3. 创建 `FileDescriptor`
4. 调用 native 方法打开文件

```java
fd = new FileDescriptor();
fd.attach(this);
path = name;
open(name);
```

真正打开文件的 `open0(name)` 是 native 方法，这意味着它最终会进入操作系统层面。

### 2.3.1. 为什么不能忘记 close

文件流占用的不只是 Java 堆内存，还包括操作系统文件描述符。如果只等 GC 回收，可能在高并发或大量文件处理时先把文件描述符耗尽。

文件描述符可以理解为操作系统给进程分配的“打开文件号码牌”。`FileInputStream` 打开文件后，后续读操作不再每次通过路径查找文件，而是通过这个 fd 向操作系统发起 `read`。`close()` 的核心作用就是关闭底层 fd，把这张号码牌还给操作系统。

如果文件流长期不关闭，fd 会一直被当前进程占用。进程可同时打开的 fd 数量有上限，耗尽后再打开文件或创建 socket 时，就可能出现：

```text
java.io.FileNotFoundException: xxx (Too many open files)
java.net.SocketException: Too many open files
```

推荐始终使用 `try-with-resources`：

```java
Path source = Paths.get("source.bin");
Path target = Paths.get("target.bin");

try (InputStream in = new BufferedInputStream(Files.newInputStream(source));
     OutputStream out = new BufferedOutputStream(Files.newOutputStream(target))) {
    byte[] buffer = new byte[8192];
    int len;
    while ((len = in.read(buffer)) != -1) {
        out.write(buffer, 0, len);
    }
}
```

这里有一个容易忽略的点：`read(buffer)` 返回的是 **本次实际读到的长度**，不一定填满整个数组，所以写出时必须用 `out.write(buffer, 0, len)`。

## 2.4. 缓冲解决什么问题

如果每次只读 1 个字节，就可能触发大量底层 IO 调用。磁盘、系统调用、内核态用户态切换都比普通内存访问贵得多。

`BufferedInputStream` 的思路是：**先从底层流批量读一批字节放进内部数组，应用每次读取时优先从数组里拿**。

JDK 1.8.0_201 中默认缓冲区大小是：

```java
private static int DEFAULT_BUFFER_SIZE = 8192;
```

它内部维护了几个关键变量：

| 字段 | 含义 |
|------|------|
| `buf` | 内部缓冲区 |
| `count` | 缓冲区中有效数据的结束位置 |
| `pos` | 下一次读取的位置 |
| `markpos` | `mark()` 记录的位置，未标记时为 `-1` |
| `marklimit` | `reset()` 仍然有效的最大回读范围 |

可以把 `BufferedInputStream` 理解成这样：

```text
应用 read()
   |
   v
缓冲区还有数据？-- 是 --> 直接从 byte[] 返回
   |
   否
   v
从底层 FileInputStream 批量读取到 byte[]
   |
   v
再返回应用需要的数据
```

> [!tip] 缓冲不是越大越好
> 缓冲区太小，系统调用频繁；太大，会占用更多内存，也不一定提升吞吐。普通文件拷贝常用 `8KB`、`16KB`、`64KB` 作为起点，根据场景压测调整。

## 2.5. BIO 的阻塞边界

传统 `java.io` 文件流属于阻塞式 IO。阻塞不是缺点，而是一种简单清晰的模型：

```text
调用 read()
  如果数据还没准备好，线程等待
  数据准备好后，线程继续执行
```

对于文件 IO，阻塞通常表现为线程等待磁盘或文件系统返回数据。相比网络 IO，文件 IO 的阻塞更容易接受，因为文件读写一般是本地资源访问，延迟相对可控。

但在这些场景里要谨慎：

- 同时处理大量大文件
- 在线请求线程里做慢文件读写
- 日志、导出、上传下载与核心链路耦合
- 容器或云盘环境中磁盘性能波动明显

生产中常见做法是把大文件处理放到异步任务、专门线程池或对象存储直传链路中，避免拖慢核心请求线程。

# 3. NIO：用 Channel 和 Buffer 读写文件

`FileInputStream` 源码里有一个 `FileChannel channel` 字段，并提供 `getChannel()`。这说明传统流和 NIO 并不是完全割裂的。

`InputStream` / `OutputStream` 更像面向“顺序读写”的水管；`FileChannel` 更像面向“文件位置和缓冲区”的通道。

## 3.1. 文件 NIO 不等于非阻塞

Java 里的 NIO 更准确地说是 **New IO**，不是所有场景都等价于 **Non-blocking IO**。对于文件读写，`FileChannel.read(buffer)` / `FileChannel.write(buffer)` 默认仍然是阻塞调用：如果底层磁盘、文件系统、网络盘暂时没有返回，当前线程还是会等待。

文件 NIO 的价值主要不是“非阻塞”，而是引入了 `Channel + Buffer` 这套更底层的读写模型，并提供了普通流不方便表达的能力，比如指定位置读写、内存映射、`transferTo` / `transferFrom` 等。

> [!tip] 面试表达
> NIO 在网络场景中常和 `Selector`、非阻塞 `SocketChannel` 绑定；但 `FileChannel` 本身不是 selectable channel，文件 IO 里的 NIO 通常仍然是阻塞模型。

## 3.2. FileChannel 与 ByteBuffer

```java
try (FileChannel in = FileChannel.open(source, StandardOpenOption.READ);
     FileChannel out = FileChannel.open(target,
             StandardOpenOption.CREATE,
             StandardOpenOption.WRITE,
             StandardOpenOption.TRUNCATE_EXISTING)) {
    ByteBuffer buffer = ByteBuffer.allocateDirect(64 * 1024);
    while (in.read(buffer) != -1) {
        buffer.flip();
        while (buffer.hasRemaining()) {
            out.write(buffer);
        }
        buffer.clear();
    }
}
```

这段代码里最关键的是 `ByteBuffer` 的状态切换：

- `write mode`：`channel.read(buffer)` 把数据写入 buffer
- `flip()`：切换为读模式，让程序从 buffer 读数据
- `channel.write(buffer)` 把 buffer 中的数据写到目标
- `clear()`：清空位置标记，准备下一轮写入 buffer

> [!warning] `write()` 也可能没有一次写完
> `FileChannel.write(buffer)` 返回本次写出的字节数，不能假设一次调用就写完整个 buffer，所以要配合 `while (buffer.hasRemaining())`。

## 3.3. FileChannel 适合什么场景

`FileChannel` 的优势不是“名字更新”，而是它提供了 BIO 流不擅长的能力：

- 可以通过 `position()` 控制文件读写位置
- 可以用 `ByteBuffer` 明确管理数据在内存中的状态
- 可以使用 `transferTo` / `transferFrom` 尝试利用更高效的数据传输路径
- 可以配合 `MappedByteBuffer` 做内存映射文件

如果只是逐行读文本，`FileChannel` 反而会让代码变重；如果要做大文件传输、随机位置读写、文件切片处理，它就更有价值。

## 3.4. MappedByteBuffer：把文件映射成内存

`MappedByteBuffer` 是：**不再显式调用 `read()` 把文件内容搬到 byte 数组，而是把文件的一段区域映射到进程虚拟内存中，后续像访问内存一样访问文件内容**。

```java
try (FileChannel channel = FileChannel.open(path, StandardOpenOption.READ)) {
    MappedByteBuffer buffer = channel.map(
            FileChannel.MapMode.READ_ONLY,
            0,
            channel.size());

    while (buffer.hasRemaining()) {
        byte b = buffer.get();
        // 处理 b
    }
}
```

它背后的关键不是“文件已经一次性加载进内存”，而是操作系统建立了文件区域与虚拟内存地址之间的映射。程序访问某个页面时，如果该页还不在内存中，会触发缺页中断，再由操作系统把对应文件页加载进来。

`MappedByteBuffer` 适合：

- 大文件随机读
- 文件索引、消息队列 commit log、存储引擎数据文件
- 多次访问同一段文件内容，避免反复显式 `read`

它也有几个面试常问的限制：

- 映射建立本身有成本，小文件不一定划算
- 写入 `READ_WRITE` 映射后，数据最终会回写到文件，但回写时机由操作系统控制
- 需要强制刷盘时用 `MappedByteBuffer.force()`
- 映射的生命周期跟 `MappedByteBuffer` 对象相关，关闭 `FileChannel` 不会立刻让映射失效
- JDK 8 中单个映射区域大小受 `Integer.MAX_VALUE` 限制，大文件通常要分段映射

> [!warning] MappedByteBuffer 不是堆内存
> 它操作的是堆外内存和操作系统页缓存相关的区域，减少了显式的用户态 byte[] 拷贝，但也意味着释放时机、缺页开销、刷盘时机都更依赖操作系统和 JVM 实现。

## 3.5. 零拷贝：减少用户态和内核态之间的数据搬运

传统文件传输通常会经历这样的路径：

```text
磁盘 -> 内核页缓存 -> 用户态 buffer -> 内核 socket/file 缓冲区 -> 目标设备
```

这里至少有两类成本：

- 数据在内核态和用户态之间来回拷贝
- 每次 `read` / `write` 都要发生系统调用和上下文切换

`FileChannel.transferTo` / `transferFrom` 的思路是：**让操作系统在内核态尽量直接完成文件和目标 Channel 之间的数据传输**。

```java
try (FileChannel in = FileChannel.open(source, StandardOpenOption.READ);
     FileChannel out = FileChannel.open(target,
             StandardOpenOption.CREATE,
             StandardOpenOption.WRITE,
             StandardOpenOption.TRUNCATE_EXISTING)) {
    long position = 0;
    long size = in.size();
    while (position < size) {
        long transferred = in.transferTo(position, size - position, out);
        if (transferred <= 0) {
            break;
        }
        position += transferred;
    }
}
```

所谓“零拷贝”不是完全没有拷贝，而是**避免把文件内容先拷贝到 Java 用户态 buffer，再从用户态拷贝回内核态**。在文件发送到 socket 的场景中，底层常见实现会利用 `sendfile` 这类系统调用，让数据从文件系统页缓存更直接地进入网络发送路径。

要注意三点：

- `transferTo` / `transferFrom` 可能没有一次传完，要根据返回值循环
- 零拷贝依赖操作系统和目标 Channel 类型，不是所有场景都一定触发最优路径
- 它优化的是数据搬运路径，不改变文件 IO 仍可能阻塞的事实

# 4. 性能优化演进

文件 IO 的性能优化不是从“慢 API”一路换到“快 API”，而是不断减少不同层面的成本：减少系统调用、减少内存拷贝、减少 GC 压力、减少重复加载、减少用户态参与。

## 4.1. InputStream：先把代码写对

最基础的文件读取通常从 `InputStream` 开始：

```java
try (InputStream in = new FileInputStream(path.toFile())) {
    int b;
    while ((b = in.read()) != -1) {
        // 处理单个字节
    }
}
```

这种写法最大的问题是粒度太小。每次读一个字节，可能导致大量方法调用甚至底层 IO 调用，吞吐很差。实际使用时至少要配合 byte 数组或 `BufferedInputStream`：

```java
byte[] buffer = new byte[8192];
int len;
while ((len = in.read(buffer)) != -1) {
    // 处理 buffer[0, len)
}
```

这一阶段优化的是：**减少小粒度读取带来的调用次数和系统调用压力**。

适用场景：

- 普通文件读取
- 中小文件拷贝
- 文本、图片、压缩包等常规顺序处理

## 4.2. ByteBuffer：把读写模型交给 Channel

`FileChannel + ByteBuffer` 把数据搬运改成了通道模型。相比 `InputStream`，它不一定天然更快，但它提供了更强的控制能力：

- `position` 支持随机位置读写
- `ByteBuffer` 明确区分写模式和读模式
- 可以配合 scatter/gather、`transferTo`、`map` 等 NIO 能力

如果使用堆内 `ByteBuffer.allocate()`，数据路径大致是：

```text
内核页缓存 -> 用户态堆内 ByteBuffer -> 应用处理
```

这一阶段优化的是：**从流式顺序读写升级为可控制位置和缓冲状态的通道模型**。

适用场景：

- 需要随机位置读写
- 需要和其他 Channel 组合
- 需要更明确地控制 buffer 状态

## 4.3. DirectByteBuffer：减少堆内中转

`ByteBuffer.allocateDirect()` 分配的是堆外内存。它的意义在于：native IO 可以直接使用这块堆外内存，避免某些情况下为了调用操作系统 IO 而在堆内数组和 native 临时缓冲区之间再复制一次。

数据路径可以粗略理解为：

```text
内核页缓存 -> 用户态堆外 DirectByteBuffer -> 应用处理
```

它减少的是：**堆内 byte[] 到 native 内存之间的额外中转，以及大块堆内数组带来的 GC 压力**。

但 direct buffer 不是越多越好：

- 分配和释放成本比普通堆内 buffer 高
- 生命周期不如普通对象直观
- 适合复用，不适合频繁创建销毁

适用场景：

- 大块 IO
- 高频 Channel 读写
- 网络 IO、文件 IO 中可复用的缓冲区

## 4.4. MappedByteBuffer：把显式读写变成内存映射

`MappedByteBuffer` 进一步改变模型：不再先 `read` 到用户态 buffer，而是把文件区域映射到进程虚拟地址空间。程序访问某个 offset 时，如果对应页还没加载，操作系统通过缺页机制把文件页调入内存并建立映射。

它优化的是：

- 减少显式 `read/write` 系统调用
- 避免从内核页缓存再拷贝到独立用户态 buffer
- 让随机访问像数组访问一样直接
- 把页面加载、淘汰、回写交给操作系统虚拟内存机制

但 mmap 不是小文件万能优化。小文件不一定适合 mmap，原因不是“小文件不能映射”，而是：

- 建立映射本身需要系统调用、VMA 管理、页表维护等成本
- 首次访问页面仍然可能触发缺页中断
- 小文件通常可以一次 `read` 到内存，代码简单且成本可控
- mmap 的释放时机、刷盘时机、异常场景更复杂

所以小文件用普通 `Files.readAllBytes`、`Files.readString` 或缓冲流一次性读取，往往更简单，性能也未必比 mmap 差。mmap 更适合大文件、随机访问、重复访问同一文件区域、存储引擎这类场景。

适用场景：

- 大文件随机读写
- 文件索引
- 消息队列 commit log
- 存储引擎数据文件

## 4.5. 零拷贝：让内核直接搬运

如果目标是“把文件内容传给另一个 Channel”，例如文件发送到 socket，应用其实不一定需要看见文件内容。此时再把数据读到 Java buffer 里，只是中转。

`transferTo` / `transferFrom` 的优化方向是：**尽量让操作系统在内核态完成文件页缓存到目标 Channel 的传输**。

它优化的是：

- 避免文件内容进入 Java 用户态 buffer
- 减少内核态和用户态之间的数据拷贝
- 减少上下文切换和系统调用次数

适用场景：

- 静态文件下载
- 文件转发
- 大文件从磁盘发送到网络
- 应用不需要解析文件内容，只负责搬运

## 4.6. 一张表串起来

| 阶段 | 主要优化点 | 适用场景 | 代价 |
|------|------------|----------|------|
| `InputStream` + byte[] | 减少单字节读写 | 普通顺序文件处理 | 控制能力弱 |
| `FileChannel` + heap `ByteBuffer` | 位置控制、Channel 模型 | 随机读写、通道组合 | 仍有用户态 buffer 拷贝 |
| `allocateDirect()` | 减少堆内中转和 GC 压力 | 大块、高频、可复用 IO | 分配释放成本高 |
| `MappedByteBuffer` | mmap 映射、减少显式 read/write 和用户态拷贝 | 大文件随机访问、存储文件 | 缺页、释放、刷盘复杂 |
| `transferTo/transferFrom` | 内核态直接搬运，减少用户态参与 | 文件传输、静态资源发送 | 不适合需要解析内容的场景 |

# 5. 易混点

## 5.1. `flush()` 和 `close()`

`flush()` 是把缓冲区中还没写出去的数据推给底层流；`close()` 是关闭资源，通常会先触发 flush。

写文件时不要用“程序结束了自然会写出去”作为假设。尤其是 `BufferedOutputStream`、`BufferedWriter`，数据可能还停留在用户态缓冲区里。

## 5.2. `available()` 不是文件总大小

`InputStream.available()` 表示“不阻塞情况下估计还能读多少字节”，不是通用的文件长度 API。要获取文件大小，用：

```java
long size = Files.size(path);
```

## 5.3. 字节流和字符流不要混用得太随意

文本可以用字节流读出来再手动解码，但必须明确字符集。二进制文件不要用字符流，否则编码转换可能破坏原始字节。

## 5.4. 为什么 `InputStream.read(byte[])` 不一定读满数组

因为 IO 流表达的是“从外部数据源尽量取一段数据”，而不是“必须填满你的 buffer”。底层数据源可能暂时只有一部分数据可读，也可能已经到达末尾。

正确写法永远以返回值为准：

```java
int len;
while ((len = in.read(buffer)) != -1) {
    out.write(buffer, 0, len);
}
```

## 5.5. 为什么装饰器模式在 IO 中很典型

`FileInputStream` 负责从文件读原始字节，`BufferedInputStream` 增加缓冲能力，`DataInputStream` 增加基本类型读取能力。每一层只增强一个职责，可以自由组合：

```java
InputStream in = new DataInputStream(
        new BufferedInputStream(
                new FileInputStream("data.bin")));
```

这种结构的好处是避免为每种组合都创建一个类，比如“带缓冲的数据文件输入流”“带校验的数据网络输入流”等。

## 5.6. 文件 IO 会响应中断吗

可以先记住结论：**传统 BIO 文件流通常不响应 `Thread.interrupt()`，NIO 的 `FileChannel` 可以响应中断，但中断不保证文件内容一致性**。

BIO 不响应中断，不是因为“文件操作天然不能中断”，也不是因为“文件写入一旦中断就一定会导致系统无法处理”。更准确地说，是传统 `java.io` 文件流没有接入 Java 的可中断通道机制。

`FileInputStream.read()`、`FileOutputStream.write()` 这类方法最终直接进入 native `read0` / `writeBytes` 路径。线程被 `interrupt()` 时，JVM 只是设置中断标记，并不会自动关闭底层 fd，也不会让正在执行的 native 文件 IO 立刻抛出 `InterruptedException`。

NIO 的 `FileChannel` 不一样。它属于 `InterruptibleChannel` 体系，阻塞 IO 前后会通过 `begin()` / `end()` 注册和清理中断处理逻辑。线程在 `FileChannel` IO 中被中断时，JVM 会关闭 channel，并让当前线程收到 `ClosedByInterruptException`。

但这只是“取消等待”的语义，不是事务语义。一次文件写入被中断时，可能已经写了一部分，也可能还没真正写出去，Java 不会帮你自动回滚文件内容。因此需要自己设计一致性方案：

- 写临时文件，完成后再原子 rename
- 写入长度、校验和、版本号
- 使用 WAL 或追加日志
- 对关键数据调用 `force()` / `sync()` 控制刷盘顺序
- 失败后按协议做恢复或重试

> [!tip] 面试表达
> BIO 不响应中断主要是因为 JVM 的传统文件流没有实现可中断 IO 协议；NIO 能响应中断，是通过关闭 `InterruptibleChannel` 来唤醒阻塞 IO。中断只负责打断等待，不负责保证文件内容一致性。

## 5.7. IO 阻塞时线程是什么状态

文件 IO 阻塞时，Java 线程状态不一定显示为 `WAITING`。在 JVM 线程状态里，传统文件 IO 经常表现为 `RUNNABLE`，栈顶可能停在 native 方法上，例如 `FileInputStream.read0`、`FileOutputStream.writeBytes`、`FileChannelImpl.read/write`。

这看起来反直觉：线程明明在等磁盘或文件系统返回，为什么还是 `RUNNABLE`？原因是 Java 的 `Thread.State` 不是操作系统线程状态的完整映射。对 JVM 来说，这个线程正在执行 native 调用；它没有进入 `Object.wait()`，也没有在 Java monitor 上阻塞，所以不会显示成 Java 语义里的 `WAITING`。

从操作系统视角看，这个内核线程可能处于 sleep、disk sleep、uninterruptible sleep 等状态，具体取决于平台和 IO 类型。从 JVM 视角看，thread dump 里可能仍是 `RUNNABLE`。

排查时不要只看 `RUNNABLE`，要看线程栈：

```text
java.lang.Thread.State: RUNNABLE
    at java.io.FileInputStream.read0(Native Method)
    at java.io.FileInputStream.read(FileInputStream.java:...)
```

这种线程通常不是在烧 CPU，而是卡在 native IO 上等待操作系统返回。

## 5.8. BIO 和 NIO 是替代关系吗

不是。BIO 和 NIO 更像两种使用文件的视角：

- BIO 关注“从流里顺序读写”，写法简单，适合大多数常规文件处理
- NIO 关注“通过通道把数据搬进/搬出 Buffer”，控制力更强，适合位置、吞吐、传输优化诉求更明显的场景

所以不要把 NIO 理解成 BIO 的全面升级。对于文件 IO，选型标准不是 API 新旧，而是当前任务到底需要简单顺序处理，还是需要更强的 Buffer、position、transfer 能力。

# 6. 总结

学习文件 IO 时，不要从类名死记硬背，而要抓住三条主线：

1. 模型维度：BIO 的流模型，还是 NIO 的 Channel/Buffer 模型
2. 数据单位：字节还是字符，是否涉及字符集转换
3. 性能关键：是否需要缓冲，是否需要位置控制、零拷贝或异步化隔离

真正写代码时，优先使用 `java.nio.file.Files` 提供的高层 API；当你需要控制缓冲、编码、位置、吞吐时，再下沉到 Stream、Reader/Writer、Channel。
