---
title: ThreadPoolExecutor 源码深度解析
date: 2026-04-22
tags:
  - Java
  - 并发
  - 线程池
  - 源码
aliases:
  - 线程池
  - TPE
doc_id: "53582ca9ca"
---

# 1. ThreadPoolExecutor 源码深度解析

> [!abstract] 阅读指引
> 本文基于 JDK 1.8.0_201 源码，由浅入深讲解 ThreadPoolExecutor。从核心参数到内部状态表示，从任务提交流程到工作循环，再到关闭机制与深度追问，逐步建立源码级理解。

---

## 1.1. 基础：7 大核心参数

> [!question] Q：ThreadPoolExecutor 有哪些核心参数？各自作用是什么？

```java
public ThreadPoolExecutor(
    int corePoolSize,                  // 1. 核心线程数
    int maximumPoolSize,               // 2. 最大线程数
    long keepAliveTime,                // 3. 非核心线程空闲存活时间
    TimeUnit unit,                     // 4. 存活时间单位
    BlockingQueue<Runnable> workQueue, // 5. 工作队列
    ThreadFactory threadFactory,       // 6. 线程工厂
    RejectedExecutionHandler handler   // 7. 拒绝策略
)
```

| 参数 | 作用 | 注意 |
|------|------|------|
| `corePoolSize` | 核心线程数，即使空闲也不回收（除非 `allowCoreThreadTimeOut`） | 默认懒创建，需 `prestartAllCoreThreads()` 预热 |
| `maximumPoolSize` | 线程池最大线程数 | 当队列满时才创建非核心线程 |
| `keepAliveTime` | 非核心线程空闲超时时间 | `allowCoreThreadTimeOut=true` 时也作用于核心线程 |
| `unit` | 时间单位 | — |
| `workQueue` | 存放待执行任务的阻塞队列 | 三种策略见下 |
| `threadFactory` | 创建线程的工厂 | 自定义可设置线程名、守护线程等 |
| `handler` | 饱和拒绝策略 | 默认 `AbortPolicy` |

> [!tip] 队列选型对比
> | 队列类型 | 特点 | 适用场景 |
> |---------|------|---------|
> | `SynchronousQueue` | 不存储，直接交接 | `newCachedThreadPool`，高吞吐 |
> | `LinkedBlockingQueue` | 无界队列（不设容量） | `newFixedThreadPool`，任务独立无依赖 |
> | `ArrayBlockingQueue` | 有界队列 | 生产环境推荐，防止 OOM |

---

## 1.2. ctl 位运算设计

> [!question] Q：ThreadPoolExecutor 如何用一个 AtomicInteger 同时维护运行状态和线程数？

```java
private final AtomicInteger ctl = new AtomicInteger(ctlOf(RUNNING, 0));
private static final int COUNT_BITS = Integer.SIZE - 3;     // 29
private static final int CAPACITY   = (1 << COUNT_BITS) - 1; // 低29位全1

// 高3位：运行状态    低29位：线程数
private static final int RUNNING    = -1 << COUNT_BITS;  // 111...000
private static final int SHUTDOWN   =  0 << COUNT_BITS;  // 000...000
private static final int STOP       =  1 << COUNT_BITS;  // 001...000
private static final int TIDYING    =  2 << COUNT_BITS;  // 010...000
private static final int TERMINATED =  3 << COUNT_BITS;  // 011...000

// 拆包/打包
private static int runStateOf(int c)     { return c & ~CAPACITY; }
private static int workerCountOf(int c)  { return c & CAPACITY;  }
private static int ctlOf(int rs, int wc) { return rs | wc;      }
```

> [!tip] 为什么 RUNNING = -1？
> 高3位为 `111`（-1 的补码），使得 `RUNNING < SHUTDOWN < STOP < TIDYING < TERMINATED`。这样可以直接用 `c < SHUTDOWN` 判断是否 RUNNING，`c >= SHUTDOWN` 判断是否已关闭，数值比较即为状态比较。

**运行状态转换**：

```mermaid
stateDiagram-v2
    [*] --> RUNNING
    RUNNING --> SHUTDOWN : shutdown()
    RUNNING --> STOP : shutdownNow()
    SHUTDOWN --> STOP : shutdownNow()
    SHUTDOWN --> TIDYING : 队列空 && 线程数为0
    STOP --> TIDYING : 线程数为0
    TIDYING --> TERMINATED : terminated()完成
    TERMINATED --> [*]
```

