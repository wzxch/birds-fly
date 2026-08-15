---
title: TreeMap源码
tags:
  - Java
  - 集合
  - TreeMap
  - 源码
related:
  - "[[Java集合源码体系]]"
  - "[[HashMap源码]]"
  - "[[LinkedHashMap源码]]"
doc_id: "df74fe8553"
---

# 1. 有序 Map 解决的问题

`HashMap` 擅长回答“这个 key 在不在”；`TreeMap` 擅长回答“**离这个 key 最近的元素是谁，以及某一段 key 中有哪些元素**”。

例如订单按创建时间组织后，业务通常不只是精确查询，还会问：

```java
NavigableMap<Long, Order> orders = new TreeMap<>();

orders.floorEntry(now);              // 不晚于 now 的最后一笔订单
orders.ceilingEntry(now);            // 不早于 now 的第一笔订单
orders.subMap(start, true, end, false); // [start, end) 内的订单视图
```

这类问题的共同前提是：key 之间必须有一个稳定的全局顺序。`HashMap` 的桶下标只服务于定位，不能表达“谁比谁大”；`LinkedHashMap` 的顺序来自插入或访问先后，也不能表达 key 的大小关系。`TreeMap` 则把 key 按比较规则放进一棵平衡搜索树，因此遍历天然有序，并能沿着树寻找边界。

> [!tip] 先记住选型边界
> 只有精确读写时，通常选 `HashMap`；需要稳定插入/访问顺序时选 `LinkedHashMap`；**需要 key 排序、最近邻或范围操作时才选 `TreeMap`**。

# 2. 从排序规则到一棵搜索树

`TreeMap` 是 `NavigableMap` 的实现。它不使用 hash，而是对两个 key 做比较：

```java
private final Comparator<? super K> comparator;
private transient Entry<K,V> root;
```

- 构造时传入 `Comparator`，就以它的结果排序。
- 没有 `Comparator` 时，key 必须实现 `Comparable`，使用自然顺序。

每个节点保存一个键值对和树关系：

```java
static final class Entry<K,V> implements Map.Entry<K,V> {
    K key;
    V value;
    Entry<K,V> left;
    Entry<K,V> right;
    Entry<K,V> parent;
    boolean color = BLACK;
}
```

对于任意节点：左子树所有 key 更小，右子树所有 key 更大。以整数 key 为例：

```text
          8
        /   \
       3    10
      / \     \
     1   6    14
```

中序遍历会得到 `1, 3, 6, 8, 10, 14`。这就是 `keySet()`、`entrySet()` 按 key 升序迭代的原因，不需要在遍历时再排序。

## 2.1. 比较结果就是 key 的身份

在 `HashMap` 中，两个 key 是否代表同一个映射，最终由 `equals` 判断；在 `TreeMap` 中，决定性条件是比较结果是否为 `0`。JDK 8 的 `put` 查找位置时正是如此：

```java
cmp = k.compareTo(t.key);
if (cmp < 0)
    t = t.left;
else if (cmp > 0)
    t = t.right;
else
    return t.setValue(value);
```

这会带来一个重要后果：如果比较器把两个并不 `equals` 的对象判定为相等，后一次 `put` 会覆盖前一次的 value，而不是产生第二个节点。

```java
Comparator<String> byLength = Comparator.comparingInt(String::length);
TreeMap<String, Integer> map = new TreeMap<>(byLength);

map.put("ab", 1);
map.put("cd", 2);   // compare("cd", "ab") == 0

// map 只有一项：ab=2
```

因此比较器最好与 `equals` 一致；如果业务刻意按某个维度去重，也应明确接受这种 Map 语义。

## 2.2. null key 不是默认能力

自然排序模式下，源码首次插入根节点前也会执行 `compare(key, key)`，借此完成类型和 `null` 校验；后续路径中也会直接拒绝 `null`：

```java
if (key == null)
    throw new NullPointerException();
```

所以 `new TreeMap<>()` 不允许 `null` key。使用自定义比较器时，是否允许 `null` 取决于比较器本身，例如 `Comparator.nullsFirst(...)`。`null` value 则允许，判断 key 是否存在仍应使用 `containsKey`，而不是用 `get(key) == null` 推断。

# 3. 为什么普通搜索树还不够

若只是按规则把节点插入二叉搜索树，连续插入有序 key 会退化成链表：

```text
1
 \
  2
   \
    3
     \
      4
```

