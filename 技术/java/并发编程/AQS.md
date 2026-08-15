---
doc_id: "e392ac257f"
---

# 1. AQS 解决什么问题

假设你要实现一个互斥锁，最朴素的做法：

```java
while (!tryGetLock()) {
    // 自旋等待
}
```

这有两个严重问题：

- **CPU 浪费**：自旋期间线程一直占用 CPU，什么都做不了
- **没有队列**：锁释放后谁来获取？无法保证公平性，也无法实现 Condition 等待

你需要的是一个**框架**：帮你管理"谁在等"、"等的时候挂起"、"锁来了唤醒谁"这些脏活累活，你只需要告诉它"什么算获取成功、什么算释放成功"。

这就是 AQS（AbstractQueuedSynchronizer）。Doug Lea 用大约 2300 行代码，实现了一个通用的同步器骨架——你只需定义获取和释放的语义，排队、阻塞、唤醒全部由 AQS 承担。

# 2. 核心设计：state + CLH 队列

AQS 的全部机制建立在两个数据结构上：

## 2.1. 同步状态 state

```java
private volatile int state;
```

一个 `volatile int`，代表同步器的状态。不同的同步器赋予 state 不同的含义：

| 同步器 | state 的含义 |
|--------|-------------|
| ReentrantLock | 0 = 未锁定，>0 = 锁定（值 = 重入次数） |
| Semaphore | 剩余许可数 |
| CountDownLatch | 剩余计数 |
| ReentrantReadWriteLock | 高 16 位 = 读锁持有数，低 16 位 = 写锁重入数 |

AQS 提供三个方法操作 state：

```java
protected final int getState();                           // 读
protected final void setState(int newState);              // 写
protected final boolean compareAndSetState(int expect, int update);  // CAS 写
```

`compareAndSetState` 底层使用 `Unsafe.compareAndSwapInt`，保证原子性。**AQS 的核心思路就是：用 CAS 去抢 state，抢到了就获取同步器，抢不到就进队列等待。**

## 2.2. CLH 队列

AQS 使用变体 CLH（Craig, Landin, Hagersten）队列管理等待线程。队列是一个双向链表：

```
      +------+  prev  +-----+  prev  +-----+
head |      | <----  |     | <----  |     |  tail
      +------+        +-----+        +-----+
```

核心数据结构——`Node`（源码 `AbstractQueuedSynchronizer.java:380`）：

```java
static final class Node {
    static final Node SHARED = new Node();       // 共享模式标记
    static final Node EXCLUSIVE = null;           // 独占模式标记

    static final int CANCELLED  =  1;             // 线程已取消
    static final int SIGNAL     = -1;             // 后继线程需要被唤醒
    static final int CONDITION  = -2;             // 在 Condition 等待队列中
    static final int PROPAGATE  = -3;             // 共享模式传播

    volatile int waitStatus;                      // 节点状态
    volatile Node prev;                           // 前驱
    volatile Node next;                           // 后继
    volatile Thread thread;                       // 等待的线程
    Node nextWaiter;                              // Condition 队列的下一个节点 / 模式标记
}
```

关于 waitStatus 的值，有一个简洁的规则：**负值表示节点处于有效等待状态，正值（CANCELLED）表示节点已取消。** 大部分代码只需判断 `waitStatus > 0` 还是 `<= 0`。

## 2.3. 两种模式

AQS 支持两种获取模式：

- **独占模式（Exclusive）**：同一时刻只有一个线程能获取成功（如 ReentrantLock）
- **共享模式（Shared）**：多个线程可以同时获取成功（如 Semaphore、CountDownLatch）

两种模式共用同一个 CLH 队列，通过 `nextWaiter` 字段区分模式。

# 3. 独占模式：获取与释放

## 3.1. acquire — 获取的核心流程

```java
// 源码 1197 行
public final void acquire(int arg) {
    if (!tryAcquire(arg) &&
        acquireQueued(addWaiter(Node.EXCLUSIVE), arg))
        selfInterrupt();
}
```

这段代码的执行逻辑：

```
tryAcquire(arg)
  ├─ 成功 → 直接返回，获取同步器
  └─ 失败 → addWaiter(Node.EXCLUSIVE)  // 将当前线程包装为独占节点入队
              → acquireQueued(node, arg) // 在队列中自旋/阻塞等待
                  → 如果被中断过 → selfInterrupt()  // 补上中断标志
```

三个关键步骤拆解：

