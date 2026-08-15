---
title: Java集合源码体系
tags:
  - Java
  - 集合
  - 源码
  - 面试
doc_id: "17581d7568"
---

# 1. 技术大图

Java 集合不是一组零散容器，而是一套围绕 **存储结构、访问复杂度、有序性、并发语义** 做取舍的工具箱。

学习集合源码时，最容易走偏的方式是逐个背 API：`ArrayList` 有什么方法、`HashMap` 有什么参数、`TreeMap` 是红黑树。真正面试和工程里更重要的是：**给定一个业务访问模式，你能不能选对容器，并解释这个容器为什么在源码层面适合。**

可以先用一张图建立全局感：

```mermaid
graph TD
    Collection["Collection: 单值容器"] --> List["List: 有序、可重复"]
    Collection --> Set["Set: 不重复"]
    Collection --> Queue["Queue/Deque: 队列与双端队列"]

    Map["Map: key-value 容器"] --> HashMap["HashMap: 哈希表"]
    Map --> LinkedHashMap["LinkedHashMap: 哈希表 + 双向链表"]
    Map --> TreeMap["TreeMap: 红黑树"]
    Map --> ConcurrentHashMap["ConcurrentHashMap: 并发哈希表"]

    List --> ArrayList["ArrayList: 动态数组"]
    List --> LinkedList["LinkedList: 双向链表"]
    Set --> HashSet["HashSet: 基于 HashMap"]
    Set --> TreeSet["TreeSet: 基于 TreeMap"]
    Queue --> BlockingQueue["BlockingQueue: 生产消费"]
```

这张图背后的核心问题只有几个：

| 问题 | 代表容器 | 源码抓手 |
|---|---|---|
| 随机读多，尾部追加多 | `ArrayList` | `Object[] elementData`、扩容、数组搬移 |
| 头尾插删多，随机读少 | `LinkedList` | `first/last`、双向节点、按 index 折半遍历 |
| key 快速定位 | `HashMap` | 哈希扰动、数组下标、链表、红黑树、扩容 |
| 保持插入顺序或访问顺序 | `LinkedHashMap` | `HashMap` 节点扩展、双向链表、`accessOrder` |
| 范围查询和排序 | `TreeMap` | 红黑树、比较器、前驱后继 |
| 并发读写 | `ConcurrentHashMap` | `volatile table`、CAS、桶级 synchronized、协助扩容 |
| 生产消费与背压 | `BlockingQueue` | 有界队列、条件等待、线程池工作队列 |

# 2. 学习主线

集合源码可以按五层递进学习。

第一层是 **接口语义**：`List` 关注位置，`Set` 关注唯一性，`Map` 关注 key 到 value 的映射，`Queue` 关注进出顺序。接口语义决定了调用者能依赖什么，也决定了实现类必须付出什么成本。

第二层是 **底层结构**：数组、链表、哈希表、红黑树、队列。集合源码的复杂度，基本都来自这些结构在插入、删除、查找、扩容时的代价差异。

第三层是 **动态变化**：数组扩容、哈希表 resize、链表转红黑树、红黑树旋转、迭代时结构修改。面试追问通常不会停在"底层是什么"，而会问"数据变多以后会怎样"。

第四层是 **并发语义**：普通集合大多不是线程安全的；并发集合要说明它保护的是哪个临界区、读是否加锁、扩容时其他线程如何协作、迭代是否强一致。

第五层是 **工程选型**：业务更关心的是 QPS、延迟、内存、顺序、并发、范围查询、缓存淘汰，而不是某个类的孤立特征。

# 3. 子知识点入口

当前目录按技术路线拆成四组：

| 路线 | 目录 | 重点 |
|---|---|---|
| List 体系 | `技术/java/集合/List体系/` | 数组、链表、按下标访问、扩容和 fail-fast |
| Map 体系 | `技术/java/集合/Map体系/` | 哈希表、有序 Map、排序 Map、缓存淘汰 |
| Set 体系 | `技术/java/集合/Set体系/` | 唯一性语义，以及 Set 对 Map 的复用 |
| 并发容器 | `技术/java/集合/并发容器/` | 并发哈希表、阻塞队列、生产消费和线程池 |