此时查找 `4` 需要走过全部节点，复杂度从期望的 `O(log n)` 退化为 `O(n)`。`TreeMap` 选择**红黑树**，用节点颜色和旋转将树高控制在 `O(log n)` 量级，因此 `get`、`put`、`remove`、边界查找的时间复杂度均为 `O(log n)`。

不必把红黑树当成一串需要死背的规则。它要维护的直觉是：**每条从根到叶子的路径黑色节点数量相同，且红色节点不能连续出现**。这样不会有某条路径比另一条长得过分；黑高为 $h$ 的树至少能容纳 $2^h - 1$ 个内部节点，树高就被限制住了。

源码把空节点也视作黑色，简化了修复代码：

```java
private static <K,V> boolean colorOf(Entry<K,V> p) {
    return (p == null ? BLACK : p.color);
}
```

# 4. 查找与边界查找

精确查找从根向下，每次比较后只进入一边；这与二分查找不断排除一半候选很像：

```java
Entry<K,V> p = root;
while (p != null) {
    int cmp = k.compareTo(p.key);
    if (cmp < 0)
        p = p.left;
    else if (cmp > 0)
        p = p.right;
    else
        return p;
}
```

范围能力则是在“没正好命中”时，不丢掉最后一个有希望的祖先。例如寻找 `ceilingEntry(7)`（大于等于 7 的最小 key）：

```text
          8  <- 7 比 8 小，8 是当前候选，继续去左边找更小的候选
        /
       3
        \
         6  <- 7 比 6 大，去右边；右边为空，返回一路保留的 8
```

源码的 `getCeilingEntry` 正是这个过程：命中直接返回；若 key 小于当前节点且没有左孩子，当前节点就是答案；若 key 大于当前节点且右边走到底，则向上找第一个“当前路径来自其左子树”的祖先。

| 方法 | 含义 | 7 在 `{3, 6, 8, 10}` 中的结果 |
|---|---|---|
| `lowerEntry(7)` | 严格小于 7 的最大项 | 6 |
| `floorEntry(7)` | 小于等于 7 的最大项 | 6 |
| `ceilingEntry(7)` | 大于等于 7 的最小项 | 8 |
| `higherEntry(7)` | 严格大于 7 的最小项 | 8 |

当参数恰好为 `8` 时，`floor`、`ceiling` 返回 `8`，而 `lower` 返回 `6`、`higher` 返回 `10`。这四个 API 的差别只有是否包含等号，但正是时间窗口、分段路由中最容易产生边界 bug 的地方。

# 5. put：先按顺序落位，再恢复平衡

插入分为两个阶段：先当作普通二叉搜索树插入，随后修复颜色与形状。

## 5.1. 寻找父节点

`put` 从根开始比较。相等时直接覆盖 value；直到要进入的子节点为空，才找到了新节点的父节点：

```java
Entry<K,V> e = new Entry<>(key, value, parent);
if (cmp < 0)
    parent.left = e;
else
    parent.right = e;
fixAfterInsertion(e);
```

注意，覆盖已有 key 不属于结构修改：不会增加 `size` 或 `modCount`，也不会触发平衡修复。这与 `HashMap` 覆盖同 key 的 value 的语义一致。

## 5.2. 为什么新节点先染红

新节点若先染黑，会让经过它的路径多一个黑节点，破坏所有路径的黑高；先染红则不会影响黑高，唯一可能的问题是“父节点也是红色”。所以 JDK 8 的 `fixAfterInsertion` 以红色开场：

```java
x.color = RED;
while (x != null && x != root && x.parent.color == RED) {
    // 叔叔为红：变色并向上继续检查
    // 叔叔为黑：通过一次或两次旋转调整形状，再变色
}
root.color = BLACK;
```

可以把修复分成两类：

1. **叔叔节点为红色**：父和叔叔变黑，祖父变红。局部的“双红”被向上推，继续检查祖父。
2. **叔叔节点为黑色或空**：若新节点与父节点形成折线，先旋转成直线；再围绕祖父旋转，并交换父/祖父颜色。

旋转不改变中序遍历结果，只调整局部父子关系。例如左旋会让右孩子上升：

```text
    p                 r
     \      =>     /   \
      r            p     C
     / \            \
    B   C            B
```

所以旋转既不会打乱 key 顺序，也不是“重新排序”；它只是为颜色规则腾出正确的树形。

# 6. remove：真正难点在删除黑色节点

删除首先按 key 找到节点。若节点同时有左右孩子，源码并不会搬动整棵子树，而是找到它的中序后继，将后继的 key、value 复制到当前节点，再转而删除这个后继：

```java
if (p.left != null && p.right != null) {
    Entry<K,V> s = successor(p);
    p.key = s.key;
    p.value = s.value;
    p = s;
}
```

