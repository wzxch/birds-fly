---
title: HashMap源码
tags:
  - Java
  - 集合
  - HashMap
  - 源码
related:
  - "[[Java集合源码体系]]"
  - "[[LinkedHashMap源码]]"
  - "[[Set体系源码]]"
  - "[[ConcurrentHashMap源码]]"
doc_id: "d03d5da4f7"
---

# 1. 直觉

`HashMap` 本质上是在做一件事：**把 key 映射到数组下标，再在这个下标对应的小集合里找到真正的 key**。

所以它不是“一个神奇的 O(1) 容器”，而是三层机制叠加出来的结果：

1. **数组**：用 hash 快速定位桶，避免全量扫描。
2. **链表**：多个 key 落到同一个桶时，顺着 `next` 查找。
3. **红黑树**：同一个桶冲突太多时，把线性查找降级风险控制在 `O(log n)`。

面试里问 `HashMap`，其实多数问题都围绕一个核心展开：**它如何在性能、空间、冲突处理和工程复杂度之间做取舍**。

# 2. 核心结构

JDK 8 的 `HashMap` 里，每个普通节点是 `Node`：

```java
static class Node<K,V> implements Map.Entry<K,V> {
    final int hash;
    final K key;
    V value;
    Node<K,V> next;
}
```

这几个字段决定了 `HashMap` 的基本行为：

| 字段 | 含义 | 面试关注点 |
|---|---|---|
| `hash` | key 扰动后的 hash 值 | 避免每次查找都重新计算用户 `hashCode()` |
| `key` | 映射 key | `final`，但 key 对象自身仍可能可变 |
| `value` | 映射 value | 覆盖 value 不算结构变化 |
| `next` | 同桶链表指针 | JDK 8 链表插入是尾插 |

除了节点本身，还有几个核心字段：

```java
transient Node<K,V>[] table;
transient int size;
transient int modCount;
int threshold;
final float loadFactor;
```

理解这几个字段，就能解释大部分源码问题：

| 字段 | 作用 |
|---|---|
| `table` | 桶数组，长度始终保持 2 的幂 |
| `size` | 当前键值对数量 |
| `modCount` | 结构修改次数，用于 fail-fast |
| `threshold` | 下一次扩容阈值，通常是 `capacity * loadFactor` |
| `loadFactor` | 负载因子，默认 `0.75` |

# 3. 容量与懒初始化

很多人会误以为 `new HashMap(16)` 立刻创建长度为 16 的数组。JDK 8 并不是这样。

构造函数只记录“期望容量”：

```java
public HashMap(int initialCapacity, float loadFactor) {
    this.loadFactor = loadFactor;
    this.threshold = tableSizeFor(initialCapacity);
}
```

真正分配 `table` 发生在第一次 `put`，也就是 `putVal` 开头：

```java
if ((tab = table) == null || (n = tab.length) == 0)
    n = (tab = resize()).length;
```

这叫 **懒初始化**：空 `HashMap` 只占少量对象字段空间，不立刻申请数组。

## 3.1. tableSizeFor

`HashMap` 要求数组长度是 2 的幂。构造时传入的 `initialCapacity` 不一定是 2 的幂，所以源码用 `tableSizeFor` 把它向上规整：

```java
static final int tableSizeFor(int cap) {
    int n = cap - 1;
    n |= n >>> 1;
    n |= n >>> 2;
    n |= n >>> 4;
    n |= n >>> 8;
    n |= n >>> 16;
    return (n < 0) ? 1 : (n >= MAXIMUM_CAPACITY) ? MAXIMUM_CAPACITY : n + 1;
}
```

例如传入 `10`，最终会变成 `16`；传入 `17`，最终会变成 `32`。

这里先 `cap - 1` 是为了处理“本来就是 2 的幂”的场景。否则传入 `16` 会被扩到 `32`。

## 3.2. 为什么容量必须是 2 的幂

定位桶下标的源码是：

```java
(n - 1) & hash
```

当 `n` 是 2 的幂时，`n - 1` 的二进制低位全是 `1`。比如 `16 - 1 = 15`，二进制是：

```text
0000 1111
```

此时 `(n - 1) & hash` 等价于 `hash % n`，但位运算更快。