| 状态 | 接受新任务 | 处理队列任务 | 中断进行中任务 |
|------|:--------:|:----------:|:------------:|
| RUNNING | ✅ | ✅ | ❌ |
| SHUTDOWN | ❌ | ✅ | ❌ |
| STOP | ❌ | ❌ | ✅ |
| TIDYING /ˈtaɪdiɪŋ/ | ❌ | ❌ | ❌ |
| TERMINATED | ❌ | ❌ | ❌ |

> [!tip] TIDYING 与 TERMINATED 的区别
> 本质区别是 **`terminated()` 钩子是否执行完毕**。
> * TIDYING 表示线程数为0、队列为空，池已"整理好"，但 `terminated()` 钩子正在执行中；
> * TERMINATED 表示钩子执行完毕，线程池彻底终止。
> 
> TIDYING 是一个==瞬态==，仅存在于 `terminated()` 执行期间。
> 它的意义在于：如果用户重写了 `terminated()` 做资源清理，在清理完成前，外部调用 `awaitTermination()` 不会被错误唤醒——只有到了 TERMINATED 才会 `termination.signalAll()`。

---

## 1.3. execute() 执行流程

> [!question] Q：描述 ThreadPoolExecutor.execute() 的完整执行流程？

源码位置：`ThreadPoolExecutor.java:1342-1380`

```java
public void execute(Runnable command) {
    if (command == null) throw new NullPointerException();
    int c = ctl.get();
    // 步骤1：当前线程数 < corePoolSize，直接创建核心线程
    if (workerCountOf(c) < corePoolSize) {
        if (addWorker(command, true))
            return;
        c = ctl.get(); // addWorker 失败，重新读取 ctl
    }
    // 步骤2：线程数 >= corePoolSize，尝试入队
    if (isRunning(c) && workQueue.offer(command)) {
        int recheck = ctl.get();
        // 双重检查：入队后池可能被 shutdown 了
        if (!isRunning(recheck) && remove(command))
            reject(command);
        // 入队成功但没有工作线程，创建一个空线程消费队列
        else if (workerCountOf(recheck) == 0)
            addWorker(null, false);
    }
    // 步骤3：队列满了，尝试创建非核心线程
    else if (!addWorker(command, false))
        reject(command); // 也满了，执行拒绝策略
}
```

> [!warning] 步骤2 的双重检查为什么必要？
> 入队成功到 recheck 之间，可能执行了 `shutdown()`。如果池已关闭且任务还在队列中，就必须回滚（remove + reject）。此外 `workerCountOf(recheck) == 0` 的检查处理了一种边界场景：所有工作线程恰好在入队前全部终止，需要创建一个新线程来消费队列中的任务。

---

## 1.4. Worker 与工作循环

### 1.4.1. Worker 内部类

> [!question] Q：Worker 为什么继承 AQS 而不是用 ReentrantLock？

源码位置：`ThreadPoolExecutor.java:595-664`

```java
private final class Worker
    extends AbstractQueuedSynchronizer
    implements Runnable
{
    final Thread thread;        // 工作线程
    Runnable firstTask;         // 首个任务（可能为null）
    volatile long completedTasks;

    Worker(Runnable firstTask) {
        setState(-1); // inhibit interrupts until runWorker ← 关键！
        this.firstTask = firstTask;
        this.thread = getThreadFactory().newThread(this);
    }

    public void run() { runWorker(this); }

    // 不可重入锁！tryAcquire 用 CAS(0→1)，已持有则失败
    protected boolean tryAcquire(int unused) {
        if (compareAndSetState(0, 1)) {
            setExclusiveOwnerThread(Thread.currentThread());
            return true;
        }
        return false;
    }
}
```

> [!important] 三个关键设计决策
>
> 1. **继承 AQS 而非用 ReentrantLock**：因为需要==不可重入==的互斥锁。如果用 ReentrantLock（可重入），正在执行任务的 Worker 线程调用自身持有的锁的 `tryLock()` 仍会成功，`interruptIdleWorkers()` 就无法通过 `tryLock()` 区分"空闲"（state=0，tryLock 成功）和"执行中"（ReentrantLock 可重入，tryLock 也成功）的线程，导致执行中的线程被错误中断。
>
> 2. **构造时 state = -1**：使得 `tryAcquire` 永远失败（CAS(0→1) 对 -1 无效），从而在 `runWorker()` 调用 `w.unlock()` 之前，`interruptIdleWorkers()` 中的 `w.tryLock()` 会失败，==阻止了线程启动前被中断==。
>
> 3. **lock/unlock 的语义**：`w.lock()` = 开始执行任务（标记为忙碌）；`w.unlock()` = 任务执行完毕（标记为空闲）。`isLocked()` 用于判断线程是否正在执行任务。

