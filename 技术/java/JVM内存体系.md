---
title: JVM 内存体系
tags:
  - Java
  - JVM
  - 内存
  - GC
aliases:
  - JVM Memory
  - Java 内存区域
doc_id: 2f896931b2
---

# 1. 运行时内存区域

JVM 运行时内存区域可以先按“线程共享”和“线程私有”来记。

![JVM 运行时内存区域](/img/cdn_f0cadca7.png)

## 1.1. Java 堆

Java 堆是最重要的内存区域，因为大多数对象实例和数组都分配在这里。

直觉上，堆就是“对象仓库”。业务代码里 `new User()`、`new HashMap<>()`、`new byte[]`，绝大多数最终都会进入堆。

```java
User user = new User();
byte[] data = new byte[1024 * 1024];
```

这里有两个层次：

- `user` 这个局部变量引用在当前线程的栈帧里。
- `new User()` 创建出来的对象本体在堆里。

堆是 GC 的主战场。绝大多数线上内存泄露，说的是对象仍然被引用，GC 判断它“还活着”，所以不能回收。

常见堆问题：

| 现象 | 可能原因 |
|------|----------|
| 老年代持续上涨，Full GC 后不回落 | 长生命周期对象泄露、缓存无界、集合未清理 |
| Young GC 频繁 | 瞬时对象分配太快、接口 QPS 高、序列化/反序列化产生大量临时对象 |
| 大对象直接进入老年代 | 大数组、大字符串、大报文、批量查询结果过大 |
| `java.lang.OutOfMemoryError: Java heap space` | 堆空间不足或对象无法回收 |

## 1.2. 虚拟机栈

虚拟机栈是线程私有的。每个 Java 线程都有自己的栈。

方法调用时，JVM 会创建一个栈帧。栈帧里保存：

- 局部变量表：方法参数、局部变量、对象引用。
- 操作数栈：字节码执行过程中的临时计算空间。
- 动态链接：指向运行时常量池中方法、字段等符号引用。
- 方法返回地址：方法执行完回到哪里。

例如：

```java
public int add(int a, int b) {
    int c = a + b;
    return c;
}
```

`a`、`b`、`c` 这些局部变量会在当前方法栈帧的局部变量表里。注意：如果局部变量是对象引用，那么引用在栈帧里，对象本体通常在堆里。

虚拟机栈常见异常：

| 异常 | 典型原因 |
|------|----------|
| `StackOverflowError` | 递归太深、循环调用、栈帧过多 |
| `OutOfMemoryError: unable to create new native thread` | 线程太多，进程或系统无法再为线程分配栈和系统资源 |

`-Xss` 可以设置每个线程的栈大小。栈越大，单线程能承受的递归深度越高，但同等内存下可创建线程数越少。

## 1.3. 本地方法栈

本地方法栈服务于 native 方法，也就是 Java 通过 JNI 调用 C/C++ 等本地代码时使用的栈空间。

日常业务开发很少直接感知它，但遇到以下场景要意识到 native 内存风险：

- 使用 JNI 库。
- 使用压缩、加密、图像处理、机器学习推理等 native 组件。
- 使用部分高性能中间件客户端或系统库。

这类内存不一定能从 Java heap dump 里直接看到，排查时需要结合 RSS、Native Memory Tracking、native profiler 或组件自身指标。

## 1.4. 程序计数器

程序计数器也是线程私有的，用来记录当前线程执行到哪一条字节码指令。

它很小，但很重要。多线程切换时，线程恢复执行需要知道“上次执行到哪里了”，程序计数器就是这个位置记录。

这个区域一般不会成为线上内存问题的主角，面试中知道它是线程私有、记录字节码执行位置即可。

## 1.5. 方法区与元空间

方法区是 JVM 规范中的概念，用来存放类相关信息，例如：

- 类名、父类、接口。
- 字段信息。
- 方法信息。
- 运行时常量池。
- 类加载器相关数据。

在 HotSpot 中，JDK 8 之前通常用永久代实现方法区；JDK 8 起移除了永久代，改用 **元空间 Metaspace**，元空间使用 native memory。

这就带来一个关键变化：

```text
JDK 7 及以前：类元数据主要受永久代大小限制
JDK 8 及以后：类元数据进入元空间，占用本地内存
```

元空间常见问题：

| 现象 | 可能原因 |
|------|----------|
| `OutOfMemoryError: Metaspace` | 加载类太多、动态生成类太多、类加载器泄露 |
| 应用频繁热部署后内存上涨 | 旧 ClassLoader 没释放，类元数据无法卸载 |
| 大量动态代理类 | CGLIB、ByteBuddy、JDK Proxy、脚本引擎生成类过多 |