更关键的是：**2 的幂让扩容迁移可以复用旧下标**。扩容从 `oldCap` 变成 `2 * oldCap` 后，一个节点的新位置只有两种可能：

1. 留在原下标 `j`。
2. 移到 `j + oldCap`。

判断依据就是：

```java
(e.hash & oldCap) == 0
```

这就是 `HashMap` 扩容能避免完整重新取模的基础。

# 4. key 与 value 语义

## 4.1. hash 扰动

JDK 8 的 hash 方法很短：

```java
static final int hash(Object key) {
    int h;
    return (key == null) ? 0 : (h = key.hashCode()) ^ (h >>> 16);
}
```

它解决的问题是：**数组下标只使用 hash 的低位，如果高位信息完全不用，很多 hashCode 的差异会被浪费**。

例如 table 长度是 16 时，下标只看低 4 位：

```java
(16 - 1) & hash
```

如果一批 key 的 hashCode 低位很相似，但高位不同，那么不扰动时它们仍然会集中到少数桶。`h ^ (h >>> 16)` 把高 16 位混入低 16 位，让高位也参与下标计算。

这个扰动不是强 hash，也不会消灭冲突。它只是用很低的成本减少“高位很好、低位很差”带来的系统性碰撞。

## 4.2. null key 和 null value

`HashMap` 允许一个 `null` key，也允许多个 `null` value。

`null` key 的 hash 固定为 0：

```java
return (key == null) ? 0 : ...
```

因此 `null` key 总是落在下标 0 的桶里。它并不走特殊数组，只是 hash 为 0 的普通节点。

`null` value 则会带来一个 API 语义问题：

```java
map.get(key) == null
```

这可能表示 key 不存在，也可能表示 key 存在但 value 就是 `null`。所以判断是否存在 key，要用 `containsKey`。

## 4.3. equals 与 hashCode

`HashMap` 对 key 的要求可以浓缩成一句话：**相等的 key 必须有相同的 hashCode，放入 Map 后参与 equals/hashCode 的字段不要变**。

查找时会先定位桶，再在桶内确认 key：

```java
e.hash == hash &&
((k = e.key) == key || (key != null && key.equals(k)))
```

如果两个对象 `equals` 为 `true`，但 `hashCode` 不相等，它们可能落到不同桶里，`HashMap` 就无法把它们识别成同一个 key。

如果 key 放入后修改了参与 `hashCode` 的字段，也会出现“明明对象还在 Map 里，但 get 不到”的问题：

```java
Map<User, String> map = new HashMap<>();
User u = new User(1, "A");
map.put(u, "value");

u.setId(2);        // 如果 id 参与 hashCode
map.get(u);        // 可能返回 null
```

原因不是节点丢了，而是新 hash 定位到了另一个桶。

# 5. put 流程

**先定位桶，再判断桶内结构，最后区分覆盖还是新增**。

```java
public V put(K key, V value) {
    // 1. 先计算扰动后的 hash。
    // 2. onlyIfAbsent = false，表示 key 已存在时允许覆盖旧 value。
    // 3. evict = true，给 LinkedHashMap 的回调使用，HashMap 自身不关心。
    return putVal(hash(key), key, value, false, true);
}
```

