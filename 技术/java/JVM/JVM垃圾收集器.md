---
title: JVM 垃圾收集器
tags:
  - Java
  - JVM
  - GC
aliases:
  - Java 垃圾收集器
  - JVM Garbage Collectors
related:
  - "[[JVM GC 机制]]"
  - "[[JVM内存体系]]"
doc_id: "394bfc9fe8"
---

# 1. 收集器解决什么问题

垃圾收集器不是“谁更先进谁就一定更好”，而是在三个目标之间取舍：

| 目标 | 含义 | 代价 |
|------|------|------|
| 吞吐量 | 应用线程真正执行业务代码的时间占比高 | 可以接受更长或更集中的停顿 |
| 低停顿 | 单次暂停尽量短 | 需要更多并发线程、屏障和元数据维护 |
| 内存整理 | 回收后减少碎片，降低分配失败概率 | 标记、复制、压缩都需要额外成本 |

理解收集器时，先问三个问题：

1. 它主要管新生代、老年代，还是整个堆？
2. 它是串行、并行，还是和业务线程并发？
3. 它回收后会不会移动对象、整理碎片？

这三个问题能把大多数名字串起来。

# 2. Serial

Serial 的直觉是：**用一个 GC 线程，把事情一次做完**。

在新生代，Serial 使用复制思路：从 GC Roots 出发扫描存活对象，把 Eden 和 From Survivor 里还活着的对象复制到 To Survivor；放不下或年龄足够的对象晋升到老年代；最后清空 Eden 和 From，并交换两个 Survivor 的角色。HotSpot 8 的 `DefNewGeneration::collect` 里能看到 `gen_process_roots`、`evacuate_followers`、`swap_spaces` 这些关键步骤。

老年代对应的 Serial Old 通常是标记-整理：先标记存活对象，再把存活对象向一端压缩，最后清理边界之后的空间。它的优势是实现简单、额外开销低；缺点也直白：GC 期间应用线程会停下来，而且只有一个 GC 线程工作。

适合场景：

| 场景 | 原因 |
|------|------|
| 小堆、客户端程序 | 堆小，单线程 GC 的停顿可控 |
| 单核或资源受限环境 | 多 GC 线程反而会带来调度成本 |
| 学习 GC 基础机制 | 它最接近“复制 + 标记整理”的原始模型 |

不适合高并发服务的大堆场景。因为堆越大，单线程 Stop-The-World 的停顿越难接受。

# 3. Parallel

Parallel /ˈpærəlel/（近似：拍-若-lel）的直觉是：**仍然 Stop-The-World，但让多个 GC 线程一起干活，用停顿换吞吐**。

Parallel Scavenge 负责新生代。它和 Serial 新生代一样，本质还是复制：扫描根、复制存活对象、处理引用、交换 Survivor。区别在于它会把对象复制、根扫描、引用处理等工作交给多个 GC worker 并行执行。HotSpot 8 的 `PSScavenge::invoke_no_policy` 一路会创建 GC task、执行 `execute_and_wait`，回收后更新 survivor、promoted、tenuring threshold 等自适应统计。

Parallel Old 负责老年代，核心是并行标记-整理。它不像 CMS 那样追求和业务线程并发，而是更愿意在 STW 里集中完成标记、计算新位置、移动对象。这样一次停顿可能不短，但整体吞吐稳定，碎片也能被整理。

Parallel 的关键不是“停顿短”，而是“单位时间业务跑得多”。如果系统是批处理、离线任务、报表计算、后台消费，用户不敏感于单次暂停，但希望总执行时间短，Parallel 往往很合适。

常见理解误区：

| 误区 | 正确理解 |
|------|----------|
| Parallel 是低延迟收集器 | 它是吞吐优先，不是低延迟优先 |
| GC 线程越多越好 | 线程太多会抢 CPU，影响业务线程恢复 |
| 只要用了 Parallel 就不会 Full GC 慢 | 老年代并行整理仍然 STW，大堆下停顿可能明显 |

# 4. CMS

