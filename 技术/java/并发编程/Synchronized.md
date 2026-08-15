---
doc_id: "8b15dd981b"
---

# 1. 概述：synchronized 是什么

## 1.1. 作用：互斥同步

`synchronized` 是 Java 内置的互斥锁机制，用于保证多线程环境下代码块的**原子性**、**可见性**和**有序性**：

- **原子性**：同一时刻只有一个线程能进入临界区，避免竞态条件
- **可见性**：解锁前对变量的修改，加锁后对其他线程可见（happens-before 保证）
- **有序性**：通过 happens-before 规则，保证临界区内的操作结果对后续获取同一锁的线程有序可见（临界区内部仍可能重排序，但对外表现等价于按序执行）

## 1.2. 理解"锁"的概念

从逻辑层面理解：

- **锁是什么**：访问共享资源的凭证。持有锁的线程可以进入临界区，操作共享资源
- **锁等待本质**：竞争同一把锁的线程组成的等待队列。锁释放后，队列中的线程竞争获得锁
- **锁对象的作用**：作为队列的标识符。使用同一个锁对象的代码块共享同一个等待队列

从实现层面理解：

每个 Java 对象都可以作为锁，因为 JVM 在对象头中预留了锁状态信息，可关联一个 Monitor。

```java
Object lock = new Object();
synchronized (lock) {
    // 所有使用 lock 对象的 synchronized 代码块共享同一把锁
    // 即共享同一个等待队列
}
```

## 1.3. 与 volatile 的分工

| 特性 | synchronized | volatile |
|------|--------------|----------|
| 原子性 | ✓（互斥访问） | ✗（仅保证单次读写的原子性） |
| 可见性 | ✓（happens-before） | ✓（内存屏障） |
| 有序性 | ✓（临界区内串行） | ✓（禁止指令重排） |
| 适用场景 | 复合操作、临界区 | 单一变量的读写 |

---

# 2. 基本用法

## 2.1. 同步实例方法（锁 this）

```java
public synchronized void method() {
    // 临界区
}
```

等价于：

```java
public void method() {
    synchronized (this) {
        // 临界区
    }
}
```

**特点**：
- 锁的是当前实例对象（`this`）
- 不同实例的 synchronized 方法互不影响
- 同一实例内，一个线程获取锁后，其他线程无法进入该实例的任何 synchronized 实例方法

## 2.2. 同步静态方法（锁 Class 对象）

```java
public static synchronized void staticMethod() {
    // 临界区
}
```

等价于：

```java
public static void staticMethod() {
    synchronized (ClassName.class) {
        // 临界区
    }
}
```

**特点**：
- 锁的是 Class 对象（`ClassName.class`），而非实例
- 所有实例共享同一把锁
- 静态同步方法与实例同步方法使用不同的锁，互不影响

## 2.3. 同步代码块（锁指定对象）

```java
public void method() {
    synchronized (lockObject) {
        // 临界区
    }
}
```

**特点**：
- 锁的是括号内指定的对象
- 锁对象可以是 `this`、Class 对象、或其他任意 Object
- 比同步方法更灵活，可以精确控制锁的粒度

## 2.4. 三种方式的等价转换

| 方式 | 锁对象 | 适用场景 |
|------|--------|----------|
| 同步实例方法 | `this` | 保护实例变量 |
| 同步静态方法 | `Class` 对象 | 保护静态变量 |
| 同步代码块 | 指定对象 | 精细控制锁粒度 |

---

# 3. 核心特性

## 3.1. 可重入性

同一个线程可以多次获取同一把锁，不会死锁：

```java
public synchronized void methodA() {
    methodB();  // 已持有 this 锁，可重入
}

public synchronized void methodB() {
    // 正常执行
}
```

**实现原理**：Monitor 内部维护计数器 `_count`，重入时 +1，退出时 -1，归零才释放锁。

## 3.2. 可见性保证

**happens-before 规则**：对同一个 Monitor，unlock 操作 happens-before 后续的 lock 操作。

```java
// 线程 A
synchronized (lock) {
    x = 1;  // (1)
}  // unlock

// 线程 B
synchronized (lock) {  // lock
    // 能看到 x = 1
    int y = x;  // (2)
}
```