### 1.4.2. runWorker() — 核心工作循环

> [!question] Q：描述 runWorker() 的执行逻辑，异常时如何处理？

源码位置：`ThreadPoolExecutor.java:1127-1169`

```java
final void runWorker(Worker w) {
    Thread wt = Thread.currentThread();
    Runnable task = w.firstTask;
    w.firstTask = null;
    w.unlock(); // allow interrupts（将 state 从 -1 恢复为 0）
    boolean completedAbruptly = true;
    try {
        // 循环：先执行 firstTask，再从 getTask() 取任务
        while (task != null || (task = getTask()) != null) {
            w.lock(); // 标记为忙碌，防止被 interruptIdleWorkers 中断
            // 双重检查：如果池正在 STOP，确保线程被中断
            if ((runStateAtLeast(ctl.get(), STOP) ||
                 (Thread.interrupted() &&
                  runStateAtLeast(ctl.get(), STOP))) &&
                !wt.isInterrupted())
                wt.interrupt();
            try {
                beforeExecute(wt, task); // 钩子
                Throwable thrown = null;
                try {
                    task.run();           // 执行任务
                } catch (RuntimeException x) {
                    thrown = x; throw x;
                } catch (Error x) {
                    thrown = x; throw x;
                } catch (Throwable x) {
                    thrown = x; throw new Error(x);
                } finally {
                    afterExecute(task, thrown); // 钩子
                }
            } finally {
                task = null;
                w.completedTasks++;
                w.unlock(); // 标记为空闲
            }
        }
        completedAbruptly = false;
    } finally {
        processWorkerExit(w, completedAbruptly); // 退出处理
    }
}
```

> [!warning] 高频追问：任务抛异常后线程会怎样？
> **线程会终止**。异常会逃出 `while` 循环，进入 `processWorkerExit(w, true)`。注意 `completedAbruptly=true` 时会额外调用 `decrementWorkerCount()`（因为异常退出时没走 `getTask()` 的正常减计数路径）。然后在 `processWorkerExit` 中会 `addWorker(null, false)` ==创建新线程替代==。

### 1.4.3. getTask() — 线程获取任务与空闲回收

> [!question] Q：核心线程是如何实现不回收的？非核心线程空闲超时如何退出？

源码位置：`ThreadPoolExecutor.java:1046-1082`

```java
private Runnable getTask() {
    boolean timedOut = false;
    for (;;) {
        int c = ctl.get();
        int rs = runStateOf(c);
        // SHUTDOWN + (STOP 或 队列空) → 返回null → 线程退出
        if (rs >= SHUTDOWN && (rs >= STOP || workQueue.isEmpty())) {
            decrementWorkerCount();
            return null;
        }
        int wc = workerCountOf(c);
        // 是否需要超时控制？
        boolean timed = allowCoreThreadTimeOut || wc > corePoolSize;
        // 超时退出条件：(超时 且 需要回收) 且 (线程数>1 或 队列为空)
        if ((wc > maximumPoolSize || (timed && timedOut))
            && (wc > 1 || workQueue.isEmpty())) {
            if (compareAndDecrementWorkerCount(c))
                return null; // CAS减计数成功，线程退出
            continue; // CAS失败，重试
        }
        try {
            // 核心：timed决定是poll(超时等待)还是take(永久等待)
            Runnable r = timed ?
                workQueue.poll(keepAliveTime, TimeUnit.NANOSECONDS) :
                workQueue.take();
            if (r != null) return r;
            timedOut = true; // poll超时，下一轮判断是否退出
        } catch (InterruptedException retry) {
            timedOut = false; // 被中断，重试
        }
    }
}
```