CMS 的全名是 Concurrent Mark Sweep，核心目标是：**老年代标记和清理尽量和业务线程并发，减少长时间 STW**。

CMS 主要处理老年代，常见搭配是新生代 ParNew。它的大致流程可以这样记：

```text
初始标记 STW
  |
  v
并发标记
  |
  v
重新标记 STW
  |
  v
并发清理
```

初始标记只标记从 GC Roots 直接可达的对象，时间较短，但需要 STW。并发标记会沿引用链继续追踪，和业务线程一起跑。因为业务线程还在修改引用关系，所以最后需要重新标记，把并发期间发生变化的对象关系补齐。最后 CMS sweep 阶段清理不可达对象，把空闲块放回空闲链表。

CMS 的关键取舍是：**它清理，不压缩**。不移动对象意味着停顿少，也意味着老年代会产生碎片。碎片多到大对象找不到连续空间时，就可能触发 concurrent mode failure，退化成更重的 Full GC/Serial Old 压缩。

面试里讲 CMS，要抓住三件事：

| 重点 | 解释 |
|------|------|
| 降低停顿 | 标记和清理大量工作并发完成 |
| 浮动垃圾 | 并发清理时业务线程还在运行，清理期间新变成垃圾的对象只能留到下次 |
| 内存碎片 | sweep 不移动对象，长期运行后可能找不到连续大块空间 |

CMS 在 JDK 8 服务端很常见，但后续逐渐被 G1 替代。它适合“老年代不要频繁长暂停”的场景，但需要给老年代预留空间，避免并发周期还没完成就被分配打爆。

# 5. 新生代和老年代怎么组合

理解 JDK 8 这一代收集器时，可以先把它们想成“前后两段流水线”：**新生代负责处理大量朝生夕死的小对象，老年代负责处理晋升后活得更久的对象**。所以很多收集器名称不是单独覆盖整个堆，而是只负责其中一代。

先按分代位置拆开看：

| 位置 | 常见收集器 | 核心特点 |
|------|------------|----------|
| 新生代 | Serial / DefNew | 单线程复制，STW |
| 新生代 | ParNew | Serial 新生代的多线程版本，复制，STW |
| 新生代 | Parallel Scavenge | 多线程复制，STW，吞吐优先 |
| 老年代 | Serial Old | 单线程标记-整理，STW |
| 老年代 | CMS | 并发标记清除，降低老年代长停顿，但有碎片 |
| 老年代 | Parallel Old | 多线程标记-整理，STW，吞吐优先 |

组合关系不是随便搭积木，而是由收集器目标和 HotSpot 实现共同约束出来的。HotSpot 8 的 `GCConfiguration::young_collector` 和 `old_collector` 里能看到这个映射：`UseG1GC` 对应 G1New/G1Old；`UseParallelGC` 对应 Parallel Scavenge；`UseConcMarkSweepGC` 对应 ParNew + CMS；否则默认走 DefNew + Serial Old。`Arguments::set_cms_and_parnew_gc_flags` 也能看到一个关键规则：启用 CMS 时，如果没有显式关闭，HotSpot 会倾向于自动打开 `UseParNewGC`。

常见组合可以这样记：

| 启动参数/选择 | 新生代 | 老年代 | 适合目标 |
|---------------|--------|--------|----------|
| `-XX:+UseSerialGC` | Serial / DefNew | Serial Old | 小堆、单核、简单程序 |
| `-XX:+UseParNewGC` | ParNew | Serial Old | 历史组合，JDK 8 中已被提示不推荐单独使用 |
| `-XX:+UseConcMarkSweepGC` | 通常 ParNew | CMS | JDK 8 低停顿服务端 |
| `-XX:+UseParallelGC` | Parallel Scavenge | JDK 8 默认通常会打开 Parallel Old | 吞吐优先 |
| `-XX:+UseParallelOldGC` | Parallel Scavenge | Parallel Old | 吞吐优先，老年代也并行整理 |
| `-XX:+UseG1GC` | G1 年轻代 Region | G1 老年代 Region | 可预测停顿，Region 化回收 |

有两个容易混淆的点：