## 3.3. 不可中断

线程阻塞等待锁时，无法响应中断：

```java
Thread t = new Thread(() -> {
    synchronized (lock) {
        // 阻塞中...
    }
});
t.interrupt();  // 无法中断等待，线程继续阻塞
```

如需可中断的锁，使用 `ReentrantLock.lockInterruptibly()`。

---

# 4. 底层原理概览

## 4.1. 字节码层面

**同步代码块**使用 `monitorenter` 和 `monitorexit` 指令：

```java
public void method() {
    synchronized (this) {
        // 临界区（假设为空）
    }
}
```

编译后的字节码（javap -c 输出，简化）：

```text
 0: aload_0           // 加载 this 到操作数栈顶
 1: dup               // 复制栈顶 this
 2: astore_1          // 将复制的 this 存入局部变量表 slot 1
 3: monitorenter      // 弹出栈顶 this，获取其 Monitor
 4: aload_1           // 加载 slot 1 的 this
 5: monitorexit       // 释放 Monitor（正常退出路径）
 6: goto 14           // 跳过异常处理代码
 7: astore_2          // 异常发生：将异常对象存入 slot 2
 8: aload_1           // 加载 this
 9: monitorexit       // 释放 Monitor（异常退出路径）
10: aload_2           // 加载异常对象
11: athrow            // 重新抛出异常
...
Exception table:
   from   to  target  type
     4     6       7  any
```

**关键点**：
- `monitorenter` 弹出操作数栈顶的对象引用，尝试获取其 Monitor
- 编译器生成两个 `monitorexit`：正常路径和异常路径，确保锁一定释放
- Exception table 定义了异常处理范围，任何异常都会触发异常路径

**同步方法**使用 `ACC_SYNCHRONIZED` 标志：

```
public synchronized void method();
  descriptor: ()V
  flags: ACC_PUBLIC, ACC_SYNCHRONIZED
```

JVM 检测到该标志后，在方法入口隐式执行 monitorenter，出口隐式执行 monitorexit。

## 4.2. Monitor 机制
### 4.2.1. ObjectMonitor

每个对象可关联一个 ObjectMonitor：

```cpp
class ObjectMonitor {
    void* volatile _owner;        // 持有锁的线程
    volatile intx _recursions;    // 重入计数
    ObjectWaiter* volatile _cxq;  // 竞争入队栈（新到达的竞争线程）
    ObjectWaiter* volatile _EntryList;  // 锁等待队列（从 _cxq 迁移来的线程）
    ObjectWaiter* volatile _WaitSet;    // wait 等待集合（调用 wait() 的线程）
};
```

### 4.2.2. wait/notify 与 Monitor 队列

`synchronized` 不仅提供互斥，还通过 `wait()/notify()` 提供线程协作。三个队列的协作关系：

1. **竞争入队**：线程尝试获取锁失败 → 进入 `_cxq`（栈结构，后进先出）
2. **迁移等待**：`_cxq` 中的线程在适当时机被迁移到 `_EntryList`（队列结构）等待调度
3. **条件等待**：持有锁的线程调用 `wait()` → 释放锁，进入 `_WaitSet`
4. **唤醒重竞争**：其他线程调用 `notify()` → 从 `_WaitSet` 中取出一个线程，放入 `_EntryList` 或 `_cxq` 重新竞争锁

```
              竞争失败         迁移
  线程 ──────────→ _cxq ──────────→ _EntryList ──→ 获取锁
                                        ↑
                    notify()            │
  _WaitSet ─────────────────────────────┘
      ↑
      │ wait()（释放锁）
  持有锁的线程
```

**注意**：`notify()` 只是将线程从 `_WaitSet` 移到竞争队列，**不会立即释放锁**。被唤醒的线程必须等当前线程退出 synchronized 块后才能获取锁。

### 4.2.3. Mutex

ObjectMonitor 底层依赖操作系统的 **Mutex** `（/ˈmjuːtɛks/，mutual exclusion 的缩写）`实现线程互斥。

**Mutex 的作用**：操作系统级别的互斥原语，保证同一时刻只有一个线程进入临界区。当线程竞争 ObjectMonitor 失败时，JVM 调用 `pthread_mutex_lock` 让线程阻塞等待。