### 3.1.1. tryAcquire — 子类定义获取语义

```java
protected boolean tryAcquire(int arg) {
    throw new UnsupportedOperationException();  // 默认抛异常，子类必须重写
}
```

AQS 的模板方法模式：**你告诉我"什么算获取成功"，我帮你处理"获取失败后怎么办"。**

### 3.1.2. addWaiter — 入队

```java
// 源码 605 行
private Node addWaiter(Node mode) {
    Node node = new Node(Thread.currentThread(), mode);
    // 快速尝试：如果尾节点存在，直接 CAS 接到尾部
    Node pred = tail;
    if (pred != null) {
        node.prev = pred;
        if (compareAndSetTail(pred, node)) {
            pred.next = node;
            return node;
        }
    }
    enq(node);  // 快速尝试失败，走完整入队逻辑（含队列初始化）
    return node;
}
```

入队使用 CAS 保证线程安全。注意 `enq` 方法中的队列初始化——**AQS 采用懒初始化，只有第一次竞争时才创建头节点（空节点）**：

```java
// 源码 583 行
private Node enq(final Node node) {
    for (;;) {
        Node t = tail;
        if (t == null) {                    // 队列未初始化
            if (compareAndSetHead(new Node()))  // 创建空的头节点
                tail = head;
        } else {
            node.prev = t;
            if (compareAndSetTail(t, node)) {
                t.next = node;
                return t;
            }
        }
    }
}
```

头节点是一个"哨兵节点"，不关联线程。它的作用是：让第一个真正的等待节点的 prev 始终非 null，从而简化 `shouldParkAfterFailedAcquire` 的逻辑。

### 3.1.3. acquireQueued — 自旋 + 阻塞

```java
// 源码 857 行
final boolean acquireQueued(final Node node, int arg) {
    boolean failed = true;
    try {
        boolean interrupted = false;
        for (;;) {
            final Node p = node.predecessor();     // 获取前驱
            if (p == head && tryAcquire(arg)) {    // 前驱是头节点 && 获取成功
                setHead(node);                     // 自己变成头节点
                p.next = null;                     // help GC
                failed = false;
                return interrupted;
            }
            if (shouldParkAfterFailedAcquire(p, node) &&   // 是否应该阻塞
                parkAndCheckInterrupt())                     // 阻塞并检查中断
                interrupted = true;
        }
    } finally {
        if (failed)
            cancelAcquire(node);
    }
}
```

核心逻辑是一个**自旋**：

1. 如果前驱是头节点，再试一次 `tryAcquire`（这叫"腰斩"机会，新入队的线程可能直接抢到）
2. 如果不是头节点或获取失败，调用 `shouldParkAfterFailedAcquire` 判断是否该阻塞
3. 如果应该阻塞，调用 `parkAndCheckInterrupt` 挂起线程

**注意 acquire 对中断的处理**：`parkAndCheckInterrupt` 返回 true 表示线程被中断唤醒，但 acquire 不会抛出 InterruptedException，而是记录中断标志，获取成功后通过 `selfInterrupt()` 补上中断。这是"不可中断获取"的语义。

### 3.1.4. shouldParkAfterFailedAcquire — 什么时候该阻塞

```java
// 源码 795 行
private static boolean shouldParkAfterFailedAcquire(Node pred, Node node) {
    int ws = pred.waitStatus;
    if (ws == Node.SIGNAL)
        return true;                        // 前驱已经承诺唤醒我，可以安心阻塞
    if (ws > 0) {
        do {                                // 前驱已取消，跳过所有已取消的前驱
            node.prev = pred = pred.prev;
        } while (pred.waitStatus > 0);
        pred.next = node;
    } else {
        compareAndSetWaitStatus(pred, ws, Node.SIGNAL);  // 设置前驱状态为 SIGNAL
    }
    return false;                           // 不阻塞，下一轮自旋再判断
}
```

这段代码的关键洞察：**一个节点能不能阻塞，取决于它的前驱是否承诺了唤醒它（waitStatus == SIGNAL）。** 如果前驱还没设置 SIGNAL，就不能阻塞——否则前驱释放时可能忘记唤醒你。

所以流程是：

1. 第一次调用：前驱 waitStatus == 0，CAS 设为 SIGNAL，返回 false（不阻塞）
2. 第二次调用：前驱 waitStatus == SIGNAL，返回 true（可以阻塞）