> [!important] 核心线程不回收的原理
> + 当 `wc <= corePoolSize` 且 `allowCoreThreadTimeOut=false` 时，`timed=false`，调用 `workQueue.take()` ==永久阻塞等待==，线程不会退出。
> + `wc > corePoolSize` 时 `timed=true`，调用 `workQueue.poll(keepAliveTime)`，超时后 `timedOut=true`，下一轮循环 CAS 减计数后返回 null，线程退出。
>
> 所以核心线程的"不回收"本质上就是==take() 永久阻塞==，而不是有特殊的保护机制。

### 1.4.4. 预热机制：prestartCoreThread()

> [!question] Q：线程池预热有什么用？预热后的线程会立即执行任务吗？

默认情况下，核心线程是**懒创建**的——只有当任务提交后 `execute()` 发现 `workerCount < corePoolSize` 时才会创建。这意味着第一个任务提交时有额外的线程创建开销（Thread 对象创建 + 栈分配 + ThreadFactory 回调）。

**预热 API**：

```java
public boolean prestartCoreThread() {
    return workerCountOf(ctl.get()) < corePoolSize &amp;&amp;
        addWorker(null, true);
}
public int prestartAllCoreThreads() {
    int n = 0;
    while (addWorker(null, true))
        ++n;
    return n;
}
```

两个方法的核心都是 `addWorker(null, true)`——创建一个 **firstTask=null** 的 Worker，标记为核心线程（`core=true`）。Worker 启动后进入 `runWorker()`，`firstTask` 为 null，直接进入 `getTask()` 从队列取任务：

- 如果队列中有任务 → 立即执行
- 如果队列为空 → `timed=false`（核心线程），阻塞在 `workQueue.take()` 上等待

> [!warning] 预热有什么坑？
> 1. **预热≠预加载任务**：如果队列为空，预热线程只是"就绪等待"，不会实际执行任何任务。要"预热并执行初始任务"需要手动 `execute()` 后再预热。
> 2. **预热线程数上限受 corePoolSize 限制**：`prestartAllCoreThreads()` 最多创建到 `corePoolSize` 个，再多 `addWorker(null, true)` 会返回 false。
> 3. **预热后如果业务长期空闲**：线程会永久阻塞在 `take()` 上（除非 `allowCoreThreadTimeOut=true`），占用系统资源。

---

## 1.5. 关闭流程与拒绝策略

### 1.5.1. shutdown() vs shutdownNow()

> [!question] Q：shutdown() 和 shutdownNow() 的区别？

**shutdown()** — 温和关闭（`源码:1393-1405`）：

```java
public void shutdown() {
    mainLock.lock();
    try {
        checkShutdownAccess();
        advanceRunState(SHUTDOWN);      // 状态 → SHUTDOWN
        interruptIdleWorkers();         // 中断空闲线程（tryLock成功的才是空闲）
        onShutdown();
    } finally {
        mainLock.unlock();
    }
    tryTerminate();
}
```

**shutdownNow()** — 强制关闭（`源码:1424-1438`）：

```java
public List<Runnable> shutdownNow() {
    mainLock.lock();
    try {
        checkShutdownAccess();
        advanceRunState(STOP);          // 状态 → STOP
        interruptWorkers();             // 中断所有线程（包括正在执行的）
        tasks = drainQueue();           // 排空队列，返回未执行任务
    } finally {
        mainLock.unlock();
    }
    tryTerminate();
    return tasks;
}
```

| 维度 | shutdown() | shutdownNow() |
|------|-----------|---------------|
| 状态 | SHUTDOWN | STOP |
| 新任务 | 拒绝 | 拒绝 |
| 队列任务 | 继续执行 | 返回不再执行 |
| 执行中任务 | 等待完成 | 尝试中断 |
| 中断策略 | 仅中断空闲线程（`tryLock`） | 中断所有线程 |
| 返回值 | void | `List<Runnable>` 未执行任务 |

### 1.5.2. 优雅关闭线程池

> [!question] Q：如何优雅关闭线程池？

**标准三步法**：

```java
// 第一步：停止接收新任务
executor.shutdown();

// 第二步：等待已提交任务执行完
if (!executor.awaitTermination(60, TimeUnit.SECONDS)) {
    // 第三步：超时后强制关闭
    executor.shutdownNow();
    // 再给一点时间让被中断的任务收尾
    if (!executor.awaitTermination(10, TimeUnit.SECONDS)) {
        log.error("线程池未完全关闭");
    }
}
```