**存在的问题**：涉及**用户态 ↔ 内核态切换**：

1. 线程调用 Mutex 锁 → 从用户态陷入内核态，执行系统调用
2. 内核将线程加入等待队列，线程被挂起、让出 CPU
3. 锁释放时 → 内核唤醒线程，从内核态切回用户态继续执行

每次切换需要保存/恢复寄存器、切换地址空间，开销约**微秒级**。

> 这正是后文锁升级要解决的问题：低竞争场景下避免使用 Mutex，用更轻量的方案替代。

---

# 5. 锁升级机制（JDK 6+）

## 5.1. 为什么需要锁升级

直接使用重量级锁（ObjectMonitor）需要操作系统 Mutex，涉及用户态/内核态切换，开销大。

锁升级的核心思想：**根据竞争程度动态调整锁的实现**，无竞争时使用轻量方案。

## 5.2. 四种锁状态

### 5.2.1. 升级过程

```
无锁 → 偏向锁 → 轻量级锁 → 重量级锁
（竞争加剧方向，通常不可逆）
```

| 状态 | 场景 | 开销 |
|------|------|------|
| 无锁 | 无并发访问 | 无 |
| 偏向锁 | 单线程反复获取 | 几乎无（无 CAS） |
| 轻量级锁 | 短时间轻度竞争 | 自旋 CAS |
| 重量级锁 | 长时间激烈竞争 | 阻塞挂起 |

每次升级都是对前一种状态"应付不了当前竞争"的妥协。

### 5.2.2. Mark Word 布局

锁升级的载体是对象头的 Mark Word。不同锁状态下，Mark Word 的布局不同。

**64 位 JVM 下的 Mark Word（64 bit）**：

<table>
  <tr>
    <th>锁状态</th>
    <th>25 bit</th>
    <th>31 bit</th>
    <th>1 bit</th>
    <th>4 bit</th>
    <th>1 bit（偏向锁标志）</th>
    <th>2 bit（锁标志位）</th>
  </tr>
  <tr>
    <td>无锁</td>
    <td>unused</td>
    <td>HashCode（31 bit）</td>
    <td>unused</td>
    <td>Age</td>
    <td>0</td>
    <td>01</td>
  </tr>
  <tr>
    <td>偏向锁</td>
    <td colspan="2">线程 ID（54 bit）</td>
    <td>epoch（2 bit）</td>
    <td>Age</td>
    <td>1</td>
    <td>01</td>
  </tr>
  <tr>
    <td>轻量级锁</td>
    <td colspan="5">指向 Lock Record 的指针（62 bit）</td>
    <td>00</td>
  </tr>
  <tr>
    <td>重量级锁</td>
    <td colspan="5">指向 ObjectMonitor 的指针（62 bit）</td>
    <td>10</td>
  </tr>
</table>

> 注：上表为 64 位 JVM（当前主流）的布局。32 位 JVM 下 Mark Word 为 32 bit，线程 ID 为 23 bit，指针为 30 bit，HashCode 为 25 bit。

**关键观察**：
- 偏向锁和轻量级锁的锁标志位不同（01 vs 00），通过偏向锁标志位区分无锁和偏向锁
- 偏向锁状态多了一个 **epoch** 字段（2 bit），记录该对象被偏向时的"世代号"，用于批量重偏向机制（详见第 6 章）
- 升级过程本质是 Mark Word 内容的替换：HashCode → 线程 ID + epoch → Lock Record 指针 → ObjectMonitor 指针
- 每次升级，Mark Word 中存储的信息都在"变重"：从标识身份的 HashCode，到标识线程的 ID，再到指向栈帧的指针，最后到指向操作系统 Mutex 的指针

除了对象 Mark Word 中的 epoch，**类的元数据（InstanceKlass）** 中也维护了两个与偏向锁相关的字段：

| 字段 | 位置 | 含义 |
|------|------|------|
| epoch | 类的元数据 | 该类当前的世代号 |
| 撤销计数器 | 类的元数据 | 该类偏向锁的累计撤销次数 |

