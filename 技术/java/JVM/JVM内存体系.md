---
title: JVM 内存体系
tags:
  - Java
  - JVM
  - 内存
aliases:
  - JVM Memory
  - Java 内存区域
doc_id: "2f896931b2"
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

堆是 Java 对象的主要承载区。线上说“堆内存泄露”，本质通常不是对象没人回收，而是对象仍然被某条引用链持有，JVM 认为它还活着，所以不能释放。

HotSpot 的堆通常按对象生命周期拆成几块：

```text
Java 堆
├── 新生代 Young Generation
│   ├── Eden
│   │   ├── TLAB of Thread A
│   │   └── TLAB of Thread B
│   ├── Survivor 0
│   └── Survivor 1
└── 老年代 Old Generation
```

这些区块的直觉是：

| 区块       | 放什么                    | 重点理解                                     |
| -------- | ---------------------- | ---------------------------------------- |
| TLAB     | Eden 中切给单个线程的小块私有分配区   | 小对象优先在这里快速分配，避免多线程抢同一块堆空间                |
| Eden     | 大多数新对象最先进入的区域          | 对象创建很快，生命周期很短的对象会集中出现在这里                 |
| Survivor | Young GC 后仍然存活的对象临时停留区 | 两个 Survivor 轮流作为 from/to，存活对象会在其中复制并增加年龄 |
| Old      | 存活时间长或体积大的对象           | 老年代持续上涨且回收后不下降，通常更需要关注引用链和缓存边界           |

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

- 局部变量表：方法参数、局部变量、对象引用。它名字叫“表”，但不要理解成按变量名查找的 `Map`，更接近一组按编号访问的 slot。
- 操作数栈：字节码执行过程中的临时计算空间。它就是栈式结构，很多字节码指令会把值压入栈顶，再从栈顶弹出值参与计算。
- 动态链接：指向运行时常量池中方法、字段等符号引用。
- 方法返回地址：方法执行完回到哪里。

例如：

```java
public int caller() {
    int x = 10;
    int y = add(x, 20);
    return y * 2;
}

public int add(int a, int b) {
    int sum = a + b;
    return sum;
}
```

进入 `caller()` 时，JVM 会为 `caller` 创建一个栈帧：

- 如果 `caller()` 是实例方法，局部变量表的第 0 个 slot 通常先放隐式参数 `this`；如果是 `static` 方法，就没有这个 `this`。
- `caller()` 虽然没有显式入参，但它执行过程中定义的 `x`、`y` 仍然属于这个方法自己的局部变量，会随着字节码执行逐步写入 `caller` 栈帧的**局部变量表**。
- 执行 `int x = 10` 时，`10` 会先进入**操作数栈**，再被存入局部变量表中的 `x`。
- 执行 `add(x, 20)` 前，JVM 会把 `x` 的值和常量 `20` 压入操作数栈，作为即将调用 `add` 的参数。

在 `add` 栈帧里：

- `a`、`b`、`sum` 放在 `add` 自己的**局部变量表**里，和 `caller` 的 `x`、`y` 互不干扰。
- 执行 `a + b` 时，JVM 会把 `a`、`b` 从局部变量表加载到**操作数栈**，完成加法后得到 `30`，再把 `30` 存回 `sum`。
- `add` 这个方法名在字节码里最初更像一个符号引用，运行时需要通过**动态链接**找到实际要调用的方法入口。多态调用、接口调用之所以能在运行期决定具体目标，也和这套链接与解析机制有关。
- 执行 `return sum` 时，JVM 根据**方法返回地址**回到 `caller` 中 `add(x, 20)` 之后的位置，并把返回值 `30` 交回给 `caller` 的操作数栈。

回到 `caller` 后，`30` 会被存入局部变量表中的 `y`。继续执行 `return y * 2` 时，`y` 和 `2` 又会进入 `caller` 的操作数栈，计算出 `60` 后返回。

所以这四块可以串成一句话：**局部变量表保存当前方法自己的变量，操作数栈负责字节码计算的临时中转，动态链接帮助方法调用在运行时找到目标，方法返回地址保证被调用方法结束后能回到调用点继续执行**。

注意：如果局部变量是对象引用，那么引用在栈帧里，对象本体通常在堆里。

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

这个区域一般不会成为线上内存问题的主角，知道它是线程私有、记录字节码执行位置即可。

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

理解内存区域之后，下一步要理解对象从创建到落入各个内存区的路径。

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