元空间参数：

| 参数 | 作用 |
|------|------|
| `-XX:MetaspaceSize` | 触发元空间 GC 的初始阈值，不是硬上限 |
| `-XX:MaxMetaspaceSize` | 元空间最大值，建议线上显式配置 |
| `-XX:CompressedClassSpaceSize` | 压缩类指针空间大小 |

方法区和堆的区别可以这样讲：

> 堆主要放对象实例，方法区/元空间主要放“类的描述信息”。对象是类的实例，类元数据描述这个类有哪些字段、方法、父类和常量。

# 2. 对象如何进入内存

理解内存区域之后，下一步要理解对象从创建到回收的路径。

以一行代码为例：

```java
Order order = new Order();
```

它背后至少发生几件事：

1. JVM 确认 `Order` 类是否已经加载、解析和初始化。
2. 在堆上为对象分配内存。
3. 将对象内存初始化为零值。
4. 设置对象头，比如 Mark Word、类型指针。
5. 执行构造方法。
6. 将对象引用赋给局部变量 `order`。

## 2.1. 对象优先分配在哪里

大多数普通对象优先在新生代 Eden 区分配。

```text
Eden 分配
  |
  | Eden 不够
  v
触发 Young GC
  |
  | 存活对象复制到 Survivor 或晋升老年代
  v
继续分配
```

这是分代收集的基本直觉：大部分对象“朝生夕死”，所以把新对象集中放在新生代，通过 Young GC 快速回收。

但不是所有对象都一定先进入 Eden：

- 大对象可能直接进入老年代。
- TLAB 分配失败时，可能走慢路径。
- 开启逃逸分析后，部分对象可能被标量替换，甚至不真正分配到堆上。

## 2.2. TLAB

TLAB 是 Thread Local Allocation Buffer，线程本地分配缓冲区。

如果多个线程都在堆上分配对象，每次都抢同一把锁会很慢。JVM 会在 Eden 里给每个线程切一小块私有区域：

```text
Eden
├── TLAB of Thread A
├── TLAB of Thread B
└── TLAB of Thread C
```

线程在自己的 TLAB 里分配对象，通常只需要移动指针，速度很快。TLAB 用完或对象太大时，再走慢路径申请新的空间。

这解释了为什么 Java 对象分配并不一定慢：大量小对象分配本质上是指针碰撞，真正贵的是对象存活太久导致 GC 压力。

## 2.3. 对象头

HotSpot 对象通常由三部分组成：

```text
对象 = 对象头 + 实例数据 + 对齐填充
```

对象头里常见信息：

- Mark Word：哈希码、GC 年龄、锁状态等。
- Klass Pointer：指向类元数据的类型指针。
- 数组长度：只有数组对象才有。

这和锁也有关。`synchronized` 的锁状态、偏向锁/轻量级锁/重量级锁等信息，都会和对象头里的 Mark Word 产生关系。可以和 [[synchronized]] 一起复习。

# 3. GC 管什么

GC 不是“看到内存高就回收”。GC 只回收它认为不可达的对象。

判断对象是否可回收，核心不是引用计数，而是 **可达性分析**：

```text
GC Roots
  |
  v
一层层沿引用关系往下找
  |
  v
能到达：存活
不能到达：可回收
```

## 3.1. GC Roots

常见 GC Roots 包括：

- 虚拟机栈中的局部变量引用。
- 方法区/元空间中类静态属性引用。
- 运行时常量池中的引用。
- JNI native 引用。
- 活跃线程对象。
- 被锁持有的对象。

例如：

```java
public class CacheHolder {
    private static final Map<String, byte[]> CACHE = new HashMap<>();
}
```

如果 `CACHE` 是静态变量，它会被类元数据引用，属于从 GC Roots 可达的一条链。只要不断往里面放数据，即使业务上“不再需要”，GC 也不能回收。这就是典型的 Java 堆泄露。

## 3.2. 分代回收

多数 HotSpot GC 都利用了分代假设：

- 大部分对象很快死亡。
- 少数对象会存活很久。

所以堆通常可以理解为：

```text
Java 堆
├── 新生代
│   ├── Eden
│   ├── Survivor 0
│   └── Survivor 1
└── 老年代
```

Young GC 主要回收新生代，频率高但单次范围小。Old GC / Full GC 涉及老年代或更多区域，代价通常更高。

