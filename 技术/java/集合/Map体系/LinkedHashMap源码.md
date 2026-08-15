---
title: LinkedHashMap源码
tags:
  - Java
  - 集合
  - LinkedHashMap
  - 源码
related:
  - "[[HashMap源码]]"
  - "[[Java集合源码体系]]"
doc_id: "a5656c67af"
---

# 1. 直觉

`HashMap` 解决的是“能不能快点找到 key”的问题，`LinkedHashMap` 解决的是另一个问题：**既要像 HashMap 一样按 key 快速查找，又要让遍历顺序稳定可控**。

这里的“顺序”不是指 key 的大小排序，而是指遍历 `keySet()`、`values()`、`entrySet()` 时，元素按照什么规则一个个出来。

`HashMap` 不承诺这个规则。你放入 `A、B、C`，遍历时未必就是 `A、B、C`。`LinkedHashMap` 补上的能力就是：**遍历顺序由一条全局双向链表控制**。

但这条链表有两种维护方式：

1. **插入顺序**：谁先第一次插入，谁就在前面。
2. **访问顺序**：谁最近被访问，谁就被挪到后面。

先把这两个顺序理解清楚，再看源码里的 `head`、`tail`、`before`、`after`，才不会觉得它们只是多出来的几个字段。

# 2. 两种顺序

## 2.1. 插入顺序

`LinkedHashMap` 默认使用插入顺序：

```java
Map<String, Integer> map = new LinkedHashMap<>();

map.put("A", 1);
map.put("B", 2);
map.put("C", 3);
```

此时遍历顺序是：

```text
A, B, C
```

如果之后访问 `A`：

```java
map.get("A");
```

遍历顺序仍然是：

```text
A, B, C
```

因为插入顺序只关心“第一次插入的先后”，不关心后来有没有被读取。

如果再次写入已有 key：

```java
map.put("A", 10);
```

遍历顺序还是：

```text
A, B, C
```

因为这次 `put` 只是覆盖旧 value，不是删除旧节点后重新插入新节点。

所以插入顺序可以记成一句话：

> 第一次 `put` 决定位置，后续 `get` 和覆盖 value 不改变位置。

它适合需要稳定输出顺序的场景，比如配置项解析、接口字段按原始顺序返回、日志中保持事件进入顺序等。

## 2.2. 访问顺序

访问顺序需要构造时显式开启：

```java
Map<String, Integer> map =
    new LinkedHashMap<>(16, 0.75f, true);
```

第三个参数 `true` 就是 `accessOrder = true`。

先插入三个元素：

```java
map.put("A", 1);
map.put("B", 2);
map.put("C", 3);
```

初始遍历顺序仍然是：

```text
A, B, C
```

接着访问 `A`：

```java
map.get("A");
```

`A` 会被移动到链表尾部，顺序变成：

```text
B, C, A
```

再访问 `B`：

```java
map.get("B");
```

顺序变成：

```text
C, A, B
```

访问顺序可以记成一句话：

> 每次访问一个已存在节点，就把它移动到最后；越靠前，表示越久没被访问。

这就是 LRU 的基础。LRU 要淘汰的是 **Least Recently Used**，也就是最久未使用的元素。访问顺序模式下，链表头 `head` 正好就是最久未访问的节点。

## 2.3. 两种顺序的本质区别

同样一段代码，默认插入顺序和访问顺序的结果不同：

```java
map.put("A", 1);
map.put("B", 2);
map.put("C", 3);
map.get("A");
```

| 模式 | 构造方式 | 最终遍历顺序 | 原因 |
|---|---|---|---|
| 插入顺序 | `new LinkedHashMap<>()` | `A, B, C` | `get` 不影响顺序 |
| 访问顺序 | `new LinkedHashMap<>(16, 0.75f, true)` | `B, C, A` | `A` 被访问后移动到尾部 |

所以后面看源码时，要始终带着这个问题：

> `LinkedHashMap` 是怎么让同一批节点既能按 hash 快速查找，又能按插入/访问顺序遍历的？

答案就是：同一个节点同时挂在两套结构里。

# 3. 核心结构