大多数普通对象优先在新生代 Eden 区分配。更准确地说，常见路径是：**先尝试当前线程的 TLAB，TLAB 不合适时再走 Eden 的共享分配路径，极少数大对象或特殊场景可能直接进入老年代，部分对象还可能被 JIT 优化掉，不真正落到堆里**。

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

这是堆分代的基本直觉：大部分对象“朝生夕死”，所以把新对象集中放在新生代；少数存活时间更长的对象，才逐步进入老年代。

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

TLAB 不是线程一创建就永久占住一大块 Eden，它更像“按需申请、用完再补”的分配窗口。HotSpot 会根据线程历史分配速度、Eden 大小、目标 refill 次数等信息动态调整 TLAB 大小；TLAB 在 GC、安全点或重新申请时也会被统计、填充和调整。

#### (1) 线程很多时，TLAB 会不会占满 Eden

有可能造成 Eden 压力，但不是“线程数 × 固定 TLAB 大小”这么简单。

TLAB 的本质是从 Eden 切出去的一段连续空间，所以大量活跃线程同时高频分配时，确实会让 Eden 更快被消耗，甚至增加 Young GC 频率。尤其是以下场景更明显：

- 线程池过大，很多线程同时处理请求并创建临时对象。
- Eden 本身偏小，TLAB 总预算空间有限。
- 每个线程分配速率都很高，TLAB refill 很频繁。
- TLAB 末尾剩余空间无法容纳新对象，产生一定浪费。

但它通常不会无限制地把 Eden 全部“预占死”。原因是：

- TLAB 大小是自适应的，不是每个线程固定拿大块空间。
- 一个线程没有分配需求时，不会持续快速 refill TLAB。
- TLAB 剩余空间太大，但是无法满足当前分配需求时，JVM 可能保留当前 TLAB，让当前对象走共享分配，而不是立刻废弃并申请新 TLAB。
- GC 或安全点需要遍历堆时，会把 TLAB 剩余空间填充成可解析的 dummy object，保证 Eden 在结构上仍然可遍历。

**线程很多会增加 TLAB 对 Eden 的切分和浪费，活跃分配线程越多，Eden 压力越大；但 TLAB 是动态调整、按需 refill 的机制，不是每个线程永久预占固定大块 Eden。真正要关注的是活跃线程数、对象分配速率、Eden 大小和 TLAB waste。**

#### (2) TLAB 分配失败后的慢路径

快路径很简单：当前线程的 TLAB 里还有足够空间，就通过指针碰撞完成分配。

```text
old_top = tlab.top
new_top = old_top + object_size
if new_top <= tlab.end:
    tlab.top = new_top
    return old_top
```

如果当前 TLAB 放不下这个对象，就进入慢路径。JDK 8 HotSpot 的 `CollectedHeap::allocate_from_tlab_slow` 大致做三件事：

1. **看当前 TLAB 剩余空间是否值得保留**：如果剩余空间大于 `refill_waste_limit`，说明直接丢掉太浪费，JVM 会记录一次 slow allocation，并返回 `NULL`，让上层改走 TLAB 外的共享分配路径。
2. **如果剩余空间不值得保留，就废弃当前 TLAB**：把当前 TLAB 清理成可解析状态，计算一个新的 TLAB 大小。
3. **尝试从堆里申请新的 TLAB**：通过 `Universe::heap()->allocate_new_tlab(new_tlab_size)` 从支持 TLAB 的区域申请一段新空间，申请成功后把本次对象放在新 TLAB 开头，并把剩余部分作为该线程后续分配空间。

如果新 TLAB 也申请失败，上层会继续走普通堆分配路径。普通堆分配通常要进入堆的共享 allocation path，需要做更多检查和同步控制；如果空间不足，还可能触发一次 GC，再重试分配。相比 TLAB 里的指针碰撞，这条路径就叫“慢路径”。

这解释了为什么 Java 对象分配并不一定慢：大量小对象分配本质上是 TLAB 内指针碰撞；真正容易造成压力的是对象存活太久、进入老年代，或者大对象、TLAB refill、共享分配和 GC 重试变多。

## 2.3. 逃逸分析与标量替换

逃逸分析回答一个问题：**这个对象会不会跑出当前方法或当前线程的可控范围？**

例如：

```java
public int sum(int a, int b) {
    Point p = new Point(a, b);
    return p.x + p.y;
}
```