对象晋升老年代常见原因：

- 年龄达到晋升阈值。
- Survivor 放不下。
- 大对象直接进入老年代。
- 动态年龄判断导致提前晋升。

## 3.3. 不同 GC 的记忆方式

面试不一定要把每个收集器算法背成论文，但要知道它们解决的问题。

| 收集器 | 直觉 | 适合关注点 |
|--------|------|------------|
| Serial | 单线程收集，简单直接 | 客户端、小堆 |
| Parallel | 多线程吞吐优先 | 批处理、吞吐优先 |
| CMS | 老年代并发标记清除，降低停顿 | JDK 8 常见，关注碎片和浮动垃圾 |
| G1 | 分 Region 管理，按收益回收 | 大堆、可预测停顿 |
| ZGC/Shenandoah | 低延迟 GC | 超大堆、低停顿需求 |

如果面试聚焦 JDK 8，重点掌握 Parallel、CMS、G1。如果面试公司使用 JDK 17，则重点补 G1 默认行为和 ZGC 基本思路。

# 4. 直接内存

直接内存是 JVM 堆外的一块 native memory，常用于 NIO、Netty、文件映射等场景。它和 [[Java网络IO]] 的 NIO 部分强相关。

普通堆内 `byte[]` 适合 Java 代码访问，但操作系统 IO 最终要和 native buffer 交互。如果频繁在 Java 堆和 native 内存之间拷贝，成本会比较高。直接内存让 Java 侧通过 `DirectByteBuffer` 持有一块堆外内存，在部分 IO 场景下减少拷贝。

JDK 8 中 `ByteBuffer.allocateDirect(capacity)` 最终会创建 `DirectByteBuffer`。源码中能看到三件事：

```java
Bits.reserveMemory(size, cap);
base = unsafe.allocateMemory(size);
cleaner = Cleaner.create(this, new Deallocator(base, size, cap));
```

含义是：

1. `Bits.reserveMemory` 先统计和校验直接内存额度。
2. `Unsafe.allocateMemory` 真正在堆外申请内存。
3. `Cleaner` 绑定释放逻辑，在 `DirectByteBuffer` 不可达后释放堆外内存。

直接内存不是完全脱离 JVM 管理，但它的数据不在 Java 堆里。堆 dump 看不到那块大内存本体，只能看到谁引用着 `DirectByteBuffer`。

## 4.1. 直接内存上限

直接内存可以通过：

```bash
-XX:MaxDirectMemorySize=512m
```

限制上限。直接内存超过限制时，可能抛：

```text
java.lang.OutOfMemoryError: Direct buffer memory
```

但在容器中还要注意另一种情况：JVM 还没来得及抛 direct OOM，进程 RSS 已经打满 cgroup limit，被 OOM killer 杀掉。

所以线上内存预算不能只看 `-Xmx`：

```text
容器内存 > Xmx + MaxDirectMemorySize + Metaspace + 线程栈 + CodeCache + 其他 native 开销
```

## 4.2. 直接内存监控

监控直接内存常用三层视角：

| 视角 | 工具/指标 | 作用 |
|------|-----------|------|
| JVM buffer pool | `BufferPoolMXBean` | 看 direct buffer count、capacity、memoryUsed |
| JVM native memory | NMT + `jcmd VM.native_memory` | 看 native memory 分类和增量 |
| 进程/容器 | RSS、cgroup memory | 看进程真实内存是否逼近 limit |

`BufferPoolMXBean` 示例：

```java
List<BufferPoolMXBean> pools = ManagementFactory.getPlatformMXBeans(BufferPoolMXBean.class);
for (BufferPoolMXBean pool : pools) {
    if ("direct".equals(pool.getName())) {
        System.out.println(pool.getCount());
        System.out.println(pool.getTotalCapacity());
        System.out.println(pool.getMemoryUsed());
    }
}
```

NMT 示例：

```bash
-XX:NativeMemoryTracking=summary
jcmd <pid> VM.native_memory summary
jcmd <pid> VM.native_memory baseline
jcmd <pid> VM.native_memory summary.diff
```

典型排查信号：

```text
heap used 稳定，GC 后不涨
RSS / cgroup memory 持续上涨
direct buffer capacity 或 NMT 相关项持续上涨
```

这时就要怀疑直接内存、native 内存、线程栈或内存映射，而不是继续只盯老年代。

# 5. OOM 类型

OOM 的价值不只是“内存不够”，而是它告诉你哪块内存先撑不住。