理解 `LinkedHashMap` 时，不要把它想成一套新的 Map 实现。它更像是在 `HashMap` 的每个节点上多挂了两根线：

1. `next`：仍然属于 `HashMap` 桶内链表，用来处理 hash 冲突。
2. `before` / `after`：属于 `LinkedHashMap` 的全局双向链表，用来维护遍历顺序。

也就是说，同一个节点同时活在两个结构里：

```text
HashMap 桶数组：
table[i] -> node1 -> node2 -> node3

LinkedHashMap 全局链表：
head <-> entryA <-> entryB <-> entryC <-> tail
```

`HashMap` 只保证查找效率，不保证遍历顺序；`LinkedHashMap` 则在这个基础上额外保证：

- 默认按**插入顺序**遍历。
- 开启 `accessOrder` 后，按**访问顺序**遍历。
- 链表头 `head` 是最老节点，链表尾 `tail` 是最新节点。

## 3.1. 节点多了双向链表指针

`HashMap.Node` 的核心字段是：

```java
final int hash;
final K key;
V value;
Node<K,V> next;
```

`LinkedHashMap.Entry` 继承自 `HashMap.Node`，只额外增加了两个字段：

```java
static class Entry<K,V> extends HashMap.Node<K,V> {
    Entry<K,V> before, after;
    Entry(int hash, K key, V value, Node<K,V> next) {
        super(hash, key, value, next);
    }
}
```

这两个字段不是为了查找 key，而是为了遍历顺序。查找仍然走 `HashMap` 那套逻辑：算 hash、定位桶、在桶内比较 key。

所以二者最核心的区别可以压缩成一句话：

> `HashMap` 的节点只知道“同桶里的下一个节点”；`LinkedHashMap` 的节点还知道“全局顺序里的前一个和后一个节点”。

## 3.2. 多了 head、tail 和 accessOrder

`LinkedHashMap` 自己维护三个关键字段：

```java
transient LinkedHashMap.Entry<K,V> head;
transient LinkedHashMap.Entry<K,V> tail;
final boolean accessOrder;
```

| 字段            | 含义                           |
| ------------- | ---------------------------- |
| `head`        | 双向链表头，表示最老节点                 |
| `tail`        | 双向链表尾，表示最新节点                 |
| `accessOrder` | `false` 表示插入顺序，`true` 表示访问顺序 |
这里的“老”和“新”要看模式：

| 模式   | head 表示  | tail 表示 |
| ---- | -------- | ------- |
| 插入顺序 | 最早插入的节点  | 最晚插入的节点 |
| 访问顺序 | 最久未访问的节点 | 最近访问的节点 |

这就是 `LinkedHashMap` 可以做简易 LRU 的原因：访问顺序模式下，链表头天然就是最久未使用的元素。

# 4. 基于 HashMap 的顺序维护

`LinkedHashMap` 不是重新实现 `put`、扩容、树化、查找冲突处理，而是继承 `HashMap`，复用它的大部分流程。

`HashMap` 在内部预留了几个包级钩子方法：

```java
Node<K,V> newNode(int hash, K key, V value, Node<K,V> next) {
    return new Node<>(hash, key, value, next);
}

void afterNodeAccess(Node<K,V> p) { }
void afterNodeInsertion(boolean evict) { }
void afterNodeRemoval(Node<K,V> p) { }
```

这些方法在 `HashMap` 里默认什么都不做，但 `LinkedHashMap` 会覆写它们：

| 钩子                   | HashMap 触发位置 | LinkedHashMap 的作用    |
| -------------------- | ------------ | -------------------- |
| `newNode`            | 新增普通节点时      | 创建 `Entry`，并挂到全局链表尾部 |
| `newTreeNode`        | 桶树化新增树节点时    | 创建树节点，并挂到全局链表尾部      |
| `afterNodeAccess`    | 命中已有节点后      | 访问顺序模式下，把节点移到尾部      |
| `afterNodeInsertion` | 新增节点后        | 判断是否删除最老节点           |
| `afterNodeRemoval`   | 删除节点后        | 从全局链表中摘掉节点           |

这套设计很关键：**HashMap 负责哈希表语义，LinkedHashMap 只补充顺序语义**。

## 4.1. 插入时：创建节点并追加到链表尾部

