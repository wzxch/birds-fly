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
doc_id: 503acd0079
---

# 1. 先建立直觉

文件 IO 的本质不是“读写文件”这么简单，而是：**Java 程序通过一个对象，把磁盘上的字节搬进内存，或者把内存里的字节刷到磁盘**。

可以把它想成一条水管：

- `InputStream` 是从外部流向程序的管道，负责“读”
- `OutputStream` 是从程序流向外部的管道，负责“写”
- `Reader` / `Writer` 是在字节之上加了一层字符解码/编码
- `BufferedInputStream` / `BufferedReader` 是给管道加水箱，减少频繁访问底层系统资源

> [!tip] 先记住一句话
> Java IO 的第一层抽象是 **方向**：输入还是输出；第二层抽象是 **单位**：字节还是字符；第三层抽象是 **增强能力**：缓冲、转换、对象序列化、数据类型读写等。

# 2. 字节流与字符流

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

# 3. 从 FileInputStream 看底层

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

## 3.1. 为什么不能忘记 close

文件流占用的不只是 Java 堆内存，还包括操作系统文件描述符。如果只等 GC 回收，可能在高并发或大量文件处理时先把文件描述符耗尽。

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

# 4. 缓冲解决什么问题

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

# 5. BIO 文件读写模型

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

# 6. NIO 与文件 Channel

`FileInputStream` 源码里有一个 `FileChannel channel` 字段，并提供 `getChannel()`。这说明传统流和 NIO 并不是完全割裂的。

`InputStream` / `OutputStream` 更像面向“顺序读写”的水管；`FileChannel` 更像面向“文件位置和缓冲区”的通道。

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

# 7. 常见任务怎么选

| 场景 | 推荐方式 | 原因 |
|------|----------|------|
| 读取小文本文件 | `Files.readString` 或 `Files.readAllLines` | 代码简单，但不适合大文件 |
| 逐行读大文本 | `Files.newBufferedReader` | 内存稳定，字符集明确 |
| 拷贝二进制文件 | `Files.copy` 或缓冲字节流 | 简单可靠 |
| 处理图片/压缩包 | `InputStream` / `OutputStream` | 不经过字符编码 |
| 高吞吐文件传输 | `FileChannel.transferTo/transferFrom` | 可能利用零拷贝能力 |
| 随机位置读写 | `RandomAccessFile` / `FileChannel` | 支持 position |

# 8. 易混点辨析

## 8.1. `flush()` 和 `close()`

`flush()` 是把缓冲区中还没写出去的数据推给底层流；`close()` 是关闭资源，通常会先触发 flush。

写文件时不要用“程序结束了自然会写出去”作为假设。尤其是 `BufferedOutputStream`、`BufferedWriter`，数据可能还停留在用户态缓冲区里。

## 8.2. `available()` 不是文件总大小

`InputStream.available()` 表示“不阻塞情况下估计还能读多少字节”，不是通用的文件长度 API。要获取文件大小，用：

```java
long size = Files.size(path);
```

## 8.3. 字节流和字符流不要混用得太随意

文本可以用字节流读出来再手动解码，但必须明确字符集。二进制文件不要用字符流，否则编码转换可能破坏原始字节。

# 9. 面试追问

## 9.1. 为什么 `InputStream.read(byte[])` 不一定读满数组

因为 IO 流表达的是“从外部数据源尽量取一段数据”，而不是“必须填满你的 buffer”。底层数据源可能暂时只有一部分数据可读，也可能已经到达末尾。

正确写法永远以返回值为准：

```java
int len;
while ((len = in.read(buffer)) != -1) {
    out.write(buffer, 0, len);
}
```

## 9.2. 为什么装饰器模式在 IO 中很典型

`FileInputStream` 负责从文件读原始字节，`BufferedInputStream` 增加缓冲能力，`DataInputStream` 增加基本类型读取能力。每一层只增强一个职责，可以自由组合：

```java
InputStream in = new DataInputStream(
        new BufferedInputStream(
                new FileInputStream("data.bin")));
```

这种结构的好处是避免为每种组合都创建一个类，比如“带缓冲的数据文件输入流”“带校验的数据网络输入流”等。

# 10. 总结

学习文件 IO 时，不要从类名死记硬背，而要抓住三条主线：

1. 数据单位：字节还是字符
2. 访问方式：顺序流还是通道/随机位置
3. 性能关键：是否需要缓冲，是否在核心线程中阻塞

真正写代码时，优先使用 `java.nio.file.Files` 提供的高层 API；当你需要控制缓冲、编码、位置、吞吐时，再下沉到 Stream、Reader/Writer、Channel。