| 易混点 | 正确理解 |
|--------|----------|
| ParNew 和 Parallel Scavenge 都是新生代并行复制 | ParNew 主要服务于 CMS 组合；Parallel Scavenge 属于吞吐优先的 Parallel 系列，常和 Parallel Old 搭配 |
| CMS 是老年代收集器，不等于整堆都用 CMS | 新生代通常仍由 ParNew 做 STW 复制；CMS 主要负责老年代的并发标记清除 |

从面试表达上，可以用一句话收束：

> JDK 8 里传统分代收集器要按“新生代 + 老年代”组合记：Serial + Serial Old 追求简单，ParNew + CMS 追求老年代低停顿，Parallel Scavenge + Parallel Old 追求吞吐；G1 开始虽然仍有年轻代/老年代逻辑，但物理上是 Region 化的统一收集器，不再像 CMS 那样记成两个独立收集器的组合。

# 6. G1

G1 的直觉是：**不再死守新生代/老年代连续分区，而是把堆切成很多 Region，每次优先回收收益高的 Region**。

传统分代收集器通常按连续空间划分新生代和老年代。G1 仍然有年轻代、老年代的逻辑概念，但物理上是一组 Region。一个 Region 可以是 Eden、Survivor、Old，也可以是 Humongous。这样 G1 可以用 Region 作为回收单位，按预估收益选择 collection set。

G1 的年轻代回收仍然是 STW evacuation pause：选择一批年轻 Region，把存活对象复制到新的 Survivor 或 Old Region，然后释放整个旧 Region。HotSpot 8 的 `G1CollectedHeap::do_collection_pause_at_safepoint` 里能看到选择 collection set、`evacuate_collection_set`、记录 pause 结束统计等动作。

当老年代占用到一定程度，G1 会启动并发标记。并发标记完成后，G1 知道哪些 Old Region 垃圾比例高，于是后续可以做 mixed GC：一次暂停里既回收年轻 Region，也夹带一部分收益高的老年代 Region。

G1 的核心卖点不是“完全无停顿”，而是**可预测停顿**。它会根据 `MaxGCPauseMillis` 这类目标估算本次能放进多少 Region，但这个目标不是硬保证。如果对象复制太慢、Remembered Set 太大、Humongous 对象太多，停顿仍然可能超标。

常见问题要这样解释：

| 问题                   | 解释                                                 |
| -------------------- | -------------------------------------------------- |
| 为什么需要 Remembered Set | Region 之间会互相引用，回收某个 Region 时不能扫描全堆，需要记录跨 Region 引用 |
| mixed GC 是什么         | 年轻代回收时顺便回收部分老年代 Region                             |
| Humongous 对象为什么危险    | 大对象跨多个 Region，分配和回收都更特殊，可能增加碎片和 Full GC 风险         |
| G1 会不会 Full GC       | 会。evacuation 失败、空间不足等情况仍可能触发 Full GC               |

JDK 9 之后 G1 成为默认收集器。面试如果问“为什么从 CMS 到 G1”，核心回答是：CMS 降低了老年代停顿，但碎片和退化风险明显；G1 通过 Region、复制整理和收益优先回收，在大堆下更容易做停顿控制。

# 7. ZGC

ZGC 的目标更激进：**让标记、转移、引用更新尽量并发，把 STW 压到极短**。

ZGC 不靠长时间 STW 来搬对象。它使用彩色指针和读屏障，让应用线程访问对象引用时能够发现引用状态，并在必要时完成重映射或协助转移。主线 HotSpot 的 ZGC 源码里能看到 `ZMark`、`ZRelocate`、`ZBarrier` 这些核心模块：标记对象、选择 relocation set、转移对象，并通过屏障让引用逐步变成正确状态。

可以把 ZGC 理解成三步：

```text
并发标记：找出活对象
  |
  v
并发转移：把部分对象搬到新位置
  |
  v
并发重映射：让引用逐步指向新位置
```