**为什么要两步？** 因为设置 SIGNAL 和再次 tryAcquire 之间可能有窗口——在设置 SIGNAL 之后、阻塞之前，锁可能刚好释放了。两步确保不会错过获取机会。

## 3.2. release — 释放的核心流程

```java
// 源码 1260 行
public final boolean release(int arg) {
    if (tryRelease(arg)) {                  // 子类定义释放语义
        Node h = head;
        if (h != null && h.waitStatus != 0) // 头节点状态非 0，说明有后继需要唤醒
            unparkSuccessor(h);
        return true;
    }
    return false;
}
```

```java
// 源码 638 行
private void unparkSuccessor(Node node) {
    int ws = node.waitStatus;
    if (ws < 0)
        compareAndSetWaitStatus(node, ws, 0);   // 清除状态

    Node s = node.next;
    if (s == null || s.waitStatus > 0) {         // 后继为空或已取消
        s = null;
        for (Node t = tail; t != null && t != node; t = t.prev)  // 从尾部向前找
            if (t.waitStatus <= 0)
                s = t;
    }
    if (s != null)
        LockSupport.unpark(s.thread);            // 唤醒后继线程
}
```

`unparkSuccessor` 有一个细节：当 `next` 为空或已取消时，**从尾部向前遍历**找有效的后继节点。为什么不从头部往后找？因为在 `addWaiter` 中，`node.prev = pred` 先执行，`pred.next = node` 后执行。如果一个节点的 next 为 null，可能只是 next 指针还没设好，从尾部通过 prev 遍历是安全的。

## 3.3. 公平与非公平

AQS 本身不强制公平性。默认行为是**非公平的（barging）**：新来的线程在入队前先尝试 `tryAcquire`，如果恰逢锁释放，可以直接插队获取。

公平锁的做法是在 `tryAcquire` 中先调用 `hasQueuedPredecessors()`：

```java
// 源码 1512 行
public final boolean hasQueuedPredecessors() {
    Node t = tail;
    Node h = head;
    Node s;
    return h != t &&
        ((s = h.next) == null || s.thread != Thread.currentThread());
}
```

如果有线程等得比自己久，`hasQueuedPredecessors()` 返回 true，`tryAcquire` 返回 false，新线程老老实实去排队。

**代价**：公平锁吞吐量显著低于非公平锁（源码注释说"often much slower"），因为线程切换开销大。非公平锁允许"插队"，减少了线程上下文切换。

# 4. 共享模式：获取与释放

## 4.1. acquireShared

```java
// 源码 1281 行
public final void acquireShared(int arg) {
    if (tryAcquireShared(arg) < 0)
        doAcquireShared(arg);
}
```

`tryAcquireShared` 返回值的含义：

| 返回值 | 含义 |
|--------|------|
| 负数 | 获取失败 |
| 0 | 获取成功，但后续共享获取不会成功 |
| 正数 | 获取成功，后续共享获取可能也会成功 |

`doAcquireShared` 的逻辑与 `acquireQueued` 类似，关键区别在于：**共享模式获取成功后，会调用 `setHeadAndPropagate` 向后传播唤醒。**

```java
// 源码 708 行
private void setHeadAndPropagate(Node node, int propagate) {
    Node h = head;
    setHead(node);
    if (propagate > 0 || h == null || h.waitStatus < 0 ||
        (h = head) == null || h.waitStatus < 0) {
        Node s = node.next;
        if (s == null || s.isShared())
            doReleaseShared();
    }
}
```

## 4.2. 为什么共享模式需要"传播"

想象一个 Semaphore 初始许可 = 3，队列中有 5 个等待线程。当释放 3 个许可后：

- 独占模式：只唤醒一个后继
- 共享模式：需要**依次唤醒多个**等待线程，直到许可用完

这就是"传播"的含义：一个共享获取成功后，检查后继是否也是共享模式，如果是，继续唤醒。`PROPAGATE` 状态（waitStatus == -3）就是为了确保这种传播不会在并发中丢失。

## 4.3. doReleaseShared 的循环

```java
// 源码 670 行
private void doReleaseShared() {
    for (;;) {
        Node h = head;
        if (h != null && h != tail) {
            int ws = h.waitStatus;
            if (ws == Node.SIGNAL) {
                if (!compareAndSetWaitStatus(h, Node.SIGNAL, 0))
                    continue;
                unparkSuccessor(h);
            }
            else if (ws == 0 &&
                     !compareAndSetWaitStatus(h, 0, Node.PROPAGATE))
                continue;
        }
        if (h == head)
            break;
    }
}
```