> [!important] 为什么需要 awaitTermination？
> `shutdown()` 是非阻塞的，仅将状态改为 SHUTDOWN 就返回。`awaitTermination` 才是真正==阻塞等待==所有 Worker 退出。`tryTerminate()` 在检测到还有 Worker 时，会中断一个空闲 Worker 传播 shutdown 信号，Worker 被中断后在 `getTask()` 中返回 null 退出，再次触发 `tryTerminate()`，如此==协作推进==直到所有 Worker 退出、池变为 TERMINATED：
> ```java
> if (workerCountOf(ctl.get()) != 0) {
>     interruptIdleWorkers(ONLY_ONE);
>     return; // 还有线程在跑，协作推进
> }
> ```

**Spring 中的最佳实践**：

```java
@PreDestroy
public void destroy() {
    executor.shutdown();
    if (!executor.awaitTermination(60, TimeUnit.SECONDS)) {
        executor.shutdownNow();
    }
}
```

> [!warning] 常见坑
> 1. **任务要响应中断**：`shutdownNow()` 会 interrupt Worker，但如果任务死循环不检查中断，线程永远不会退出
>    ```java
>    // 错误：shutdownNow 也停不下来
>    while (true) { doSomething(); }
>    // 正确：检查中断状态
>    while (!Thread.currentThread().isInterrupted()) { doSomething(); }
>    ```
> 2. **shutdownNow 返回的未执行任务要处理**：否则这些任务就丢了
>    ```java
>    List<Runnable> undone = executor.shutdownNow();
>    log.warn("未执行任务数: {}", undone.size());
>    ```
> 3. **`isShutdown()` ≠ `isTerminated()`**：`isShutdown()` 只表示调用了 shutdown，不代表线程都停了；判断是否真正终止要用 `isTerminated()`

### 1.5.3. tryTerminate() — 终止流程

> [!question] Q：线程池如何从 SHUTDOWN/STOP 转换到 TERMINATED？

源码位置：`ThreadPoolExecutor.java:696-725`

```java
final void tryTerminate() {
    for (;;) {
        int c = ctl.get();
        // 以下情况不能终止，直接返回：
        // 1. 还在 RUNNING
        // 2. 已经 >= TIDYING（别的线程在处理终止）
        // 3. SHUTDOWN 但队列非空（还有任务要处理）
        if (isRunning(c) ||
            runStateAtLeast(c, TIDYING) ||
            (runStateOf(c) == SHUTDOWN && !workQueue.isEmpty()))
            return;
        // 还有工作线程 → 中断一个空闲线程传播 shutdown 信号
        if (workerCountOf(c) != 0) {
            interruptIdleWorkers(ONLY_ONE);
            return;
        }
        // CAS: ctl → TIDYING + workerCount=0
        mainLock.lock();
        try {
            if (ctl.compareAndSet(c, ctlOf(TIDYING, 0))) {
                try {
                    terminated(); // 钩子方法
                } finally {
                    ctl.set(ctlOf(TERMINATED, 0));
                    termination.signalAll(); // 唤醒 awaitTermination()
                }
                return;
            }
        } finally {
            mainLock.unlock();
        }
    }
}
```

> [!tip] tryTerminate 的调用时机
> 在以下操作后都会调用 `tryTerminate()`：`shutdown()`、`shutdownNow()`、`remove()`、`purge()`、`addWorkerFailed()`、`processWorkerExit()`。这确保了任何可能导致终止条件满足的操作后，都能及时推进终止流程。

### 1.5.4. 四种拒绝策略

> [!question] Q：ThreadPoolExecutor 的拒绝策略有哪些？生产环境应该用哪个？

| 策略 | 行为 | 源码 |
|------|------|------|
| **AbortPolicy**（默认） | 抛 `RejectedExecutionException` | `throw new RejectedExecutionException(...)` |
| **CallerRunsPolicy** | 调用者线程执行任务 | `if (!e.isShutdown()) r.run()` |
| **DiscardPolicy** | 静默丢弃 | 空方法 |
| **DiscardOldestPolicy** | 丢弃队列头（最老）任务，重试 execute | `e.getQueue().poll(); e.execute(r)` |