先看 `HashMap.putVal` 里的两个关键位置：

```java
if ((p = tab[i = (n - 1) & hash]) == null)
    tab[i] = newNode(hash, key, value, null);
```

```java
afterNodeInsertion(evict);
```

在 `HashMap` 中，`newNode` 只是创建普通节点；在 `LinkedHashMap` 中，`newNode` 会创建 `LinkedHashMap.Entry`，然后把它挂到链表尾部：

```java
Node<K,V> newNode(int hash, K key, V value, Node<K,V> e) {
    LinkedHashMap.Entry<K,V> p =
        new LinkedHashMap.Entry<K,V>(hash, key, value, e);
    linkNodeLast(p);
    return p;
}
```

`linkNodeLast` 的逻辑很直接：新节点永远追加到 `tail` 后面。

```java
private void linkNodeLast(LinkedHashMap.Entry<K,V> p) {
    LinkedHashMap.Entry<K,V> last = tail;
    tail = p;
    if (last == null)
        head = p;
    else {
        p.before = last;
        last.after = p;
    }
}
```

因此，默认插入顺序模式下：

```java
map.put("A", 1);
map.put("B", 2);
map.put("C", 3);
```

链表顺序就是：

```text
head -> A -> B -> C -> tail
```

遍历 `entrySet()`、`keySet()`、`values()` 时，都沿着这条链表走，而不是按 `HashMap.table` 的桶下标顺序走。

### 4.1.1. 覆盖旧 value 不改变插入顺序

如果 key 已经存在，`HashMap.putVal` 找到旧节点后只是覆盖 value：

```java
if (e != null) {
    V oldValue = e.value;
    if (!onlyIfAbsent || oldValue == null)
        e.value = value;
    afterNodeAccess(e);
    return oldValue;
}
```

在默认 `accessOrder = false` 时，`afterNodeAccess` 不会移动节点。所以覆盖旧 value 不会让这个 key 变成“最新插入”。

例如：

```java
LinkedHashMap<String, Integer> map = new LinkedHashMap<>();
map.put("A", 1);
map.put("B", 2);
map.put("A", 10);
```

遍历顺序仍然是：

```text
A, B
```

这是它和“重新插入一次”的直觉容易冲突的地方：**put 已存在 key 是覆盖，不是删除后再新增**。

## 4.2. 访问时：命中节点移动到尾部

`HashMap.get` 找到节点后直接返回 value；`LinkedHashMap.get` 在访问顺序模式下会额外移动节点：

```java
public V get(Object key) {
    Node<K,V> e;
    if ((e = getNode(hash(key), key)) == null)
        return null;
    if (accessOrder)
        afterNodeAccess(e);
    return e.value;
}
```

`afterNodeAccess` 的作用是：如果当前节点不是尾节点，就把它从原位置摘下来，再追加到尾部。

```java
void afterNodeAccess(Node<K,V> e) {
    LinkedHashMap.Entry<K,V> last;
    if (accessOrder && (last = tail) != e) {
        LinkedHashMap.Entry<K,V> p =
            (LinkedHashMap.Entry<K,V>)e, b = p.before, a = p.after;
        p.after = null;
        if (b == null)
            head = a;
        else
            b.after = a;
        if (a != null)
            a.before = b;
        else
            last = b;
        if (last == null)
            head = p;
        else {
            p.before = last;
            last.after = p;
        }
        tail = p;
        ++modCount;
    }
}
```

例如开启访问顺序：

```java
LinkedHashMap<String, Integer> map =
    new LinkedHashMap<>(16, 0.75f, true);

map.put("A", 1);
map.put("B", 2);
map.put("C", 3);
map.get("A");
```

顺序会从：

```text
A, B, C
```

变成：

```text
B, C, A
```

这就是 `LinkedHashMap` 和 `HashMap` 在读取行为上的重要区别：**HashMap 的 get 不改变结构；access-order LinkedHashMap 的 get 会改变链表结构**。

源码里 `afterNodeAccess` 会执行 `++modCount`，所以在访问顺序模式下，`get` 命中非尾节点也可能触发 fail-fast。

## 4.3. 删除与扩容