对象的 epoch 记录的是"被偏向时的版本"，类的 epoch 是"当前版本"。两者一致则偏向有效，不一致则说明偏向已过期（详见 6.2 批量重偏向）。

## 5.3. 偏向锁

**场景**：一个线程反复获取同一把锁。

**原理**：Mark Word 直接存储线程 ID，后续加锁只需检查线程 ID，无需 CAS。

**偏向锁获取**：
1. 检查 Mark Word 是否为偏向锁状态（偏向锁标志=1，锁标志=01）
2. 检查线程 ID 是否为当前线程
3. 是则直接进入（无需 CAS）
4. 若线程 ID 为 0（匿名偏向，对象刚创建还没被任何线程锁过）→ CAS 尝试写入当前线程 ID
5. 若线程 ID 非 0 且不是当前线程（已偏向其他线程）→ CAS 必然失败，触发偏向锁撤销流程（见 6.1）

**偏向锁撤销**（有其他线程竞争时）：
1. 等待 safepoint
2. 暂停拥有偏向锁的线程
3. 检查锁对象是否被锁定
4. 若未锁定，恢复为无锁状态；若已锁定，升级为轻量级锁

## 5.4. 轻量级锁

**场景**：多个线程交替执行同步块，竞争不激烈。

**加锁过程**：
1. 在栈帧中创建 Lock Record
2. CAS 尝试将 Mark Word 的 62 bit 更新为指向 Lock Record 的指针
3. 成功则获得锁
4. 失败则自旋重试（自适应自旋）

**解锁过程**：
1. CAS 将 Mark Word 的 62 bit 恢复
2. 失败则说明有竞争，升级为重量级锁

## 5.5. 重量级锁

**场景**：竞争激烈，自旋无法获取锁。

**加锁过程**：
1. 创建 ObjectMonitor（如果不存在）
2. Mark Word 指向 ObjectMonitor
3. 竞争失败的线程进入等待队列，被 park 阻塞

**解锁过程**：
1. 释放 ObjectMonitor
2. 唤醒等待队列中的线程

## 5.6. 锁升级不可逆

锁升级是**单向的**：无锁 → 偏向锁 → 轻量级锁 → 重量级锁，不存在运行时从重量级锁降回轻量级锁的机制。

HotSpot 中有一个 `deflate_idle_monitors` 机制：在 safepoint 时，如果 ObjectMonitor 已经空闲（无线程持有、无线程等待），JVM 会将其从对象上摘除，Mark Word 重置为无锁状态，ObjectMonitor 被回收。但这本质是**空闲资源回收**，不是锁降级——它直接跳回无锁，而非从重量级锁→轻量级锁逐级降回。

---

# 6. 偏向锁深入

## 6.1. 撤销

**撤销**是针对单个对象的操作：将该对象的偏向锁状态清除，Mark Word 中的线程 ID 移除。撤销后对象可能恢复为无锁，也可能升级为轻量级锁，取决于持锁线程是否还在临界区内。

**撤销流程**：

1. 等待 safepoint
2. 暂停拥有偏向锁的线程（STW）
3. 遍历该线程的栈，查找 Lock Record，判断线程是否还在临界区内（线程进入 synchronized 代码块时无论什么锁状态都会在栈帧中分配 Lock Record，偏向锁下的 Lock Record 只记录了 obj 指向锁对象，未存储 Displaced Mark Word；找到指向该锁对象的 Lock Record 就说明线程还在临界区内）
4. 若已退出 → 恢复为无锁；若仍在 → 升级为轻量级锁
5. 类的撤销计数器 +1

**为什么必须 STW**：JVM 需要确认持有偏向锁的线程**是否还在临界区内**，而线程的栈帧是动态变化的——不做 STW，遍历栈的过程中线程可能正在退出同步块，导致判断结果不可靠。STW 保证了遍历栈时线程状态是静止的，判断结果才是确定的。

**撤销开销**：每次撤销都需要 safepoint + STW + 遍历栈，单次开销不大，但频繁撤销时累计开销很高。因此引入批量重偏向和批量撤销机制。

## 6.2. 批量重偏向（Bulk Rebias）

**场景**：同一个类的**大量不同对象**，各自被不同线程访问。每个对象单独发生一次偏向撤销，单次开销不大，但累计撤销次数很高。