如果 JIT 能证明 `p` 没有返回给外部、没有赋给静态字段、没有放进堆上对象、没有传给无法内联分析的方法，那么 `p` 就没有逃逸。既然外部永远拿不到这个对象引用，JVM 就不一定真的要在堆上创建完整的 `Point` 对象。

逃逸分析常见结论可以粗略分三类：

| 类型 | 含义 | 可能优化 |
|------|------|----------|
| 不逃逸 | 对象只在当前方法内部使用 | 标量替换、栈上分配思想、锁消除 |
| 参数逃逸 | 对象传给其他方法，但没有逃出当前线程或全局范围 | 取决于内联和进一步分析 |
| 全局逃逸 | 对象可能被其他线程、静态字段、返回值等持有 | 通常不能消除堆分配 |

标量替换是逃逸分析后的一个重要优化。所谓“标量”，可以理解成不能再拆的小值，例如 `int x`、`int y`；所谓“聚合量”，就是对象这种由多个字段组成的结构。

如果一个对象不逃逸，JIT 可以把：

```java
Point p = new Point(a, b);
return p.x + p.y;
```

优化成类似：

```java
int x = a;
int y = b;
return x + y;
```

这样对象本体不需要分配到堆里，对象头也不需要创建，字段访问也可能变成寄存器或栈上的普通变量访问。严格说，HotSpot 面试里常说的“栈上分配”更多是一种理解方式；实际更常见、也更关键的是 **C2 通过逃逸分析消除分配，并做标量替换**。

相关参数：

| 参数 | 作用 |
|------|------|
| `-XX:+DoEscapeAnalysis` | 开启逃逸分析，JDK 8 C2 默认开启 |
| `-XX:+EliminateAllocations` | 允许基于逃逸分析消除对象分配，默认开启 |
| `-XX:+EliminateLocks` | 允许锁消除，依赖逃逸分析判断对象是否线程私有 |

它对线上问题的意义是：不要只按源码里的 `new` 次数估算堆压力。热点代码经过 JIT 编译后，一些短生命周期、不逃逸的小对象可能根本不会进入堆；但只要对象被返回、放入集合、赋给字段、跨线程传递，优化空间就会明显变小。


# 3. 直接内存

直接内存是 JVM 堆外的一块 native memory，常用于 NIO、Netty、文件映射等场景。它和 [[Java网络IO]] 的 NIO 部分强相关。

普通堆内 `byte[]` 可以参与 IO，比如 `InputStream.read(byte[])`、`OutputStream.write(byte[])` 都是常见写法。关键差异在于：操作系统底层 IO 接口需要的是一段稳定的 native 地址，而 Java 堆对象由 JVM 管理，GC 可能移动对象，所以 JVM 往往需要把堆内数据拷贝到临时 native buffer，或者短时间 pin 住对象，避免它在 IO 期间被移动。

如果高频在 Java 堆和 native 内存之间来回拷贝，成本会比较高；
如果频繁 pin 堆对象，也会增加 GC 的整理和维护成本。

直接内存**让 Java 侧通过 `DirectByteBuffer` 持有一块堆外 native memory，这块内存地址更稳定，在 NIO、Netty、文件映射等场景下可以减少 Java 堆到 native buffer 的额外拷贝和 GC 管理成本。**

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

## 3.1. 直接内存上限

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

## 3.2. 直接内存监控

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

# 4. 常见内存参数

JVM 内存参数不要孤立背。更实用的记法是：**每个参数都在控制一块内存区域，线上配置要和容器 limit、线程数、直接内存使用方式一起算总账**。

## 4.1. 堆参数

| 参数                           | 作用                    | 常见建议                          |
| ---------------------------- | --------------------- | ----------------------------- |
| `-Xms`                       | 初始堆大小                 | 生产环境常和 `-Xmx` 设置一致，避免运行期扩缩容抖动 |
| `-Xmx`                       | 最大堆大小                 | 不能等同于进程最大内存，要给堆外、元空间、线程栈留空间   |
| `-Xmn`                       | 新生代大小                 | JDK 8 常见；也可用比例参数控制            |
| `-XX:NewRatio`               | 老年代与新生代比例             | 例如 `2` 表示老年代:新生代约为 2:1        |
| `-XX:SurvivorRatio`          | Eden 与单个 Survivor 的比例 | 例如 `8` 表示 Eden:S0:S1 约为 8:1:1 |
| `-XX:MaxTenuringThreshold`   | 对象晋升老年代的年龄阈值          | 影响对象在 Survivor 中停留多久          |
| `-XX:PretenureSizeThreshold` | 大对象直接进入老年代阈值          | 主要对部分收集器生效，常用于控制大数组/大报文分配     |

