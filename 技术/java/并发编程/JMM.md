---
doc_id: "64d398af72"
---

# 1. 为什么需要内存模型

假设没有内存模型，以下代码在多线程下可能出现什么问题？

```java
boolean initialized = false;
String config;         // 线程 A 初始化后，线程 B 读取使用

// 线程 A
config = loadConfig();
initialized = true;

// 线程 B
if (initialized) {
    use(config);      // 可能拿到 null！
}
```

直觉上，`initialized = true` 在 `config = loadConfig()` 之后，线程 B 看到 `initialized == true` 时 config 应该已经赋值了。但实际运行中，线程 B 可能**看到 initialized 为 true，但 config 仍为 null**。

这不是线程 B "读错了"，而是**两个线程看到的内存状态不一致**。这种不一致来源于硬件和编译器的两个优化：

## 1.1. 处理器缓存

现代 CPU 不直接读写主内存，而是通过多级缓存（L1/L2/L3）中转：

```
        CPU 核心 0          CPU 核心 1
        ┌─────────┐        ┌─────────┐
        │  L1 缓存 │        │  L1 缓存 │  ← 每个核心独享
        └────┬────┘        └────┬────┘
             │                  │
        ┌────┴────┐        ┌────┴────┐
        │  L2 缓存 │        │  L2 缓存 │  ← 每个核心独享
        └────┬────┘        └────┬────┘
             │                  │
        ┌────┴──────────────────┴────┐
        │         L3 缓存            │  ← 多核心共享
        └─────────────┬──────────────┘
                      │
                ┌─────┴─────┐
                │  主内存    │
                └───────────┘
```

问题：线程 A 写入 `initialized = true` 可能只写到 L1 缓存，尚未刷回主内存。线程 B 从自己的缓存读取，看到的是旧值。

## 1.2. 指令重排序

编译器和 CPU 为了提升性能，可能调整指令执行顺序：

```java
// 源码顺序
config = loadConfig();    // 语句 1
initialized = true;       // 语句 2

// 可能被重排为
initialized = true;       // 语句 2 先执行
config = loadConfig();    // 语句 1 后执行
```

单线程下重排序不影响正确性（as-if-serial 语义），但多线程下会打破预期。

## 1.3. Java 需要一套规范

Java 需要一套规范来约定：**在什么条件下，一个线程的写操作对另一个线程可见**。这就是 Java Memory Model（JMM）。

# 2. JMM 是什么

JMM 是 Java 语言规范（JLS §17）中定义的一组规则，它**不是**某种硬件实现，而是**一组对程序员的承诺**——告诉你在多线程环境下，什么行为是保证的，什么行为是未定义的。

JMM 的核心目标有两个：

- **保证可见性**：一个线程对共享变量的修改，在什么条件下对其他线程可见
- **保证有序性**：程序的实际执行顺序，在什么条件下可以与源码顺序不同

JMM 采用了 **happens-before** 模型。它不规定硬件如何实现，只规定程序层面的偏序关系：如果操作 A happens-before 操作 B，那么 A 的结果对 B 可见，且 A 的执行顺序在 B 之前（从 B 的观察者视角）。

# 3. 主内存与工作内存

JLS §17.1 使用"主内存"和"工作内存"的概念模型来描述 JMM：

```
┌─────────────────────────────────────────────┐
│                  主内存                       │
│   ┌─────┐  ┌─────┐  ┌─────┐                 │
│   │ var1│  │ var2│  │ var3│                 │
│   └──┬──┘  └──┬──┘  └──┬──┘                 │
└──────┼────────┼────────┼────────────────────┘
       │        │        │
       ▼        ▼        ▼
   ┌──────┐ ┌──────┐ ┌──────┐
   │工作  │ │工作  │ │工作  │
   │内存  │ │内存  │ │内存  │
   │(线程1)│ │(线程2)│ │(线程3)│
   └──────┘ └──────┘ └──────┘
```

- **主内存**：所有线程共享的内存区域，存储共享变量的"主副本"
- **工作内存**：每个线程私有的内存区域，存储变量的"工作副本"

**关键点**：这只是**概念模型**，帮助理解可见性问题。JVM 实现不需要真的有这两个区域。实际实现基于**内存屏障（Memory Barrier）**和**缓存一致性协议**。

## 3.1. 缓存一致性协议

多核 CPU 的每个核心都有自己的 L1/L2 缓存，同一份数据可能在多个缓存中都有副本。如何保证核心之间看到一致的数据？这依赖于**缓存一致性协议**，最常见的是 **MESI 协议**。

### 3.1.1. MESI 四种状态

MESI 协议为每个缓存行（cache line）维护一个状态标记：