外层循环 `if (h == head) break` 是因为：在唤醒后继的过程中，head 可能已经被其他线程改变了（被唤醒的线程获取成功后会 setHead）。如果 head 变了，需要重新处理新的 head。

# 5. Condition 条件等待

AQS 内部类 `ConditionObject` 实现了 `Condition` 接口，提供了比 `Object.wait()/notify()` 更灵活的条件等待机制。

## 5.1. 两个队列

Condition 涉及两个队列：

- **同步队列**（sync queue）：CLH 队列，等待获取锁
- **条件队列**（condition queue）：单向链表，等待条件成立

一个线程调用 `await()` 时，从同步队列转移到条件队列；调用 `signal()` 时，从条件队列转移到同步队列。

```
await():   同步队列 → 条件队列（释放锁，等待条件）
signal():  条件队列 → 同步队列（转移节点，重新竞争锁）
```

## 5.2. await 流程

```java
// 源码 2032 行
public final void await() throws InterruptedException {
    if (Thread.interrupted())
        throw new InterruptedException();
    Node node = addConditionWaiter();       // ① 加入条件队列
    int savedState = fullyRelease(node);    // ② 完全释放锁（保存重入次数）
    int interruptMode = 0;
    while (!isOnSyncQueue(node)) {          // ③ 不在同步队列上就阻塞
        LockSupport.park(this);
        if ((interruptMode = checkInterruptWhileWaiting(node)) != 0)
            break;
    }
    if (acquireQueued(node, savedState) && interruptMode != THROW_IE)  // ④ 重新获取锁
        interruptMode = REINTERRUPT;
    if (node.nextWaiter != null)
        unlinkCancelledWaiters();           // ⑤ 清理已取消节点
    if (interruptMode != 0)
        reportInterruptAfterWait(interruptMode);
}
```

关键步骤：

1. **加入条件队列**：创建 waitStatus = CONDITION 的节点
2. **完全释放锁**：调用 `fullyRelease`，保存当前 state（支持重入），然后释放
3. **阻塞等待**：循环检查是否被转移到同步队列，不在就 park
4. **重新获取锁**：被 signal 或中断唤醒后，以保存的 state 重新 acquire

## 5.3. signal 流程

```java
// 源码 1937 行
public final void signal() {
    if (!isHeldExclusively())
        throw new IllegalMonitorStateException();
    Node first = firstWaiter;
    if (first != null)
        doSignal(first);       // 转移条件队列第一个节点到同步队列
}
```

核心是 `transferForSignal`：

```java
// 源码 1670 行
final boolean transferForSignal(Node node) {
    if (!compareAndSetWaitStatus(node, Node.CONDITION, 0))  // CAS 修改状态
        return false;                                        // 已取消
    Node p = enq(node);                                      // 入同步队列
    int ws = p.waitStatus;
    if (ws > 0 || !compareAndSetWaitStatus(p, ws, Node.SIGNAL))
        LockSupport.unpark(node.thread);                     // 前驱取消或CAS失败，立刻唤醒
    return true;
}
```

## 5.4. Condition vs Object.wait/notify

| 特性 | Object.wait/notify | Condition |
|------|--------------------|-----------|
| 条件队列数量 | 1 个（锁对象自带） | 多个（每个 ConditionObject 独立） |
| 精确唤醒 | notifyAll 全部唤醒 | signal 精确唤醒特定条件的等待者 |
| 是否需要持锁 | 必须在 synchronized 块内 | 必须在 lock() 内 |
| 中断响应 | 仅支持中断抛异常 | 支持不响应中断、超时等多种模式 |

# 6. 实战：ReentrantLock 如何使用 AQS

ReentrantLock 是 AQS 最经典的实现。它的核心是一个继承自 AQS 的 Sync 内部类，分为公平和非公平两个版本。

## 6.1. 非公平锁的 tryAcquire

```java
// ReentrantLock.NonfairSync 源码
final boolean nonfairTryAcquire(int acquires) {
    final Thread current = Thread.currentThread();
    int c = getState();
    if (c == 0) {                                     // 锁未被持有
        if (compareAndSetState(0, acquires)) {        // CAS 抢锁
            setExclusiveOwnerThread(current);
            return true;
        }
    }
    else if (current == getExclusiveOwnerThread()) {  // 重入
        int nextc = c + acquires;
        if (nextc < 0)
            throw new Error("Maximum lock count exceeded");
        setState(nextc);
        return true;
    }
    return false;
}
```