堆参数要结合对象生命周期看：短命对象多，Eden 太小会导致 Young GC 频繁；长生命周期对象多，老年代太小会导致晋升压力和 Full GC 风险。

## 4.2. 栈与线程参数

| 参数 | 作用 | 常见建议 |
|------|------|----------|
| `-Xss` | 每个线程的 Java 栈大小 | 线程很多时不要配太大，否则 native memory 压力会上升 |
| `-XX:ThreadStackSize` | 线程栈大小，单位通常为 KB | 和 `-Xss` 作用接近，实际以 JVM 支持和优先级为准 |

线程数、`-Xss` 和容器内存是联动的。比如一个服务如果创建 1000 个线程，即使每个线程栈只按 1MB 估算，也已经是 1GB 级别的 native memory 预算。

## 4.3. 元空间参数

| 参数 | 作用 | 常见建议 |
|------|------|----------|
| `-XX:MetaspaceSize` | 触发元空间相关回收的初始阈值 | 不是硬上限，过小可能导致较早触发回收 |
| `-XX:MaxMetaspaceSize` | 元空间最大值 | 生产建议显式配置，避免无限挤占 native memory |
| `-XX:CompressedClassSpaceSize` | 压缩类指针空间大小 | 类很多、动态生成类多时需要关注 |

JDK 8 以后元空间使用 native memory，所以 `Metaspace OOM` 和进程 RSS 上涨经常是一起看的。

## 4.4. 直接内存与本地内存参数

| 参数 | 作用 | 常见建议 |
|------|------|----------|
| `-XX:MaxDirectMemorySize` | 直接内存上限 | Netty、NIO、网关类服务建议显式配置 |
| `-XX:NativeMemoryTracking=summary/detail` | 开启 NMT | 排查 native memory 时使用，`detail` 开销更高 |
| `-XX:ReservedCodeCacheSize` | CodeCache 大小 | JIT 编译多、方法多的服务可关注 |

直接内存不是 Java heap，heap dump 看不到真实数据块。排查时要结合 direct buffer 指标、NMT 和进程 RSS。

## 4.5. OOM 现场参数

| 参数                                     | 作用                       | 常见建议                          |
| -------------------------------------- | ------------------------ | ----------------------------- |
| `-XX:+HeapDumpOnOutOfMemoryError`      | OOM 时自动导出 heap dump      | 生产建议开启                        |
| `-XX:HeapDumpPath=/path`               | heap dump 输出路径           | 确保磁盘空间足够，路径可写                 |
| `-XX:ErrorFile=/path/hs_err_pid%p.log` | JVM 崩溃日志路径               | 排查 JVM crash、native crash 时有用 |
| `-XX:+ExitOnOutOfMemoryError`          | OOM 后直接退出进程              | 容器化部署常用，交给编排系统拉起              |
| `-XX:+CrashOnOutOfMemoryError`         | OOM 时让 JVM crash 并生成错误文件 | 更激进，通常只在需要 crash 现场时使用        |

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


# 8. 复习自测


## 8.1. 为什么 heap dump 看不到直接内存本体，却还能辅助定位直接内存泄露？

直接内存的数据在堆外，heap dump 看不到那块 native memory。但直接内存通常由 Java 对象持有，例如 `DirectByteBuffer` 或 Netty `ByteBuf`。heap dump 可以看这些对象的引用链，判断是谁让它们无法释放。

## 8.2. `StackOverflowError` 和 `unable to create new native thread` 有什么区别？

`StackOverflowError` 通常是单个线程调用栈太深，栈空间被打满。`unable to create new native thread` 是进程或系统无法再创建新线程，常见原因是线程数过多、每线程栈太大、系统限制或容器资源不足。

## 8.3. 元空间泄露的本质是什么？

元空间放类元数据。类卸载通常需要对应 ClassLoader 不再可达。如果旧 ClassLoader 被线程、静态变量、缓存或框架引用住，它加载过的类也无法卸载，元空间就可能持续上涨。

## 8.4. 老年代上涨一定是内存泄露吗？

不一定。也可能是业务流量增加、缓存预热、对象生命周期变长、大对象增多或 GC 参数导致晋升过快。是否泄露要看 GC 后是否回落、对象数量是否持续增长、引用链是否符合业务预期。