```java
final V putVal(int hash, K key, V value, boolean onlyIfAbsent,
               boolean evict) {
    Node<K,V>[] tab; Node<K,V> p; int n, i;

    // table 懒初始化：默认构造 HashMap 时不会立刻创建数组。
    // 第一次 put 时才通过 resize() 创建默认长度 16 的 table。
    if ((tab = table) == null || (n = tab.length) == 0)
        n = (tab = resize()).length;

    // 用 (n - 1) & hash 定位桶。
    // 如果桶为空，直接创建普通 Node，这是最理想的 O(1) 路径。
    if ((p = tab[i = (n - 1) & hash]) == null)
        tab[i] = newNode(hash, key, value, null);
    else {
        Node<K,V> e; K k;

        // 桶不为空时，先检查首节点。
        // 判断 key 相等的顺序是：hash 相同 -> 引用相同 -> equals 相同。
        if (p.hash == hash &&
            ((k = p.key) == key || (key != null && key.equals(k))))
            e = p;

        // 如果桶已经树化，交给红黑树插入逻辑。
        // putTreeVal 返回非 null 表示找到了已有 key，返回 null 表示插入了新节点。
        else if (p instanceof TreeNode)
            e = ((TreeNode<K,V>)p).putTreeVal(this, tab, hash, key, value);

        // 普通链表桶：从头往后找相同 key，找不到就尾插新节点。
        else {
            for (int binCount = 0; ; ++binCount) {
                if ((e = p.next) == null) {
                    // JDK 8 是尾插法，不是 JDK 7 的头插法。
                    p.next = newNode(hash, key, value, null);

                    // 插入新节点后，如果链表长度达到 8，尝试树化。
                    // 这里是 TREEIFY_THRESHOLD - 1，因为 binCount 从首节点之后开始计数。
                    // treeifyBin 内部还会判断 table 长度，小于 64 时优先扩容而不是树化。
                    if (binCount >= TREEIFY_THRESHOLD - 1)
                        treeifyBin(tab, hash);
                    break;
                }

                // 链表遍历过程中，如果找到相同 key，跳出循环，后面执行覆盖逻辑。
                if (e.hash == hash &&
                    ((k = e.key) == key || (key != null && key.equals(k))))
                    break;
                p = e;
            }
        }

        // e != null 表示找到了旧节点：这是覆盖，不是新增。
        // 覆盖 value 不会增加 size，也不会增加 modCount。
        if (e != null) {
            V oldValue = e.value;
            if (!onlyIfAbsent || oldValue == null)
                e.value = value;
            afterNodeAccess(e);
            return oldValue;
        }
    }

    // 走到这里说明插入的是新 key。
    // 新增节点属于结构变化，所以 modCount 增加。
    ++modCount;

    // size 超过 threshold 后触发扩容。
    // 注意条件是 > threshold，不是 >= threshold。
    if (++size > threshold)
        resize();
    afterNodeInsertion(evict);
    return null;
}
```

## 5.1. 树化

JDK 8 引入红黑树，是为了避免大量 hash 冲突时链表退化得太严重。它不是 `HashMap` 的主路径，而是 `putVal` 在普通链表桶里插入新节点后的一道保护逻辑：

```java
if (binCount >= TREEIFY_THRESHOLD - 1)
    treeifyBin(tab, hash);
```

关键常量是：

```java
static final int TREEIFY_THRESHOLD = 8;
static final int UNTREEIFY_THRESHOLD = 6;
static final int MIN_TREEIFY_CAPACITY = 64;
```

它们对应三条规则：

| 常量 | 含义 |
|---|---|
| `TREEIFY_THRESHOLD = 8` | 链表长度达到 8，考虑树化 |
| `UNTREEIFY_THRESHOLD = 6` | 扩容拆分后节点数小于等于 6，退化为链表 |
| `MIN_TREEIFY_CAPACITY = 64` | table 容量至少 64 才允许树化 |

注意，链表长度达到 8 只是“尝试树化”，不代表一定会立刻变成红黑树。`treeifyBin` 开头还有一个容量判断：

```java
if (tab == null || (n = tab.length) < MIN_TREEIFY_CAPACITY)
    resize();
```

也就是说，链表长度达到 8 时，如果数组容量小于 64，会优先扩容；只有数组容量至少 64，才真正转红黑树。原因是容量还小时，冲突很可能只是桶太少导致的，扩容能直接把节点分散开，比维护红黑树更划算。

阈值 8 是一个工程折中。源码注释里提到，在 hash 分布理想、默认负载因子下，桶中节点数近似符合泊松分布，链表长度达到 8 的概率非常低。所以正常情况下它很少触发，不会为了少数冲突付出树节点的额外空间成本；遇到糟糕 hash 或恶意冲突时，又能防止单桶链表过长。

退化阈值是 6，而不是 7，是为了留出缓冲区，避免链表和红黑树在临界点频繁来回转换。这和很多系统里的“高水位/低水位”设计类似：进入条件和退出条件故意不设成同一个值，避免抖动。

源码读完后，可以把 `put` 的设计策略收束成几条。