**注意**：这不是"同一个锁被多线程交替获取"——那种情况该锁早就升级为轻量级锁了。批量重偏向解决的是**大量对象各自撤销一次、总量很大**的问题。

**触发条件**：某个类的撤销计数器累计达到阈值（默认 20）。

**触发时 JVM 做两件事**：

1. **类的 epoch + 1**（如 0 → 1）
2. **遍历所有线程栈**，找到当前仍在使用的偏向锁，将它们的 epoch 也更新为新值

这一步结束后，类的 epoch 和对象的 epoch 之间就产生了分野：

- **仍在线程栈中使用的对象**：epoch 已被手动更新，与类的 epoch 一致 → 偏向有效
- **已退出临界区的对象**：epoch 仍是旧值，与类的 epoch 不一致 → 偏向过期

**后续访问时的处理**：

当线程访问某个偏向锁对象时，先比对对象的 epoch 和类的 epoch：

| 情况 | 含义 | 处理方式 |
|------|------|----------|
| epoch 匹配 | 偏向有效，可能正在使用 | 走完整撤销流程（safepoint + STW + 遍历栈） |
| epoch 不匹配 | 偏向过期，确认无人在用 | 一次 CAS 替换线程 ID + 更新 epoch，无需 STW |

**为什么 epoch 不匹配就能省掉 STW**：因为批量重偏向时，JVM 已经遍历了所有线程栈，把仍在使用的偏向锁的 epoch 都更新了。剩下的 epoch 不匹配的对象，**必然是当时没有被任何线程持有的**，之后也没人用过。所以 JVM 不需要再暂停线程、遍历栈去确认"是否有人在用"——epoch 不匹配本身就是"无人使用"的证明。

**JVM 参数**：`-XX:BiasedLockingBulkRebiasThreshold=20`

## 6.3. 批量撤销（Bulk Revoke）

**触发条件**：批量重偏向后，撤销计数器继续增加达到阈值（默认 40）。

**为什么叫"批量撤销"**：批量重偏向只是换人偏向，偏向锁机制本身还在用。但撤销次数继续增长，说明这个类的对象**频繁被不同线程访问**，偏向锁反复撤销带来的开销已经超过收益。此时 JVM 选择**彻底放弃该类的偏向锁**——相当于对该类所有对象做了一次统一的撤销，因此叫"批量撤销"。

**效果**：该类禁用偏向锁，新实例直接使用轻量级锁。

**JVM 参数**：`-XX:BiasedLockingBulkRevokeThreshold=40`

## 6.4. JDK 15 默认禁用偏向锁

**原因**：
- 偏向锁在竞争场景下撤销开销大
- 实际应用中，偏向锁收益有限（现代应用多为高并发）
- 简化 JVM 实现和维护

**JDK 15+ 启用偏向锁**：`-XX:+UseBiasedLocking`

**JDK 18 彻底移除**：JEP 374 在 JDK 18 中移除了偏向锁相关代码，`-XX:+UseBiasedLocking` 参数在 JDK 18+ 中无效。

---

# 7. 轻量级锁与自旋优化

## 7.1. 自旋等待 vs 阻塞挂起

| 方式 | 开销 | 适用场景 |
|------|------|----------|
| 自旋 | CPU 空转，无线程切换 | 锁持有时间短 |
| 阻塞 | 线程切换开销 | 锁持有时间长 |

**核心问题**：自旋多少次合适？

## 7.2. 自适应自旋（JDK 6+）

JDK 6 之前，自旋次数是固定的（默认 10 次，`-XX:PreBlockSpin` 控制）。JDK 6 引入自适应自旋，JVM 根据**同一把锁上次自旋的结果**动态调整：

- **上次自旋成功获取锁** → JVM 认为这次自旋也可能成功，增加自旋次数（甚至允许更长时间的自旋）
- **上次自旋失败（最终阻塞）** → JVM 认为自旋收益低，减少自旋次数甚至直接跳过自旋
- **从未自旋成功过** → JVM 可能直接省略自旋，避免浪费 CPU

自适应的本质是让 JVM 根据运行时反馈做出更合理的"自旋 vs 阻塞"决策，而非依赖固定参数。