两个分支：
- **state == 0**：CAS 抢锁，不关心队列中有没有等待者（非公平）
- **当前线程持有锁**：重入，state + 1（不需要 CAS，因为只有持有锁的线程才能到这里）

## 6.2. tryRelease

```java
// ReentrantLock.Sync 源码
protected final boolean tryRelease(int releases) {
    int c = getState() - releases;
    if (Thread.currentThread() != getExclusiveOwnerThread())
        throw new IllegalMonitorStateException();
    boolean free = false;
    if (c == 0) {                     // 完全释放
        free = true;
        setExclusiveOwnerThread(null);
    }
    setState(c);                       // 部分释放（重入减 1）
    return free;
}
```

只有 state 减到 0 时才完全释放锁。否则只是重入次数减 1。

## 6.3. 公平锁的 tryAcquire

```java
// ReentrantLock.FairSync 源码
protected final boolean tryAcquire(int acquires) {
    final Thread current = Thread.currentThread();
    int c = getState();
    if (c == 0) {
        if (!hasQueuedPredecessors() &&          // ★ 唯一区别：先检查队列
            compareAndSetState(0, acquires)) {
            setExclusiveOwnerThread(current);
            return true;
        }
    }
    else if (current == getExclusiveOwnerThread()) {
        int nextc = c + acquires;
        if (nextc < 0)
            throw new Error("Maximum lock count exceeded");
        setState(nextc);
        return true;
    }
    return false;
}
```

与非公平锁唯一区别：**`!hasQueuedPredecessors()`**——只有队列中没有更早的等待者，才尝试 CAS 抢锁。

## 6.4. lock() 的快捷路径

非公平锁的 `lock()` 有一个额外的优化——直接 CAS 抢锁：

```java
// ReentrantLock.NonfairSync
final void lock() {
    if (compareAndSetState(0, 1))           // 直接抢！不等 tryAcquire 的逻辑
        setExclusiveOwnerThread(Thread.currentThread());
    else
        acquire(1);                          // 抢不到走 AQS 标准流程
}
```

而公平锁直接走 `acquire(1)`，因为公平锁的 `tryAcquire` 会检查队列。

# 7. 其他基于 AQS 的同步器

| 同步器 | 模式 | state 含义 | 核心方法 |
|--------|------|-----------|---------|
| ReentrantLock | 独占 | 0/重入次数 | tryAcquire / tryRelease |
| Semaphore | 共享 | 剩余许可 | tryAcquireShared / tryReleaseShared |
| CountDownLatch | 共享 | 剩余计数 | tryAcquireShared / tryReleaseShared |
| ReentrantReadWriteLock | 独占+共享 | 高16位读/低16位写 | 全部五方法 |
| CyclicBarrier | 不直接用 AQS | 基于 ReentrantLock + Condition | — |

**选型指南**：

- 需要"互斥" → ReentrantLock（独占）
- 需要"限流" → Semaphore（共享）
- 需要"等 N 个线程完成" → CountDownLatch（共享，一次性）
- 需要"读写分离" → ReentrantReadWriteLock（混合模式）
- 需要"循环屏障" → CyclicBarrier（基于 Lock + Condition）

# 8. 常见误解辨析

## 8.1. "AQS 是公平的"

AQS 默认非公平。公平性取决于子类的 `tryAcquire` 实现。ReentrantLock 默认也是非公平的。

## 8.2. "CLH 队列保证 FIFO 获取"

CLH 队列保证 FIFO 入队顺序，但**不保证 FIFO 获取顺序**。非公平模式下，新线程可以在入队前"插队"抢到锁。即使是队列中第一个节点的线程被唤醒后，也需要重新 tryAcquire，可能被新来的线程抢走。

## 8.3. "Node 的 next 指针总是准确的"

不是。`addWaiter` 中先设 `prev` 再设 `next`，中间有窗口。当 `next` 为 null 时，AQS 会从 tail 向前遍历找节点。这是 `prev` 链存在的主要原因——**prev 是可靠的，next 可能滞后**。

## 8.4. "共享模式不需要独占"

共享模式不排斥其他共享获取，但**排斥独占获取**。ReentrantReadWriteLock 中，读锁（共享）和写锁（独占）互斥：有读锁时不能获取写锁，有写锁时不能获取读锁。