| 策略 | 说明 |
|---|---|
| 懒初始化 | 构造空 `HashMap` 不立刻分配数组，第一次 `put` 才创建 table |
| 首节点优先 | 桶内查找先检查首节点，命中常见场景时少走分支 |
| 分层处理冲突 | 空桶直接放，链表尾插，树桶走红黑树 |
| 先查重再新增 | 找到相同 key 只覆盖 value，不改变 `size/modCount` |
| 新增后再扩容 | 插入新节点后 `size > threshold` 才触发 `resize()` |
| 树化有前置条件 | 链表长度达到 8 只是“尝试树化”，table 小于 64 时优先扩容 |

面试时可以顺着这条线讲：先 hash 定位桶；桶为空直接插入；桶不为空先比首节点，再按链表或红黑树查找；找到旧 key 就覆盖 value，找不到就插入新节点；新增后更新 `modCount/size`，必要时扩容。这样回答既贴近源码，也不会陷入零散分支。

# 6. get 流程

`get` 和 `put` 的查找逻辑是一致的：

```java
public V get(Object key) {
    Node<K,V> e;
    return (e = getNode(hash(key), key)) == null ? null : e.value;
}
```

`getNode` 的路径是：

1. table 为空，返回 `null`。
2. 根据 `(n - 1) & hash` 定位桶。
3. 优先检查首节点。
4. 如果首节点后面还有节点：
   - 树桶走 `getTreeNode`。
   - 链表桶顺着 `next` 查找。

所以 `get` 的平均复杂度通常是 `O(1)`，但这个 `O(1)` 有前提：hash 分布足够均匀。冲突严重时，链表是 `O(n)`，树桶是 `O(log n)`。

还有一个容易被忽略的问题：`get` 返回 `null` 不一定表示 key 不存在，因为 `HashMap` 允许 value 为 `null`。如果要区分，应使用：

```java
map.containsKey(key)
```

# 7. 扩容

JDK 8 里，`resize()` 同时承担两件事：**初始化 table** 和 **已有 table 扩容**。这两个 case 相关，但语义不同。

第一次 `put` 时，如果 `table` 还没有初始化，会调用 `resize()` 创建桶数组：

```java
if ((tab = table) == null || (n = tab.length) == 0)
    n = (tab = resize()).length;
```

这一步更准确地说是**懒初始化**，不是“已有数组容量不够后的扩容”。

真正的扩容发生在新增节点之后：

```java
if (++size > threshold)
    resize();
```

也就是说，**扩容的触发条件是新增 key 后 `size > threshold`**。第一次 `put` 只是因为 table 为空，复用了同一个 `resize()` 方法完成初始化。

默认情况下：

```text
capacity = 16
loadFactor = 0.75
threshold = 12
```

当插入第 13 个元素时，会触发扩容到 32。

## 7.1. 阈值计算

`threshold` 通常等于：

```text
capacity * loadFactor
```

默认负载因子 `0.75` 是时间和空间的折中：

| 负载因子 | 影响 |
|---|---|
| 更小 | 桶更多，冲突更少，但更浪费空间，遍历也要扫更多桶 |
| 更大 | 桶更少，空间更省，但冲突概率上升，查询和写入可能变慢 |

源码注释里还特别提醒：遍历成本与 `capacity + size` 成正比。所以初始容量也不是越大越好。

## 7.2. 迁移算法

JDK 8 扩容时，不会对每个节点重新完整计算下标。核心逻辑是把旧桶拆成两条链：

```java
if ((e.hash & oldCap) == 0) {
    // 留在原下标 j
} else {
    // 移到 j + oldCap
}
```

原因可以这样理解：

```text
oldCap = 16  -> old mask = 01111
newCap = 32  -> new mask = 11111
```

新 mask 只比旧 mask 多看了一个 bit，也就是 `oldCap` 对应的 bit：

1. 这个 bit 是 0，新下标和旧下标一样。
2. 这个 bit 是 1，新下标等于旧下标加 `oldCap`。

这就是面试里常问的“为什么扩容后节点要么原位置，要么原位置 + oldCap”。

## 7.3. 保持相对顺序

先看 JDK 7 的迁移方式。旧桶里的链表会逐个节点搬到新数组，核心逻辑是 **头插法**：

```java
Entry<K,V> next = e.next;
int i = indexFor(e.hash, newCapacity);
e.next = newTable[i];
newTable[i] = e;
e = next;
```

头插法的特点是：每搬一个节点，就把它插到新桶链表的头部。假设旧桶链表是：

```text
A -> B -> C
```