| 状态 | 名称 | 含义 |
|------|------|------|
| **M** (Modified) | 已修改 | 该缓存行已被修改，且**仅存在于当前核心的缓存中**。当前核心负责写回主内存 |
| **E** (Exclusive) | 独占 | 该缓存行**仅存在于当前核心的缓存中**，且与主内存一致。其他核心没有副本 |
| **S** (Shared) | 共享 | 该缓存行可能存在于多个核心的缓存中，且与主内存一致 |
| **I** (Invalid) | 无效 | 该缓存行数据已失效，读取时需从其他缓存或主内存重新获取 |

### 3.1.2. 状态转换示例

假设有两个核心 Core 0 和 Core 1，共同访问变量 `x`：

```
初始状态：x 在主内存中，两个核心都没有缓存
```

**步骤 1：Core 0 读取 x**

```
Core 0 缓存: x = 0 (E)  ← 从主内存加载，独占状态
Core 1 缓存: 无
```

**步骤 2：Core 1 读取 x**

```
Core 0 缓存: x = 0 (S)  ← 收到共享通知，状态变为 Shared
Core 1 缓存: x = 0 (S)  ← 从 Core 0 或主内存加载
```

**步骤 3：Core 0 写入 x = 1**

```
Core 0 缓存: x = 1 (M)  ← 修改后变为 Modified
Core 1 缓存: x = 0 (I)  ← 收到失效通知，状态变为 Invalid
```

Core 0 写入时，会向总线发送 **Invalidate 消息**，通知其他核心将该缓存行置为 Invalid。Core 1 下次读取 x 时，发现状态是 Invalid，就会从 Core 0 的缓存或主内存重新获取最新值。

### 3.1.3. 关键机制：总线嗅探

每个核心都在"监听"总线上的消息：

- 读请求：如果某个核心的缓存有最新数据（M 状态），它会响应并提供数据
- 写请求：某个核心要写入时，先发送 Invalidate 消息，等待其他核心确认失效后才执行写操作

这就是**缓存一致性协议的核心**：通过总线消息协调各核心的缓存状态，保证核心之间看到一致的数据。

### 3.1.4. 为什么还需要 JMM？

既然缓存一致性协议已经保证了数据一致性，为什么 JMM 还要定义 happens-before？

**缓存一致性只保证"最终一致"，不保证"顺序一致"**。

问题在于 **Store Buffer（写缓冲）**：CPU 写入时，数据先进入 Store Buffer，稍后才真正写入缓存。在此期间：

```
Core 0 执行: a = 1; volatileFlag = true;
Core 1 执行: if (volatileFlag) { use(a); }

时间线：
T1: Core 0 将 a=1 写入 Store Buffer（尚未进入缓存）
T2: Core 0 将 volatileFlag=true 写入 Store Buffer
T3: Core 1 读取 volatileFlag（可能从 Core 0 的缓存读到 true，因为 volatileFlag 已刷出）
T4: Core 1 读取 a（此时 a=1 可能还在 Store Buffer 中，Core 1 读到 0）
```

缓存一致性协议只在数据**进入缓存后**才生效。Store Buffer 的存在使得写入顺序可能被打乱——这就是**重排序**的硬件来源。

**JMM + 内存屏障的作用**：

- **内存屏障**：强制清空 Store Buffer，确保屏障前的写操作已进入缓存
- **缓存一致性协议**：数据进入缓存后，保证核心之间看到一致的数据

两者分工：
- 缓存一致性协议：解决"数据同步"问题（最终能拿到最新值）
- 内存屏障：解决"顺序控制"问题（确保 A 在 B 之前完成）

## 3.2. 实际实现：内存屏障

JVM 通过在关键位置插入内存屏障来保证 JMM 语义。内存屏障是 CPU 指令，强制处理器遵守特定的内存访问顺序。

不同处理器的内存模型不同：

| 处理器架构 | 内存模型 | 特点 |
|-----------|---------|------|
| x86/x64 | TSO（Total Store Order）| 强内存模型，大部分屏障是 no-op |
| ARM | Weakly Ordered | 弱内存模型，需要插入全部屏障 |
| SPARC | TSO | 与 x86 类似 |

这意味着同一份 Java 代码，在不同硬件上编译后的机器码不同——JMM 屏蔽了这种差异。

# 4. happens-before 规则

happens-before 是 JMM 的核心概念。**如果操作 A happens-before 操作 B，则 A 的结果对 B 可见，且 A 的执行效果在 B 之前生效。**

**关键理解**：happens-before 是**偏序关系**（partial order），不是时间顺序。两个操作在时间上 A 先于 B 执行，不代表 A happens-before B。只有满足以下规则之一，才构成 happens-before 关系。

## 4.1. 八条规则