### 4.3.1. 删除要同时摘两条链

删除节点时，`HashMap` 本来只需要处理桶内链表或红黑树结构。`LinkedHashMap` 还要把节点从全局双向链表中摘掉：

```java
void afterNodeRemoval(Node<K,V> e) {
    LinkedHashMap.Entry<K,V> p =
        (LinkedHashMap.Entry<K,V>)e, b = p.before, a = p.after;
    p.before = p.after = null;
    if (b == null)
        head = a;
    else
        b.after = a;
    if (a == null)
        tail = b;
    else
        a.before = b;
}
```

因此删除一个节点要维护两层关系：

| 结构 | 指针 |
|---|---|
| 桶内冲突链表 | `next` |
| 全局遍历链表 | `before` / `after` |

这也是理解 LinkedHashMap 源码时最容易混的点：`next` 和 `after` 都像“下一个”，但语义完全不同。

### 4.3.2. 扩容不破坏遍历顺序

`HashMap` 扩容会重新分配桶位置，但节点对象本身仍然带着 `before` / `after`。所以桶数组变了，不代表全局链表顺序要变。

即使某个节点从旧桶 `j` 迁移到新桶 `j + oldCap`，它在 `LinkedHashMap` 的遍历链表里仍然保持原来的前后关系。

简单说：

- `HashMap.table` 决定查找路径。
- `LinkedHashMap.head -> after -> ...` 决定遍历路径。
- 扩容影响前者，不应该影响后者。

# 5. 应用：LRU 怎么实现

`LinkedHashMap` 的 LRU 思路非常朴素：

1. 构造时开启访问顺序：`accessOrder = true`。
2. 每次访问命中后，把节点移动到尾部。
3. 每次插入后，看头节点是否应该淘汰。

插入后的淘汰钩子是 `afterNodeInsertion`：

```java
void afterNodeInsertion(boolean evict) {
    LinkedHashMap.Entry<K,V> first;
    if (evict && (first = head) != null && removeEldestEntry(first)) {
        K key = first.key;
        removeNode(hash(key), key, null, false, true);
    }
}
```

`evict` 的含义是：**本次插入是否允许触发淘汰检查**，而不是“当前已经淘汰了节点”。

- 普通 `put` 新增节点时传入 `true`：插入完成后，可以调用 `removeEldestEntry(head)` 判断是否超出容量。
- 构造、反序列化等批量恢复数据时传入 `false`：只恢复已有数据，不应该在恢复过程中因为淘汰策略删掉节点。

只有 `evict` 为 `true`、链表非空，且 `removeEldestEntry(first)` 返回 `true` 时，才会删除 `head`。在插入顺序模式下它是最早插入的节点；在访问顺序模式下它是最久未访问的节点。

默认的 `removeEldestEntry` 永远返回 `false`：

```java
protected boolean removeEldestEntry(Map.Entry<K,V> eldest) {
    return false;
}
```

所以要实现固定容量 LRU，通常写成：

```java
class LruCache<K, V> extends LinkedHashMap<K, V> {
    private final int capacity;

    LruCache(int capacity) {
        super(capacity, 0.75f, true);
        this.capacity = capacity;
    }

    @Override
    protected boolean removeEldestEntry(Map.Entry<K, V> eldest) {
        return size() > capacity;
    }
}
```

访问顺序模式下：

```java
cache.put("A", 1);
cache.put("B", 2);
cache.put("C", 3);
cache.get("A");
cache.put("D", 4);
```

如果容量是 3，`B` 会被淘汰，因为访问 `A` 后顺序变成：

```text
B, C, A
```

再插入 `D` 后：

```text
B, C, A, D
```

头节点 `B` 就是最久未访问节点。

## 5.1. LRU 的边界

`LinkedHashMap` 能做的是“轻量本地 LRU”，不是完整缓存系统。

它的边界主要有几个：

| 边界 | 说明 |
|---|---|
| 线程安全 | 默认不是线程安全的，多线程要外部同步或换并发缓存 |
| 淘汰时机 | `removeEldestEntry` 只在插入新节点后触发 |
| 淘汰维度 | 默认只能按 entry 数量控制，不支持权重、成本、过期时间 |
| 缓存能力 | 没有刷新、统计、异步加载、过期清理等能力 |