## 7.3. 自旋退化为重量级锁

自旋达到上限仍未获取锁时，线程放弃自旋，锁升级为重量级锁：

1. 当前对象的 Mark Word 被替换为指向 ObjectMonitor 的指针
2. 竞争失败的线程调用 `park()` 阻塞挂起
3. 后续所有线程直接走重量级锁路径，不再自旋

---

# 8. JIT 优化

## 8.1. 锁粗化（Lock Coarsening）

多次相邻的 synchronized 操作合并为一次，减少反复加锁解锁的开销：

```java
// 优化前：连续三次加锁解锁
synchronized (lock) { list.add(a); }
synchronized (lock) { list.add(b); }
synchronized (lock) { list.add(c); }

// 优化后（JIT 粗化为一次加锁）
synchronized (lock) {
    list.add(a);
    list.add(b);
    list.add(c);
}
```

**注意**：锁粗化主要针对**连续相邻的同步块**。对于循环内的 synchronized，JIT 是否粗化为循环外取决于具体实现和循环次数，不保证一定发生。

## 8.2. 锁消除（Lock Elision）

逃逸分析证明对象不逃逸，则消除无意义的锁：

```java
public String concat(String a, String b) {
    StringBuffer sb = new StringBuffer();  // sb 不逃逸
    sb.append(a);
    sb.append(b);
    return sb.toString();
}

// StringBuffer.append 是同步方法，但 sb 不逃逸，锁可消除
```

## 8.3. 相关 JVM 参数

```bash
# 禁用锁消除
-XX:-EliminateLocks

# 禁用逃逸分析（锁消除依赖逃逸分析）
-XX:-DoEscapeAnalysis
```

---

# 9. synchronized vs ReentrantLock

## 9.1. 功能对比

| 特性    | synchronized      | ReentrantLock        |
| ----- | ----------------- | -------------------- |
| 锁获取方式 | 隐式（JVM 管理）        | 显式（lock/unlock）      |
| 可中断   | ✗                 | ✓（lockInterruptibly） |
| 公平性   | 非公平               | 可选公平/非公平             |
| 条件变量  | 单条件（wait/notify）    | 多条件（多个 Condition）   |
| 超时获取  | ✗                 | ✓（tryLock）           |
| 释放方式  | 自动（代码块结束）         | 手动（finally 中 unlock） |

## 9.2. 性能对比

JDK 6 之后，synchronized 经过优化，性能与 ReentrantLock 差距不大。

**选型建议**：
- 优先使用 synchronized，简单且不易出错
- 需要高级特性（可中断、公平锁、多条件）时使用 ReentrantLock

---

# 10. 常见问题与陷阱

## 10.1. 锁 null 对象

```java
Object lock = null;
synchronized (lock) {  // NullPointerException
}
```

## 10.2. 常量池对象做锁的风险

```java
String lock1 = "A";
String lock2 = "A";
// lock1 和 lock2 指向同一个常量池对象
// 不同代码块会互相阻塞

Integer lock3 = 127;   // -128 ~ 127 缓存（上界可通过 -XX:AutoBoxCacheMax 调整）
Integer lock4 = 127;
// 同上问题
```

**建议**：使用 `new Object()` 作为专用锁对象。

## 10.3. 死锁排查

```java
// 线程 1：先锁 A 再锁 B
new Thread(() -> {
    synchronized (lockA) {
        synchronized (lockB) { /* ... */ }
    }
}).start();

// 线程 2：先锁 B 再锁 A → 与线程 1 形成循环等待
new Thread(() -> {
    synchronized (lockB) {
        synchronized (lockA) { /* ... */ }
    }
}).start();
```

**排查命令**：

```bash
jstack <pid>          # 查看线程栈，会提示死锁
jconsole              # 图形化工具检测死锁
```

## 10.4. 同步方法与非同步方法并发执行

```java
class Example {
    public synchronized void syncMethod() { }
    public void normalMethod() { }
}
```

- 一个线程执行 `syncMethod`（持有锁）
- 另一个线程可同时执行 `normalMethod`（无需锁）

**结论**：synchronized 方法只保护同步方法间的互斥，非同步方法不受限制。