> [!warning] 生产环境选型
> - **不推荐默认 AbortPolicy**：任务丢了还抛异常，调用方需 try-catch
> - **推荐 CallerRunsPolicy**：自带背压效果，调用者线程执行任务时无法提交新任务，自动降低提交速率
> - **DiscardOldestPolicy 慎用**：如果队列是优先级队列，丢弃的是优先级最高的任务
> - **最佳实践**：自定义拒绝策略，记录日志 + 持久化到 DB/MQ 后续重试

### 1.5.5. allowCoreThreadTimeOut：核心线程的空闲回收

> [!question] Q：核心线程一定不会被回收吗？能否让核心线程也按超时退出？

默认 `allowCoreThreadTimeOut = false`，核心线程即使空闲也会一直存活。这在某些场景下是资源浪费——比如业务有明显的峰谷，低峰期大量核心线程无事可做，却一直占用内存和线程调度资源。

**开启后会发生什么？**

```java
public void allowCoreThreadTimeOut(boolean value) {
    if (value && keepAliveTime <= 0)
        throw new IllegalArgumentException(...);
    boolean oldValue = allowCoreThreadTimeOut;
    if (value && oldValue != value) {
        allowCoreThreadTimeOut = value;
        interruptIdleWorkers(); // ← 关键！中断空闲核心线程，触发重新评估
    }
}
```

开启后，`getTask()` 中的 `timed` 判断变为：

```java
boolean timed = allowCoreThreadTimeOut || wc > corePoolSize;
```

只要 `allowCoreThreadTimeOut=true`，**所有线程**（包括核心线程）都走 `poll(keepAliveTime)` 超时等待路径。超时后 `timedOut=true`，下一轮循环满足 `(timed && timedOut) && (wc > 1 || workQueue.isEmpty())` 就会退出。

> [!important] 回收条件的双重保护
> 为什么要求 `wc > 1 || workQueue.isEmpty()`？
> - `wc > 1`：至少保留一个线程处理队列中的任务，避免"最后一个线程也退出了，但队列里还有任务没人处理"
> - `workQueue.isEmpty()`：如果队列为空，即使只剩一个线程也可以安全退出
>
> 这个条件确保了**不会在有积压任务时把最后一个 Worker 也回收掉**。

**典型应用场景**：Spring 的 `ThreadPoolTaskExecutor` 配置动态线程池时，常配合 `allowCoreThreadTimeOut = true` 实现"高峰期扩容、低峰期缩容"。

---

## 1.6. 深度追问与陷阱

### 1.6.1. 为什么不推荐 Executors 快捷方法？

> [!question] Q：阿里巴巴规约为什么禁止使用 Executors 创建线程池？

| 方法 | 问题 |
|------|------|
| `newFixedThreadPool` | `LinkedBlockingQueue` 无界 → 任务堆积 OOM |
| `newSingleThreadExecutor` | 同上，无界队列 |
| `newCachedThreadPool` | `maximumPoolSize = Integer.MAX_VALUE` → 无限创建线程 OOM |

生产环境必须==手动创建 ThreadPoolExecutor==，明确指定有界队列和最大线程数。

### 1.6.2. setCorePoolSize() 动态调参

> [!question] Q：运行时能修改核心线程数吗？修改后如何生效？

源码位置：`ThreadPoolExecutor.java:1553-1571`

```java
public void setCorePoolSize(int corePoolSize) {
    int delta = corePoolSize - this.corePoolSize;
    this.corePoolSize = corePoolSize;
    if (workerCountOf(ctl.get()) > corePoolSize)
        interruptIdleWorkers();          // 缩小：中断多余空闲线程
    else if (delta > 0) {
        // 扩大：启发式地创建新线程消费队列
        int k = Math.min(delta, workQueue.size());
        while (k-- > 0 && addWorker(null, true)) {
            if (workQueue.isEmpty()) break;
        }
    }
}
```

核心线程数**缩小**：空闲线程在 `getTask()` 中发现 `wc > corePoolSize` 变为 `timed=true`，下次超时自动退出。

核心线程数**扩大**：立即创建新线程（最多 `min(delta, queueSize)` 个）来消费队列中的积压任务。

### 1.6.3. 线程池监控指标

> [!question] Q：如何监控线程池运行状态？

```java
// 基础指标
executor.getPoolSize()          // 当前线程数
executor.getActiveCount()       // 活跃线程数（Worker.isLocked()）
executor.getQueue().size()      // 队列积压任务数
executor.getCompletedTaskCount() // 已完成任务数
executor.getLargestPoolSize()   // 历史最大线程数

// 告警规则（参考）
// 1. 队列积压 > 容量 80% → 告警
// 2. 活跃线程数持续 == 最大线程数 → 扩容或优化
// 3. completedTaskCount 停滞 → 可能死锁或阻塞
```