| # | 规则 | 含义 |
|---|------|------|
| 1 | **程序顺序规则** | 同一个线程中，按源码顺序前面的操作 happens-before 后面的操作 |
| 2 | **监视器锁规则** | 一个锁的 unlock 操作 happens-before 后续对同一个锁的 lock 操作 |
| 3 | **volatile 规则** | 对 volatile 变量的写 happens-before 后续对同一个变量的读 |
| 4 | **线程启动规则** | Thread.start() happens-before 该线程的任意操作 |
| 5 | **线程终止规则** | 线程的任意操作 happens-before 对该线程的 Thread.join() 返回 |
| 6 | **线程中断规则** | 对线程 interrupt() 的调用 happens-before 被中断线程检测到中断 |
| 7 | **对象终结规则** | 对象的构造方法执行结束 happens-before 它的 finalize() 方法 |
| 8 | **传递性** | 如果 A happens-before B，B happens-before C，则 A happens-before C |

## 4.2. 传递性的威力

传递性是最关键的规则——它使得 volatile 和锁能间接保证**非 volatile、非锁自身变量**的可见性。

示例：ReentrantLock 如何保证临界区内变量的可见性？

```
线程 A:  ① count = 1  →  ② unlock（volatile 写 state=0）
线程 B:  ③ lock（volatile 读 state）  →  ④ 读 count
```

推导链：

1. ① hb ②（程序顺序规则）
2. ② hb ③（volatile 规则：volatile 写 happens-before 后续 volatile 读）
3. ③ hb ④（程序顺序规则）
4. 由传递性：① hb ④

因此线程 B 在 ④ 读 count 时，一定能看到 ① 的赋值结果。

**这就是为什么锁能保证可见性**：不是锁本身有什么魔力，而是 volatile 规则 + 传递性推导的结果。

## 4.3. 用 happens-before 分析开篇问题

回到开头的例子，为什么线程 B 可能看到 `initialized == true` 但 `config == null`？

- 线程 A 内部：`config = loadConfig()` happens-before `initialized = true`（程序顺序规则）
- 但这只是**线程 A 内部**的保证。线程 B 读 initialized 和 config 时，没有任何 happens-before 关系把线程 A 的写"传递"过来

修复方案——将 `initialized` 声明为 `volatile`：

```java
volatile boolean initialized = false;
String config;

// 线程 A
config = loadConfig();     // ①
initialized = true;        // ② volatile 写

// 线程 B
if (initialized) {         // ③ volatile 读
    use(config);           // ④
}
```

推导链：

1. ① happens-before ②（程序顺序规则）
2. ② happens-before ③（volatile 规则）
3. ③ happens-before ④（程序顺序规则）
4. 由传递性：① happens-before ④

因此线程 B 在 ④ 读 config 时，一定能看到 ① 的赋值结果。

# 5. 内存屏障

JMM 规定四种内存屏障语义，JVM 实现时按需插入：

| 屏障类型 | 作用 |
|----------|------|
| LoadLoad | Load1 → 屏障 → Load2：Load1 必须在 Load2 之前完成 |
| StoreStore | Store1 → 屏障 → Store2：Store1 必须在 Store2 之前刷回内存 |
| LoadStore | Load → 屏障 → Store：Load 必须在 Store 之前完成 |
| StoreLoad | Store → 屏障 → Load：Store 必须刷回内存后才能执行 Load |

其中 **StoreLoad 是最昂贵的屏障**，因为它需要等待所有写操作完成。

## 5.1. volatile 的屏障插入

### 5.1.1. volatile 写

| 位置 | 屏障 | 防止的重排 |
|------|------|-----------|
| volatile 写**前** | StoreStore | 前面的普通写 → volatile 写 |
| volatile 写**后** | StoreLoad | volatile 写 → 后面的普通读 |

```java
a = 1;                         // 普通写
// StoreStore 屏障 ← 保证 a=1 刷回内存后，才写 volatile 变量
volatileFlag = true;           // volatile 写
// StoreLoad 屏障 ← 保证 volatile 写对后续所有读可见
```

**为什么 volatile 写后是 StoreLoad 而不是 StoreStore？**

StoreStore 只保证"写 → 写"不重排，但 volatile 写后最需要防止的是"写 → 读"重排——处理器可能把 volatile 写延后，先执行后面的普通读，打破可见性保证。只有 StoreLoad 能阻止这种重排。

### 5.1.2. volatile 读

| 位置 | 屏障 | 防止的重排 |
|------|------|-----------|
| volatile 读**前** | LoadLoad | 前面的读 → volatile 读 |
| volatile 读**后** | LoadStore | volatile 读 → 后面的写 |

```java
// LoadLoad 屏障 ← 保证 volatile 读之前的读不会重排到之后
if (volatileFlag) {            // volatile 读
    // LoadStore 屏障 ← 保证 volatile 读之后的写不会重排到之前
    use(a);                    // 一定能看到 a=1
}
```