学习时建议按下面入口推进：

1. [[List体系源码]]：先从 `ArrayList` 和 `LinkedList` 理解数组与链表的取舍。
2. [[HashMap源码]]：进入集合源码里最重要的哈希表主线，重点看哈希定位、扩容、树化和常见误解。
3. [[LinkedHashMap源码]]：在 `HashMap` 基础上理解插入顺序、访问顺序和 LRU。
4. [[TreeMap源码]]：补上排序 Map、范围查询和红黑树维护成本。
5. [[Set体系源码]]：理解 Set 为什么不是另一套独立结构，而是复用 Map。
6. [[ConcurrentHashMap源码]]：理解 JDK 8 并发哈希表的读写、扩容和计数。
7. [[阻塞队列原理与选型]]：把有界队列、条件等待、背压和线程池工作队列放到生产消费场景里理解。
8. [[CopyOnWriteArrayList原理]]：理解写时复制、快照迭代和读多写少场景的取舍。
9. [[ConcurrentSkipListMap原理]]：理解有序并发 Map、范围查询和跳表结构。
10. [[无锁并发队列原理]]：理解基于 CAS 的入队、出队和并发推进。
11. [[并发Set的实现与选型]]：按有序性、读写比例和一致性要求选择并发 Set。

# 4. 面试里的回答层次

如果面试官问"说一下 HashMap"，不要直接从 `put` 源码开始背。更稳的回答层次是：

1. 它解决什么问题：用 key 快速定位 value，平均 O(1) 查找。
2. 它用什么结构：数组 + 链表 + 红黑树。
3. 写入路径怎么走：计算 hash，定位桶，空桶直接放，非空桶比较 key，链表尾插或树节点插入。
4. 数据变多怎么办：超过阈值扩容，容量翻倍，节点按旧容量 bit 拆成低位链和高位链。
5. 冲突严重怎么办：链表长度达到阈值且数组容量足够时树化。
6. 工程上怎么用：设置合理初始容量，避免可变对象做 key，普通 `HashMap` 不用于并发写。

其他集合也可以套类似结构：**语义 -> 数据结构 -> 关键流程 -> 复杂度 -> 并发/有序性 -> 工程坑**。

# 5. 源码阅读顺序

建议按下面顺序读源码，阻力最小：

1. `ArrayList`：先建立动态数组、扩容、fail-fast 的感觉。
2. `HashMap`：进入哈希表主线。
3. `LinkedHashMap`：看它如何复用 `HashMap` 的钩子方法维护链表。
4. `HashSet`：理解 Set 对 Map 的复用。
5. `TreeMap`：补上有序结构和红黑树。
6. `ConcurrentHashMap`：在 HashMap 基础上理解并发控制。
7. `BlockingQueue`：回到工程场景，连接线程池和异步任务。

# 6. 选型速查

| 场景 | 优先选择 | 不建议 |
|---|---|---|
| 大量按下标读取 | `ArrayList` | `LinkedList` |
| 频繁头尾队列操作 | `ArrayDeque` / `LinkedList` | `ArrayList` 头部插删 |
| key-value 缓存，无并发写 | `HashMap` | `TreeMap` |
| 需要遍历顺序稳定 | `LinkedHashMap` | 普通 `HashMap` |
| 需要范围查询、排序 | `TreeMap` | `HashMap` 后再排序 |
| 多线程共享读写 Map | `ConcurrentHashMap` | `Collections.synchronizedMap` 作为默认方案 |
| 线程池任务缓冲 | 有界 `BlockingQueue` | 无界队列 |
| 读多写少的监听器列表 | `CopyOnWriteArrayList` | 写频繁场景 |

# 7. 自测问题

1. 为什么 `HashMap` 扩容时容量必须保持 2 的幂？
2. 为什么链表长度达到 8 不一定马上树化？
3. 为什么 `LinkedHashMap` 能用很少代码实现 LRU？
4. 为什么 `ConcurrentHashMap` 的读通常不需要加锁？
5. 为什么生产环境线程池不推荐无界队列？