| OOM 信息 | 常见含义 | 优先排查 |
|----------|----------|----------|
| `Java heap space` | Java 堆放不下对象 | heap dump、对象引用链、缓存/集合/大对象 |
| `GC overhead limit exceeded` | GC 花大量时间但回收很少 | 堆泄露、老年代压力、对象存活率高 |
| `Metaspace` | 元空间不足 | 类加载器泄露、动态代理、热部署 |
| `Direct buffer memory` | 直接内存不足 | NIO/Netty direct buffer、`MaxDirectMemorySize` |
| `unable to create new native thread` | 创建线程失败 | 线程数、`-Xss`、系统 ulimit、容器 pid/memory |
| `Requested array size exceeds VM limit` | 数组长度超过 JVM 限制 | 超大数组、文件一次性读入、批量查询过大 |

排查 OOM 时，不要第一反应就是“加内存”。更稳的路径是：

1. 确认 OOM 类型。
2. 判断是 Java 堆、元空间、直接内存、线程还是容器总内存。
3. 保留现场：日志、GC 日志、heap dump、jfr、NMT、容器事件。
4. 找到增长来源。
5. 修复代码或参数，再补监控和压测。

# 6. 线上排查路径

线上看到“内存高”，先不要急着下结论。内存问题最怕把不同口径混在一起。

## 6.1. 先分清口径

常见口径：

| 指标 | 含义 |
|------|------|
| heap used | Java 堆已使用 |
| old gen used | 老年代已使用 |
| metaspace used | 元空间已使用 |
| direct memory used | direct buffer 使用估算 |
| RSS / RES | 进程实际常驻物理内存 |
| cgroup memory usage | 容器维度内存使用 |

如果 `heap used` 高，是 Java 堆问题概率大。

如果 `heap used` 稳定但 RSS 高，要看直接内存、元空间、线程栈、CodeCache、native 内存。

如果容器 memory 高但 JVM 指标都不高，要继续看：

- 是否有多个进程。
- 是否有 page cache 口径影响。
- 是否 native 库分配。
- 是否线程数暴涨。
- 是否 mmap 文件映射。

## 6.2. Java 堆排查

Java 堆问题的核心证据是 heap dump。

常用命令：

```bash
jmap -dump:format=b,file=heap.hprof <pid>
jcmd <pid> GC.heap_dump heap.hprof
```

分析时重点看：

- Dominator Tree：谁占用 retained size 最大。
- GC Roots 引用链：为什么对象还活着。
- 大集合：`HashMap`、`ArrayList`、缓存、队列。
- 大数组：`byte[]`、`char[]`、`Object[]`。
- 类实例数量异常：某类对象数量远超预期。

典型结论表达：

> 老年代上涨不是因为 GC 不工作，而是这些对象从 GC Roots 可达。要看是谁持有引用，而不是只看对象大小。

## 6.3. 元空间排查

元空间上涨时，重点看类数量和类加载器。

常用方向：

- `jcmd <pid> VM.classloader_stats`
- `jcmd <pid> GC.class_histogram`
- Arthas `classloader`
- heap dump 中看 ClassLoader 引用链

常见原因：

- 热部署导致旧 ClassLoader 无法释放。
- 动态代理类持续生成。
- 脚本引擎、表达式引擎反复生成类。
- 应用不断加载不同版本 jar 或插件。

## 6.4. 线程内存排查

线程太多会带来两类问题：

- 每个线程都有栈空间，消耗 native memory。
- 线程调度和上下文切换增加 CPU 成本。

常用命令：

```bash
jstack <pid>
jcmd <pid> Thread.print
top -H -p <pid>
```

重点看：

- 线程总数是否异常。
- 是否不断创建业务线程。
- 线程池是否无界。
- 是否有大量 WAITING/TIMED_WAITING 但无法释放。
- `-Xss` 是否过大。

如果出现 `unable to create new native thread`，不要只看堆，要同时看线程数、系统线程限制、容器 pid limit 和进程 RSS。

## 6.5. 堆外排查

堆外排查的关键是证明：

```text
Java 堆稳定，但进程内存上涨
```

然后再拆：

- direct buffer 是否上涨。
- NMT 哪类 native memory 上涨。
- 线程数是否上涨。
- 是否 mmap 大文件。
- 是否 native 库或 allocator 泄露。

命令组合：

```bash
jcmd <pid> VM.native_memory summary
jcmd <pid> VM.native_memory summary.diff
jcmd <pid> Thread.print
```

如果怀疑 Netty：