它的停顿通常主要出现在很短的根处理、阶段切换等位置，而不是搬完整个堆。代价是实现复杂，需要读屏障、元数据和更多并发线程参与；同时，业务线程和 GC 线程并发运行时会争用 CPU。

适合场景：

| 场景 | 原因 |
|------|------|
| 大堆低延迟服务 | 堆很大时仍希望暂停保持在毫秒级 |
| 对尾延迟敏感 | 单次长暂停比平均吞吐更危险 |
| JDK 17+ 或更新版本 | ZGC 在新版本里成熟度和能力更好 |

ZGC 不适合只看吞吐的批处理场景。它为了低延迟付出了屏障和并发维护成本，吞吐不一定比 Parallel 更好。

# 8. Shenandoah

Shenandoah /ˌʃɛnənˈdoʊə/（近似：谢-nən-豆-ə）的目标和 ZGC 类似：**把对象移动也做成并发，减少堆大小对停顿时间的影响**。

传统复制或整理收集器搬对象时，应用线程通常要停下来，因为引用不能一边变一边被业务访问。Shenandoah 的做法是引入转发指针和屏障，让业务线程在访问对象时能看到对象是否已经被转移，并拿到新地址。主线 HotSpot 的 Shenandoah 源码里能看到 `ShenandoahConcurrentGC` 的 init mark、concurrent mark、final mark、evacuate、update refs 等阶段，以及 `ShenandoahBarrierSet` 处理并发标记和转移期间的引用访问。

它的大致流程可以这样记：

```text
初始标记 STW
  |
  v
并发标记
  |
  v
最终标记 STW
  |
  v
并发转移
  |
  v
并发更新引用
```

Shenandoah 和 ZGC 都追求低停顿，但实现风格不同。粗略说，ZGC 更强调彩色指针和读屏障体系；Shenandoah 更强调 Brooks pointer/转发指针思路和读写屏障协作。对面试来说，不需要把每个屏障细节背下来，重点是能讲出：它们都把“对象移动”从长 STW 中拆出来，用屏障保证并发移动期间引用仍然正确。

需要注意的退化路径：

| 情况 | 结果 |
|------|------|
| 并发回收来不及 | 可能进入 Degenerated GC，尽量在 STW 中完成剩余并发周期 |
| 仍然无法完成 | 可能退化到 Full GC |
| CPU 被 GC 线程抢占 | 暂停短了，但业务吞吐可能下降 |

# 9. 怎么选

把选择收集器的问题翻译成业务目标，会清楚很多：

| 业务目标 | 优先考虑 | 理由 |
|----------|----------|------|
| 小堆、简单程序 | Serial | 简单、额外开销低 |
| 批处理、后台任务、吞吐优先 | Parallel | STW 但并行，整体完成时间好 |
| JDK 8 低停顿老服务 | CMS | 老年代大部分工作并发完成，但要接受碎片风险 |
| JDK 9+ 通用服务端 | G1 | 默认选择，兼顾吞吐和停顿目标 |
| 大堆、尾延迟敏感 | ZGC / Shenandoah | 并发标记和并发移动，降低长暂停 |

一句话总结：

> Serial 追求简单，Parallel 追求吞吐，CMS 追求老年代低停顿，G1 追求可预测停顿，ZGC 和 Shenandoah 追求大堆下的极低停顿。

# 10. 复习自测

## 10.1. CMS 为什么会有碎片

因为 CMS 的老年代回收主要是标记-清除，不移动存活对象。不可达对象被清掉后会留下大小不一的空闲块，长期运行后可能没有足够连续空间容纳大对象。

## 10.2. G1 为什么比 CMS 更适合大堆停顿控制

G1 把堆拆成 Region，并按回收收益选择 collection set。它可以在一次暂停里只处理一部分 Region，而不是一次性处理整个老年代；同时 evacuation 会整理空间，碎片风险比 CMS 低。

## 10.3. ZGC 和 Shenandoah 为什么能低停顿

它们把标记、对象移动、引用更新的大部分工作做成并发，并用屏障保证业务线程访问引用时仍然能拿到正确对象。停顿主要集中在根处理和阶段切换，而不是整堆搬迁。