如果这三个节点扩容后仍落到同一个新桶，迁移后就会变成：

```text
C -> B -> A
```

也就是说，JDK 7 迁移会 **反转链表顺序**。单线程下这通常只是实现细节，不影响 `HashMap` 的语义；但在并发扩容时，两个线程同时改 `next` 指针，头插导致的链表反转可能和另一个线程看到的中间状态交错，进而形成环链。之后 `get` 或 `put` 顺着链表遍历，就可能一直绕在环里。

JDK 8 的优化思路是：迁移时不再用头插反转链表，而是按 `hash & oldCap` 把旧桶拆成两条链，并且用尾插保持每条链内部的相对顺序：

```java
// low list：保存 (e.hash & oldCap) == 0 的节点，扩容后仍留在原下标 j。
// loHead 是低位链头节点，loTail 是低位链尾节点，用于按原顺序尾插。
Node<K,V> loHead = null, loTail = null;

// high list：保存 (e.hash & oldCap) != 0 的节点，扩容后移动到 j + oldCap。
// hiHead 是高位链头节点，hiTail 是高位链尾节点，用于按原顺序尾插。
Node<K,V> hiHead = null, hiTail = null;
```

迁移过程中，如果节点属于低位链，就追加到 `loTail` 后面；如果属于高位链，就追加到 `hiTail` 后面。最后再把两条链分别放回新数组：

```java
newTab[j] = loHead;
newTab[j + oldCap] = hiHead;
```

这样一来，同一条低位链或高位链里的节点顺序不会被反转。JDK 8 通过 **顺序拆分 + 尾插维护头尾指针**，避免了 JDK 7 那种头插迁移引发的经典环链问题。

但这不意味着 JDK 8 的 `HashMap` 可以并发写。它仍然不是线程安全容器，并发 put 可能出现数据覆盖、size 不准、丢数据等问题。

# 8. Map 遍历

遍历 `Map` 时，先想清楚自己要的是 key、value，还是完整的 key-value 映射。

常见写法有三种：

```java
for (K key : map.keySet()) {
    V value = map.get(key);
}

for (V value : map.values()) {
    // 只关心 value
}

for (Map.Entry<K, V> entry : map.entrySet()) {
    K key = entry.getKey();
    V value = entry.getValue();
}
```

如果遍历时同时需要 key 和 value，通常优先用 `entrySet()`。因为 `keySet()` 再 `get(key)` 会为每个 key 额外走一次 hash 定位和桶内查找；`entrySet()` 迭代时拿到的本来就是节点上的 key 和 value。

JDK 8 也提供了 `forEach`：

```java
map.forEach((key, value) -> {
    // 使用 key 和 value
});
```

它的底层并不神秘，本质也是扫描 table，再沿桶内链表或树节点遍历：

```java
for (int i = 0; i < tab.length; ++i) {
    for (Node<K,V> e = tab[i]; e != null; e = e.next)
        action.accept(e.key, e.value);
}
```

## 8.1. 视图不是拷贝

`keySet()`、`values()`、`entrySet()` 返回的不是独立集合副本，而是 `HashMap` 的 **视图**。

源码里 `keySet()` 会懒加载并缓存一个 `KeySet`：

```java
public Set<K> keySet() {
    Set<K> ks = keySet;
    if (ks == null) {
        ks = new KeySet();
        keySet = ks;
    }
    return ks;
}
```

`KeySet` 的迭代器是：

```java
public final Iterator<K> iterator() {
    return new KeyIterator();
}
```

`values()` 对应 `ValueIterator`，`entrySet()` 对应 `EntryIterator`。它们差异只在 `next()` 返回什么：

```java
final class KeyIterator extends HashIterator {
    public final K next() { return nextNode().key; }
}

final class ValueIterator extends HashIterator {
    public final V next() { return nextNode().value; }
}

final class EntryIterator extends HashIterator {
    public final Map.Entry<K,V> next() { return nextNode(); }
}
```

也就是说，三种遍历方式底层都复用同一套 `HashIterator`，只是最后取节点的 `key`、`value`，还是整个 `Node`。

## 8.2. 迭代器怎么走

`HashIterator` 里有几个关键字段：