所以面试中可以说：`LinkedHashMap` 适合实现简单 LRU；生产级本地缓存通常优先考虑 Caffeine。

# 6. 常见追问

## 6.1. LinkedHashMap 和 HashMap 怎么选

如果只看 key-value 查找，二者底层复杂度非常接近：

| 对比点 | HashMap | LinkedHashMap |
|---|---|---|
| 查找方式 | hash 定位桶，再桶内查找 | 复用 HashMap 查找方式 |
| 节点结构 | `hash/key/value/next` | 多了 `before/after` |
| 遍历顺序 | 不保证稳定顺序 | 保证插入顺序或访问顺序 |
| 内存开销 | 更低 | 每个节点多两个引用 |
| 访问副作用 | `get` 不改变结构 | 访问顺序模式下 `get` 会移动节点 |
| LRU 支持 | 不直接支持 | 可通过 `accessOrder + removeEldestEntry` 实现 |

选择时可以这样判断：

- 只需要普通映射关系，且不关心遍历顺序：用 `HashMap`。
- 需要按插入顺序输出，例如配置项、解析结果、稳定序列化：用默认 `LinkedHashMap`。
- 需要简单 LRU，本地小容量缓存：用 `accessOrder = true` 的 `LinkedHashMap`。
- 需要高并发、过期、权重、命中率统计、异步加载：不要只靠 `LinkedHashMap`，优先用专业缓存库。

## 6.2. LinkedHashMap 为什么能保持插入顺序

因为每次新增节点时，它不只把节点放进 `HashMap.table`，还会通过 `linkNodeLast` 把节点追加到全局双向链表尾部。

遍历时走的是 `head -> after -> after`，不是桶数组下标顺序，所以即使 hash 冲突、扩容迁移，也不会打乱插入顺序。

## 6.3. LinkedHashMap 的 put 已存在 key 会改变顺序吗

默认插入顺序模式下不会。因为已有 key 只是覆盖 value，不会重新创建节点，也不会重新追加到链表尾部。

如果是访问顺序模式，`put` 命中已有 key 后会走 `afterNodeAccess(e)`，因此可能把该节点移动到尾部。

## 6.4. accessOrder=true 时哪些操作算访问

JDK 注释里明确提到，`get`、`getOrDefault`、`put`、`putIfAbsent`、`compute`、`computeIfAbsent`、`computeIfPresent`、`merge` 等操作会在相关 entry 存在或插入成功时产生访问效果。

但集合视图上的操作不是简单等价的“访问”。例如遍历 `entrySet()` 本身不是把每个元素都移动到尾部。

## 6.5. LinkedHashMap 的 get 为什么可能导致 ConcurrentModificationException

在插入顺序模式下，`get` 不改变链表结构。

但在访问顺序模式下，`get` 命中非尾节点会把节点移动到尾部，并执行 `++modCount`。如果此时有迭代器正在遍历，它会发现 `modCount` 变化，从而触发 fail-fast。

## 6.6. LinkedHashMap 和 TreeMap 的有序有什么区别

`LinkedHashMap` 的顺序来自链表，维护的是插入顺序或访问顺序；`TreeMap` 的顺序来自红黑树，维护的是 key 的排序顺序。

所以：

- 想保留放入顺序，用 `LinkedHashMap`。
- 想按最近访问调整顺序，用 `LinkedHashMap`。
- 想按 key 的大小、字典序或自定义比较器排序，用 `TreeMap`。

# 7. 小结

`LinkedHashMap` 的重点不在于重新理解一遍 `HashMap`，而在于看清它补上的那层顺序结构：

1. 查找、扩容、冲突处理主要复用 `HashMap`。
2. 节点比 `HashMap.Node` 多了 `before` / `after`。
3. `head` 和 `tail` 串起一条全局双向链表。
4. 插入顺序模式下，新增节点追加到尾部，覆盖旧 value 不改变顺序。
5. 访问顺序模式下，命中节点会移动到尾部，头节点就是最久未访问节点。
6. `removeEldestEntry` 让它可以实现简单 LRU，但它不是完整缓存框架。