- 看 direct memory allocator 指标。
- 临时打开或提高 `ResourceLeakDetector` 级别。
- 检查异常分支和异步链路是否漏 `release()`。

# 7. 容器内存

现在 Java 服务大多跑在容器里，JVM 内存配置必须和容器 limit 一起看。

一个常见错误是：

```text
容器 limit = 4G
-Xmx = 4G
```

这看似把内存用满，实际非常危险。因为 Java 进程除了堆以外，还需要元空间、直接内存、线程栈、CodeCache、GC 内部结构和 native 开销。

更合理的思路是：

```text
容器 limit = 4G
-Xmx = 2.5G ~ 3G
剩余空间留给堆外、元空间、线程栈、CodeCache、native 开销
```

具体比例取决于应用类型：

| 应用类型 | 内存预算重点 |
|----------|--------------|
| 普通 Spring Boot 服务 | 堆、元空间、线程栈 |
| 网关 / RPC 高吞吐服务 | 堆、直接内存、线程栈 |
| 大量动态代理/脚本服务 | 元空间 |
| 批处理/报表服务 | 堆、大对象、临时数组 |
| native 组件重的服务 | native memory、RSS |

JDK 8 的容器感知能力和具体小版本有关；JDK 10+ 对容器内存识别更完善。线上不要只依赖默认值，关键参数建议显式配置并压测验证。

# 8. 面试回答框架

如果面试官问“JVM 内存区域有哪些”，不要只背表。可以这样回答：

“我会先按线程共享和线程私有来拆。线程共享的主要是 Java 堆和方法区/元空间，堆放对象实例和数组，是 GC 的主战场；元空间放类元数据、运行时常量池等，JDK 8 后使用 native memory。线程私有的包括虚拟机栈、本地方法栈和程序计数器，虚拟机栈保存方法栈帧、局部变量和返回信息，程序计数器记录当前线程执行位置。除此之外，Java 进程还会使用直接内存、CodeCache、线程栈和其他 native 内存，所以线上排查不能只看 heap used，还要看 RSS、cgroup memory、direct buffer、metaspace 和线程数。”

如果面试官继续问“线上内存涨怎么排查”，可以这样回答：

“我会先分清指标口径：是 heap used 涨，还是 RSS/cgroup memory 涨。如果 heap used 和老年代持续上涨，重点看 GC 后是否回落，保留 heap dump，用 MAT 看 retained size 和 GC Roots 引用链。如果 heap 稳定但 RSS 涨，就转向堆外，查看 direct buffer 的 `BufferPoolMXBean` 指标、NMT 的 native memory diff、线程数和 mmap/native 库。如果是 Metaspace OOM，就看类加载器、动态生成类和热部署泄露。如果是 native thread OOM，就看线程数、`-Xss`、ulimit 和容器 pid/memory limit。最后根据根因修复代码或参数，并补资源基线告警。”

# 9. 复习自测

## 9.1. 为什么 `-Xmx` 不等于 Java 进程最大内存？

`-Xmx` 只限制 Java 堆。Java 进程还会使用元空间、直接内存、线程栈、CodeCache、JNI/native 内存等，所以进程 RSS 可能远大于 heap used。

## 9.2. 为什么 heap dump 看不到直接内存本体，却还能辅助定位直接内存泄露？

直接内存的数据在堆外，heap dump 看不到那块 native memory。但直接内存通常由 Java 对象持有，例如 `DirectByteBuffer` 或 Netty `ByteBuf`。heap dump 可以看这些对象的引用链，判断是谁让它们无法释放。

## 9.3. `StackOverflowError` 和 `unable to create new native thread` 有什么区别？

`StackOverflowError` 通常是单个线程调用栈太深，栈空间被打满。`unable to create new native thread` 是进程或系统无法再创建新线程，常见原因是线程数过多、每线程栈太大、系统限制或容器资源不足。

## 9.4. 元空间泄露的本质是什么？

元空间放类元数据。类卸载通常需要对应 ClassLoader 不再可达。如果旧 ClassLoader 被线程、静态变量、缓存或框架引用住，它加载过的类也无法卸载，元空间就可能持续上涨。

## 9.5. 老年代上涨一定是内存泄露吗？

不一定。也可能是业务流量增加、缓存预热、对象生命周期变长、大对象增多或 GC 参数导致晋升过快。是否泄露要看 GC 后是否回落、对象数量是否持续增长、引用链是否符合业务预期。

# 10. 关联笔记

- [[JMM]]
- [[Java网络IO]]
- [[synchronized]]
- [[ThreadPoolExecutor]]