> [!tip] 自定义监控方案
> 继承 ThreadPoolExecutor，重写 `beforeExecute` / `afterExecute` / `terminated`，记录每个任务的执行耗时、成功率等指标，对接 Metrics 系统。

### 1.6.4. 线程池参数如何设置？

> [!question] Q：线程池的核心线程数和最大线程数怎么确定？

| 任务类型 | 推荐公式 | 原因 |
|---------|---------|------|
| CPU 密集型 | `corePoolSize = CPU核数`（或 `+1` 以应对偶发的线程上下文切换/GC 暂停） | 线程数过多会导致频繁的上下文切换，反而降低吞吐量 |
| IO 密集型 | `corePoolSize = CPU核数 × 2` 或 `CPU核数 / (1 - 阻塞比)` | 线程大部分时间在等待IO，需更多线程 |
| 混合型 | 拆分为 CPU 密集和 IO 密集两个池 | 不同类型任务隔离 |

> [!warning] 公式只是起点
> 实际生产环境必须==压测验证==。关注 RT P99、吞吐量、线程池队列积压等指标，逐步调整。

### 1.6.5. addWorker() 的 retry 逻辑

> [!question] Q：addWorker() 中两层 for 循环 + retry 的作用？

源码位置：`ThreadPoolExecutor.java:901-966`

```java
retry:                           // ← 外层循环标签
for (;;) {                       // ← 外层：检查池状态
    for (;;) {                   // ← 内层：CAS 更新 workerCount
        if (compareAndIncrementWorkerCount(c))
            break retry;         // ← CAS 成功，跳出整个外层循环
        c = ctl.get();
        if (runStateOf(c) != rs)
            continue retry;      // ← 状态变了，回到外层重新检查状态
        // else: CAS失败（workerCount被并发修改），内层重试
    }
}
```

- **外层循环**：验证池状态是否允许创建线程
- **内层循环**：CAS 递增 workerCount，失败了说明并发冲突，重试即可
- `continue retry`：状态变了必须从头检查；`break retry`：计数成功进入创建线程阶段

> [!tip] SHUTDOWN 下 firstTask==null 的含义
> 外层循环的核心判断（源码:908-912）：
> ```java
> if (rs >= SHUTDOWN &&
>     ! (rs == SHUTDOWN &&
>        firstTask == null &&
>        ! workQueue.isEmpty()))
>     return false;
> ```
> SHUTDOWN 状态下，**唯一允许创建线程的情况**是 `firstTask==null 且队列非空`——创建一个"没有初始任务"的 Worker，纯粹为了消费队列残留任务。因为 SHUTDOWN 的语义是：不接受新任务，但队列已有的任务要执行完。
>
> `firstTask` 是 Worker 的"起步任务"，有值时直接执行；为 null 时 Worker 启动后进入 `runWorker`，跳过 firstTask，从 `getTask()` 取队列任务消费。所有 `addWorker(null, ...)` 的调用场景：
>
> | 位置 | 场景 | 为什么 firstTask=null |
> |------|------|---------------------|
> | `execute():1376` | 入队成功但 workerCount==0 | 任务已在队列中，Worker 自己去 getTask 取 |
> | `processWorkerExit():1025` | Worker 退出后补充线程 | 队列可能还有任务，创建空线程消费 |
> | `setCorePoolSize():1566` | 增大核心线程数 | 新线程直接从队列取任务 |
> | `ensurePrestart():1593/1603` | 预启动核心线程 | 预热，等任务来了再取 |

### 1.6.6. ScheduledThreadPoolExecutor：从 ThreadPoolExecutor 延伸

> [!question] Q：ScheduledThreadPoolExecutor 和 ThreadPoolExecutor 是什么关系？它的队列有什么特殊之处？

`ScheduledThreadPoolExecutor` 是 `ThreadPoolExecutor` 的**直接子类**，核心差异在于：

**1. 任务调度机制**

`ScheduledThreadPoolExecutor` 的 `schedule()`、`scheduleAtFixedRate()` 等方法最终都调用内部的 `delayedExecute()`：