```java
Node<K,V> next;        // 下一次要返回的节点
Node<K,V> current;     // 当前已经返回的节点
int expectedModCount;  // 迭代器期望的结构修改次数
int index;             // 当前扫描到的 table 下标
```

创建迭代器时，它会先记录当前 `modCount`，然后从 table 里找到第一个非空桶：

```java
expectedModCount = modCount;
if (t != null && size > 0) {
    do {} while (index < t.length && (next = t[index++]) == null);
}
```

每次 `next()` 背后都会调用 `nextNode()`。它的遍历逻辑可以分成两步：

1. 如果当前桶里还有 `next` 节点，就沿着 `e.next` 往后走。
2. 如果当前桶走完了，就继续扫描 table，直到找到下一个非空桶。

对应源码是：

```java
if ((next = (current = e).next) == null && (t = table) != null) {
    do {} while (index < t.length && (next = t[index++]) == null);
}
```

所以 `HashMap` 的遍历顺序不是插入顺序，而是 **table 下标顺序 + 桶内节点顺序**。如果需要稳定的插入顺序或访问顺序，应该看 `LinkedHashMap`，而不是依赖 `HashMap` 当前碰巧表现出来的顺序。

## 8.3. fail-fast

`HashMap` 的迭代器使用 `modCount` 做 fail-fast 检测。

创建迭代器时记录当前结构修改次数：

```java
expectedModCount = modCount;
```

遍历下一个节点时检查：

```java
if (modCount != expectedModCount)
    throw new ConcurrentModificationException();
```

这解释了一个常见现象：

```java
for (String key : map.keySet()) {
    map.remove(key); // 可能抛 ConcurrentModificationException
}
```

因为增强 for 背后也是迭代器。循环开始时迭代器记录了 `expectedModCount`，但循环体里直接调用 `map.remove(key)` 会修改 `HashMap` 的 `modCount`，下一次迭代器检查时发现两者不一致，就会抛出异常。

如果遍历时确实要删除当前元素，应该使用迭代器自己的 `remove`：

```java
Iterator<String> it = map.keySet().iterator();
while (it.hasNext()) {
    it.next();
    it.remove();
}
```

`Iterator.remove()` 内部同样会删除节点，但删除成功后会把 `expectedModCount` 更新成最新的 `modCount`：

```java
removeNode(hash(key), key, null, false, false);
expectedModCount = modCount;
```

但要注意：fail-fast 不是并发安全保证。源码注释也说明，它是 best-effort，只适合帮助尽早发现错误，不能依赖异常来保证程序正确性。

# 9. 常见面试追问

## 9.1. JDK 7 和 JDK 8 的 HashMap 有什么区别

核心差异可以抓住这几项：

| 维度 | JDK 7 | JDK 8 |
|---|---|---|
| 底层结构 | 数组 + 链表 | 数组 + 链表 + 红黑树 |
| 链表插入 | 头插法 | 尾插法 |
| 扩容迁移 | 重新计算并头插迁移 | 按 `hash & oldCap` 拆成低位/高位链 |
| 冲突严重时 | 链表可能退化为 `O(n)` | 树化后可降到 `O(log n)` |
| 并发安全 | 不安全，扩容可能成环 | 仍不安全，但避免了 JDK 7 经典头插成环问题 |

**JDK 8 改善了扩容迁移方式和冲突退化问题，但普通 HashMap 仍然不支持并发写**。

## 9.2. HashMap 为什么默认容量是 16

16 是一个工程折中：

1. 它是 2 的幂，满足位运算定位要求。
2. 对多数小 Map 来说不会太浪费。
3. 配合默认负载因子 `0.75`，阈值是 12，能容纳常见小规模数据。

重点不是“16 有什么神秘含义”，而是它要服务于 2 的幂容量、空间成本和扩容频率之间的平衡。

## 9.3. 已知要放 1000 个元素，初始容量怎么设置

为了尽量避免扩容，容量应满足：

```text
capacity * loadFactor >= expectedSize
```

默认负载因子是 `0.75`，所以：

```text
capacity >= expectedSize / 0.75
```

放 1000 个元素时，至少需要：

```text
1000 / 0.75 = 1333.33
```

再向上取 2 的幂，应该设置为 `2048`。如果调用 `new HashMap<>(1000)`，源码会把容量规整到 `1024`，阈值是 `768`，插入到 769 个元素时仍会扩容。