## 5.2. synchronized 的屏障语义

synchronized 不显式插入屏障，但通过**监视器锁规则**隐式保证：

- **进入 synchronized 块**：相当于 LoadLoad + LoadStore（读取最新值）
- **退出 synchronized 块**：相当于 StoreStore + StoreLoad（刷回修改）

这些屏障由 JVM 在锁获取/释放时自动插入。

## 5.3. 处理器差异

不同处理器架构下，JVM 需要插入的屏障数量不同：

| 处理器 | volatile 写前 | volatile 写后 | volatile 读前 | volatile 读后 |
|--------|--------------|--------------|--------------|--------------|
| x86 | no-op | **StoreLoad** | no-op | no-op |
| ARM | StoreStore | StoreLoad | LoadLoad | LoadStore |

x86 是强内存模型（TSO），天然保证 LoadLoad、LoadStore、StoreStore，只需在 volatile 写后插入 StoreLoad。ARM 是弱内存模型，需要插入全部屏障。

这就是 JMM 的价值：**程序员只需理解 Java 层面的语义，JVM 负责在不同硬件上插入正确的屏障**。

# 6. JSR-133：JMM 的重生

## 6.1. JDK 1.5 之前的问题

JDK 1.5 之前的 JMM 存在严重缺陷：

1. **final 语义不完善**：final 字段的初始化可能与构造方法逸出重排，导致其他线程看到默认值
2. **volatile 与锁不等价**：volatile 写与后续的锁获取没有 happens-before 关系
3. **DCL（双重检查锁）在所有 JVM 上都是错的**：即使加 volatile 也可能有问题

## 6.2. JSR-133 修复了什么

2004 年发布的 JSR-133 彻底重写了 JMM：

1. **强化 final 语义**：构造方法正常完成后，final 字段对所有线程可见，即使对象引用通过非 volatile 字段发布
2. **统一 volatile 和锁的语义**：volatile 写读与锁释放获取建立相同的 happens-before 关系
3. **修复 DCL**：volatile + DCL 在 JDK 1.5+ 上是正确的

## 6.3. 为什么 DCL 在 1.5 之前是错的

```java
public class Singleton {
    private static volatile Singleton instance;  // 即使有 volatile

    public static Singleton getInstance() {
        if (instance == null) {
            synchronized (Singleton.class) {
                if (instance == null) {
                    instance = new Singleton();
                }
            }
        }
        return instance;
    }
}
```

JDK 1.5 之前，volatile 只保证可见性，不保证有序性（不禁止重排）。`instance = new Singleton()` 分三步：

1. 分配内存
2. 调用构造方法初始化
3. 将引用赋给 instance

步骤 2 和 3 可能重排，导致其他线程拿到未初始化的对象。JSR-133 修复了这个问题，volatile 现在禁止这种重排。

# 7. 安全发布与对象逸出

## 7.1. 不安全发布的危险

```java
// 不安全发布！
public class Publisher {
    private int value;

    public Publisher(int v) {
        this.value = v;
    }
}

// 线程 A
publisher = new Publisher(42);    // 构造 + 赋值引用

// 线程 B（可能看到 value == 0！）
int v = publisher.value;
```

问题在于：构造方法中的 `this.value = v` 和将引用赋给 `publisher` 之间没有 happens-before 关系。线程 B 可能看到引用不为 null，但 value 还是默认值 0（重排序或缓存导致）。

## 7.2. 安全发布的方式

要让其他线程正确看到对象的初始状态，需要通过以下任一方式建立 happens-before：

| 方式 | 原理 |
|------|------|
| volatile 修饰引用变量 | volatile 写 happens-before volatile 读 |
| final 修饰不可变字段 | final 语义保证（见第 6 节） |
| synchronized 保护读写 | 监视器锁规则 |
| 并发容器（ConcurrentHashMap 等） | 内部使用 volatile/synchronized |
| 静态初始化（类加载时创建） | 类初始化由 JVM 内部加锁保护 |

# 8. 总结

| 需求 | 方案 | 底层机制 | 保证范围 |
|------|------|----------|----------|
| 多线程可见性（状态标志） | volatile | 内存屏障 | 可见性 + 有序性 |
| 原子递增/复合操作 | AtomicXxx / synchronized | CAS / 监视器锁 | 原子性 + 可见性 + 有序性 |
| 互斥访问临界区 | synchronized / Lock | 监视器锁 | 原子性 + 可见性 + 有序性 |
| 安全发布不可变对象 | final + 安全发布方式 | final 语义 | 初始化可见性 |
| 安全发布可变对象 | volatile 引用 / synchronized | volatile / 监视器锁 | 完整可见性 |

> 具体同步机制的使用场景和易错点，见 [[线程安全]]（96ee26c01f）。