中序后继是“右子树的最左节点”，它最多只有一个孩子。问题于是被规约为删除至多一个孩子的节点，链接替换节点后再修复。

- 被删除节点是红色：不减少路径黑高，通常无需修复。
- 被删除节点是黑色、且有孩子：让孩子补上位置，再从孩子开始修复。
- 被删除节点是黑色叶子：源码暂时把该节点当作“幽灵替身”运行修复，之后再断开它，避免额外创建哨兵节点。

`fixAfterDeletion` 的本质是处理“这一侧少了一个黑色”的双重黑问题。它围绕兄弟节点分类：兄弟是红色时先旋转把局面转成兄弟黑色；兄弟的两个孩子都是黑色时把缺失向父节点上推；否则通过旋转和变色在当前层补齐黑高。源码用 `colorOf(null) == BLACK` 统一处理空孩子，使主流程不必反复判空。

# 7. 范围视图不是复制

`subMap`、`headMap`、`tailMap` 返回的是原 Map 的**带边界视图**，不是独立的快照或新 Map：

```java
NavigableMap<Integer, String> all = new TreeMap<>();
all.put(10, "A");
all.put(20, "B");
all.put(30, "C");

NavigableMap<Integer, String> range = all.subMap(10, true, 30, false);
range.remove(20);

// all 中的 20 也已被删除
```

视图会校验边界。对上例的 `range` 调用 `range.put(30, "X")` 会抛出 `IllegalArgumentException`，因为上界是开区间；修改落在范围内的元素则会反映到原树。这个特性很适合局部窗口的受限读写，但不适合把它当作可脱离原 Map 长期保存的结果集。

`descendingMap()` 同样是反向视图：它改变的是导航和迭代方向，并非把所有节点倒序复制一遍。

# 8. 遍历、并发修改与批量构建

节点的 `parent` 指针不仅服务于旋转，也让 `successor` 能在没有右子树时向上回溯，找到下一个节点。因此升序迭代不需要递归或显式栈。

`TreeMap` 用 `modCount` 实现尽力而为的 fail-fast。迭代期间若通过 Map 本身结构性修改（新增、删除、清空），迭代器会检测预期值并通常抛出 `ConcurrentModificationException`；这不是并发安全保证，不能依赖它做线程协调。

还有一个容易忽略的优化：用相同排序规则的 `SortedMap` 构造 `TreeMap`，或向空 `TreeMap` 批量放入这类 `SortedMap` 时，源码可调用 `buildFromSorted` 线性建树；普通 `Map` 则逐个插入，复杂度为 `O(n log n)`。

# 9. 如何选择 Map

| 需求 | 首选 | 原因 |
|---|---|---|
| 按 key 精确读写，通常不关心遍历顺序 | `HashMap` | 平均 `O(1)`，常规场景成本最低 |
| 保持插入顺序，或用访问顺序实现 LRU | `LinkedHashMap` | 哈希定位外加全局双向链表 |
| 按 key 升序/降序遍历、找前驱后继、做范围视图 | `TreeMap` | 比较器 + 红黑树提供 `O(log n)` 导航 |
| 多线程下仍需有序导航 | `ConcurrentSkipListMap` | 并发有序 Map；不是给 `TreeMap` 加锁的等价替代 |

不要只因为“红黑树最坏复杂度更稳定”就把 `TreeMap` 替换 `HashMap`。如果请求只是 `get(id)`，有序性不创造价值，却需要承担比较、节点指针和 `O(log n)` 路径的成本。反过来，若每次用 `HashMap` 后都排序再切时间范围，`TreeMap` 通常才是与问题结构匹配的容器。

# 10. QA：容易混淆的结论

## 10.1. TreeMap 和 HashMap 都会用红黑树吗

不一样。`TreeMap` 的整体结构始终是一棵红黑树，所有导航能力来自这棵树；JDK 8 的 `HashMap` 只有在**单个桶**冲突达到树化条件时才把该桶转换为红黑树，整体仍是数组加桶结构。

## 10.2. TreeMap 是否允许重复 key

不允许“比较结果为 0”的重复 key。它是否 `equals` 并不是 `TreeMap` 判断重复的直接依据，因此比较器必须谨慎设计。

## 10.3. TreeMap 是否线程安全

不是。多线程共享且有写入时，需要在外部同步，或直接按场景选 `ConcurrentSkipListMap`。`Collections.synchronizedSortedMap(...)` 可以提供互斥访问，但迭代时仍需要按其文档对返回 Map 手动同步。