工程上可以用：

```java
new HashMap<>((int)(expectedSize / 0.75f) + 1)
```

但要记住，构造参数是“初始容量”，不是“预期元素个数”。

## 9.4. 为什么负载因子默认是 0.75

负载因子越低，冲突越少，但空间更浪费，遍历也更慢，因为遍历要扫描桶数组。

负载因子越高，空间利用率越高，但冲突更容易变多，`get/put` 成本上升。

`0.75` 是 JDK 给出的通用折中，不是理论最优值。对极端读性能、内存敏感或数据规模明确的场景，可以调整，但多数业务代码不需要改。

## 9.5. HashMap 的时间复杂度一定是 O(1) 吗

不是。

| 场景 | 复杂度 |
|---|---|
| hash 分布均匀 | `get/put` 平均 `O(1)` |
| 单桶链表冲突严重 | 最坏 `O(n)` |
| 单桶树化后 | `O(log n)` |
| resize | 单次 `O(n)`，均摊后仍可接受 |

所以更严谨的说法是：**在 hash 分布良好且扩容成本被均摊的前提下，HashMap 基本操作平均是 O(1)**。

## 9.6. 为什么链表长度到 8 才树化

因为正常 hash 分布下，单桶长度达到 8 的概率极低；提前树化会让大多数正常场景为少数极端冲突支付额外内存和维护成本。

并且树化还要求 table 容量至少 64。容量不足时优先扩容，因为冲突可能只是桶太少，不一定是 hash 质量差。

## 9.7. HashMap 扩容为什么是两倍

两倍扩容可以保持容量仍然是 2 的幂，从而继续使用 `(n - 1) & hash` 定位。

更重要的是，两倍扩容使新下标只比旧下标多看一个 bit，所以节点只需要判断 `hash & oldCap`，就能知道留在原位置还是移动到 `原位置 + oldCap`。

## 9.8. HashMap 为什么不直接用红黑树

因为绝大多数桶里节点数是 0 或 1。直接用红黑树会让普通场景承担更高的节点内存、旋转维护和比较成本。

`HashMap` 的策略是：**默认用更轻的链表，只有冲突异常严重时才升级为红黑树**。

## 9.9. HashMap 和 Hashtable 有什么区别

| 维度 | HashMap | Hashtable |
|---|---|---|
| 线程安全 | 非同步 | 方法级 `synchronized` |
| null | 允许一个 null key 和多个 null value | 不允许 null key/null value |
| 性能 | 单线程下更轻 | 同步开销更大 |
| 历史 | Java 1.2 集合框架 | 更早的遗留类 |

实际开发中，多线程场景通常优先考虑 `ConcurrentHashMap`，而不是 `Hashtable`。

## 9.10. HashMap 和 ConcurrentHashMap 怎么选

如果没有并发写，选 `HashMap`。它更简单，开销更低。

如果多个线程会同时读写，选 `ConcurrentHashMap`。它为并发访问设计，能避免普通 `HashMap` 的数据竞争问题。

不要用 `HashMap + 自己感觉不会冲突` 来承担并发写，这类 bug 通常低频、隐蔽且难复现。

# 10. 小结

`HashMap` 在 JDK 8 中是数组、链表和红黑树结合的哈希表。写入时先对 key 的 `hashCode` 做高低位扰动，然后用 `(n - 1) & hash` 定位桶。桶为空就直接插入；桶不为空先比较首节点，再根据桶类型走链表或红黑树。相同 key 会覆盖 value，新增 key 会增加 `size` 和 `modCount`，超过阈值后触发扩容。

扩容时容量翻倍，因为 table 长度始终是 2 的幂。迁移节点时不用完整重新取模，只需要看 `hash & oldCap`：为 0 留在原下标，为 1 移到 `原下标 + oldCap`。链表长度达到 8 时会考虑树化，但 table 容量小于 64 时优先扩容；容量足够时才转红黑树，树节点过少又会退化回链表。

工程上要注意：构造参数是初始容量不是元素个数；key 的 `equals/hashCode` 要稳定；`get` 返回 `null` 不一定表示 key 不存在；fail-fast 只是尽早发现结构并发修改，不是线程安全保证；普通 `HashMap` 不适合多线程并发写。