```java
private void delayedExecute(RunnableScheduledFuture<?> task) {
    if (isShutdown())
        reject(task);
    else {
        super.getQueue().add(task);         // ← 任务入队（DelayedWorkQueue）
        if (isShutdown() &amp;&amp; ...)
            remove(task);
        else
            prestartCoreThread();           // ← 确保至少有一个 Worker 在跑
    }
}
```

注意：`delayedExecute` 并没有调用父类的 `execute()`，而是直接把任务 `add` 到队列，再 `prestartCoreThread()` 确保至少有一个 Worker。Worker 进入 `runWorker()` → `getTask()` → `DelayedWorkQueue.take()`，后者会按任务的**触发时间排序**阻塞等待。

**2. DelayedWorkQueue 的特殊之处**

```java
static class DelayedWorkQueue extends AbstractQueue<Runnable>
                            implements BlockingQueue<Runnable>
```

- **底层结构**：基于小根堆（binary heap）实现，按 `ScheduledFutureTask.time` 排序——触发时间最早的任务在堆顶
- **`take()` 的行为**：如果堆顶任务还未到触发时间，调用 `available.awaitNanos(delay)` 精确等待，而不是永久阻塞。这实现了"到点才唤醒"
- **无界队列**：`DelayedWorkQueue` 容量固定为 `Integer.MAX_VALUE`，所以 ScheduledThreadPoolExecutor 实际上不受 `maximumPoolSize` 约束——所有任务都进队列，不会触发创建非核心线程

**3. 为什么 maximumPoolSize 固定为 Integer.MAX_VALUE？**

看构造器源码：

```java
public ScheduledThreadPoolExecutor(int corePoolSize) {
    super(corePoolSize, Integer.MAX_VALUE, 0, NANOSECONDS,
          new DelayedWorkQueue());
}
```

`maximumPoolSize = Integer.MAX_VALUE` 看似危险，但因为 `DelayedWorkQueue` 是无界的，`execute()` 永远不会走到"队列满了创建非核心线程"的分支。这个参数只是"形式上满足父类要求"。

> [!warning] 面试常见追问
> 1. **定时任务抛异常会怎样？** `ScheduledFutureTask.run()` 捕获异常后 setException，但**不会终止 Worker**。对于 `scheduleAtFixedRate`，如果任务抛异常，后续周期会被**取消**，不会再执行——这是一个大坑。
> 2. **`scheduleWithFixedDelay` 和 `scheduleAtFixedRate` 的区别**：前者是"上次执行结束 + delay 后执行"，后者是"严格按周期触发（不管上次是否执行完）"，重叠时会累积或丢弃（取决于具体实现）。
> 3. **为什么不用 `Timer`？** `Timer` 是单线程的，一个任务抛异常会导致所有定时任务停止；`ScheduledThreadPoolExecutor` 多线程隔离，单个任务异常不影响其他任务。

---

## 1.7. 自检清单

> [!todo] 逐项确认，能不看书答出即为掌握
> - [x] 说出 7 大核心参数及各自含义
> - [x] 解释 ctl 的位运算设计（高3位状态 + 低29位计数）
> - [x] 说出 5 种运行状态及转换条件
> - [ ] 画出 execute() 的三步流程图
> - [x] 解释 Worker 为什么继承 AQS 而非用 ReentrantLock
> - [ ] 解释 Worker 构造时 setState(-1) 的作用
> - [ ] 描述 runWorker() 的完整逻辑，特别是异常处理
> - [x] 解释核心线程不回收的原理（take vs poll）
> - [ ] 对比 shutdown() 和 shutdownNow() 的区别
> - [ ] 描述优雅关闭线程池的标准三步法及常见坑
> - [ ] 描述 tryTerminate() 的触发时机和逻辑
> - [ ] 说出 4 种拒绝策略及生产环境选型
> - [ ] 解释为什么不推荐 Executors 快捷方法
> - [ ] 描述 setCorePoolSize() 动态调参的生效机制
> - [ ] 线程池参数设置方法论 + 压测验证
> - [ ] 线程池监控指标和告警规则

---

> [!quote] 参考资料
> - 源码：[[study-resources/jdk/java/util/concurrent/ThreadPoolExecutor.java]]
> - 《Java并发编程的艺术》第9章
> - 美团技术博客：Java线程池实现原理及其在美团业务中的实践
