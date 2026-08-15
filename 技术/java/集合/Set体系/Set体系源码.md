---
title: Set体系源码
tags:
  - Java
  - 集合
  - Set
  - 源码
related:
  - "[[Java集合源码体系]]"
  - "[[HashMap源码]]"
  - "[[LinkedHashMap源码]]"
  - "[[TreeMap源码]]"
  - "[[ConcurrentHashMap源码]]"
doc_id: "6fcc3e33d5"
---

# 1. 从“去重”理解 Set

`Set` 不是“没有下标的 List”，而是一个**元素身份集合**：加入一个元素时，容器只关心“是否已经有一个与它相同的元素”。因此，`add` 的返回值很重要：新元素真正加入时返回 `true`，重复元素返回 `false`。

不同实现对“相同”和“顺序”的定义不同：

| 实现 | 判重依据 | 顺序 | 常见复杂度 | 最适合的场景 |
| --- | --- | --- | --- | --- |
| `HashSet` | `hashCode` + `equals` | 无保证 | `add`/`contains` 平均 `O(1)` | 普通去重、成员判断 |
| `LinkedHashSet` | `hashCode` + `equals` | 插入顺序 | 平均 `O(1)` | 去重后仍要按首次出现顺序输出 |
| `TreeSet` | `compareTo` 或 `Comparator`，比较结果为 0 即重复 | 排序顺序 | `O(log n)` | 有序去重、范围与邻近查询 |
| `EnumSet` | 枚举常量的 ordinal 位 | 枚举声明顺序 | 位运算，通常极快 | 权限、状态等枚举集合 |
| `CopyOnWriteArraySet` | `equals` | 插入顺序 | 读 `O(n)`；写需要复制数组 | 极少写、读多、允许快照遍历的监听器集合 |

> [!tip] 选型先问两个问题
> 是否要保序/排序？元素是否是枚举？只有都不是时，`HashSet` 才是默认选择。并发场景还要看读写比例，不能把“线程安全”直接等同于某一种 Set。

# 2. 共同契约：什么叫“重复”

`Set` 继承 `Collection`，除“不能包含重复元素”外，还提供了集合运算：

```java
Set<String> all = new HashSet<>(Arrays.asList("a", "b", "c"));
Set<String> selected = new HashSet<>(Arrays.asList("b", "c", "d"));

all.retainAll(selected);       // 交集: [b, c]
all.addAll(selected);          // 并集: [b, c, d]
all.removeAll(selected);       // 差集: []
boolean covered = selected.containsAll(all); // 子集判断
```

这些操作会直接修改接收者；需要保留原集合时，先 `new HashSet<>(source)` 复制。遍历时只能通过 `Iterator.remove()` 删除当前元素，不能在增强 for 循环中直接调用 `set.remove(e)`，否则普通 JDK 集合通常会触发 `ConcurrentModificationException`。

## 2.1. `equals` 与 `hashCode`：HashSet 的身份规则

对 `HashSet` 和 `LinkedHashSet`，先用 `hashCode()` 找桶，再用 `equals()` 在桶内确认。只重写 `equals` 而不重写 `hashCode`，逻辑上相等的对象可能落入不同桶，因而无法去重；只重写 `hashCode` 通常只是碰撞变多，仍由 `equals` 最终确认。

```java
final class User {
    private final long id;
    // equals 与 hashCode 都只基于不可变的 id
}
```

更隐蔽的坑是：元素加入后修改了参与 `equals`/`hashCode` 的字段。对象仍在原桶里，但以新 hash 查找会走到另一个桶，于是 `contains` 和 `remove` 都可能失败。用于 Set 身份的字段应当不可变。

# 3. HashSet：把元素放进 HashMap 的 key

JDK 8 的 `HashSet` 本身只保存一个 `HashMap<E, Object>` 和统一的占位 value：

```java
private transient HashMap<E, Object> map;
private static final Object PRESENT = new Object();

public boolean add(E e) {
    return map.put(e, PRESENT) == null;
}

public Iterator<E> iterator() {
    return map.keySet().iterator();
}
```

所以 `HashSet` 的去重、扩容、桶树化和 fail-fast 行为都来自 `HashMap`。它允许一个 `null` 元素，因为 JDK 8 `HashMap` 支持 `null` key；遍历顺序则**从不保证**，即使某次运行看起来稳定也不能依赖。

## 3.1. 容量与性能的面试边界

`HashSet` 的时间复杂度继承 `HashMap`：平均 `O(1)`，哈希冲突严重时会退化；JDK 8 桶链表满足条件时会树化，单桶查找可降至 `O(log n)`。但遍历成本与 `size + capacity` 相关：表很稀疏时，`HashSet` 遍历会扫描很多空桶。

预知元素量时可以传初始容量，降低扩容概率。若要容纳 `n` 个元素，按默认负载因子 0.75 估算容量至少为 `ceil(n / 0.75)`，并考虑 `HashMap` 最终会向上取到 2 的幂。不要把元素数量 `n` 直接作为容量而误以为必定不会扩容。

# 4. LinkedHashSet：在 HashSet 上补一条顺序链

`LinkedHashSet` 继承 `HashSet`，但调用父类的包级构造器，让底层 map 变为 `LinkedHashMap`：

```java
HashSet(int initialCapacity, float loadFactor, boolean dummy) {
    map = new LinkedHashMap<>(initialCapacity, loadFactor);
}
```

它以额外的双向链表指针换取**插入顺序**。重复 `add` 不会改变已有元素的位置；删除后再添加，元素会出现在末尾。与 `HashSet` 相比，迭代只沿着有效元素链表走，遍历成本接近 `size`，容量很大而元素很少时通常更友好。

它不是 LRU 容器：`LinkedHashSet` 的底层 `LinkedHashMap` 固定使用插入顺序，不能设置 `accessOrder=true`。要实现 LRU，应直接使用 `LinkedHashMap` 的访问顺序模式。

# 5. TreeSet：排序规则同时定义元素身份

`TreeSet` 持有 `NavigableMap<E, Object>`，默认是 `TreeMap`。添加元素本质上仍是 `put`：

```java
public boolean add(E e) {
    return m.put(e, PRESENT) == null;
}
```

但这里的“相同”不是 `equals`，而是排序比较结果为 0。下面的 comparator 只比较年龄，两个 id 不同但年龄相同的用户只能保留一个：

```java
Set<User> users = new TreeSet<>(Comparator.comparingInt(User::age));
users.add(new User(1L, 20));
users.add(new User(2L, 20)); // 返回 false
```

这不违反 `Set` 的实现约定，却容易与业务直觉冲突。因此比较器应尽量与 `equals` 一致；若年龄只是主排序字段，追加稳定的唯一字段作为 tie-breaker。自然排序下元素必须彼此可比较，且通常不接受 `null`；只有 comparator 明确能处理 `null` 时才可以加入 `null`。

## 5.1. NavigableSet：TreeSet 不只会排序

`TreeSet` 的价值还在范围和邻近查询：

```java
NavigableSet<Integer> scores = new TreeSet<>(Arrays.asList(60, 70, 80, 90));
scores.floor(75);                  // 70：不大于 75 的最大值
scores.ceiling(75);                // 80：不小于 75 的最小值
scores.subSet(70, true, 90, false); // [70, 80]，范围视图
```

`subSet`、`headSet`、`tailSet` 返回的是**视图而不是拷贝**：源码将 `m.subMap(...)` 包装成新的 `TreeSet`，对视图的修改会反映到原集合，反之亦然。范围视图内插入越界元素会抛出 `IllegalArgumentException`。

# 6. EnumSet：枚举场景的专用位图

枚举集合不要写 `new HashSet<Permission>()`；应使用 `EnumSet.noneOf(Permission.class)` 或 `EnumSet.of(...)`。`EnumSet` 根据枚举常量数量选择实现：不超过 64 个用 `RegularEnumSet` 的一个 `long` 位向量，超过 64 个用 `JumboEnumSet` 的 `long[]`。例如 `RegularEnumSet.add` 的核心是：

```java
long oldElements = elements;
elements |= (1L << e.ordinal());
return elements != oldElements;
```

它不允许 `null`，遍历顺序是枚举的声明顺序，空间和批量运算都很高效。权限位、工作日、状态机允许状态等有限枚举域，是它的典型场景。

# 7. 并发场景：先按读写模型选

`HashSet`、`LinkedHashSet`、`TreeSet` 都不是线程安全容器；它们的 fail-fast 迭代器只是尽力暴露 bug，不是并发正确性保证。

| 场景               | 选择                                 | 原因与代价                                                          |
| ---------------- | ---------------------------------- | -------------------------------------------------------------- |
| 高并发成员判断、写入也不少    | `ConcurrentHashMap.newKeySet()`    | 基于 `ConcurrentHashMap` 的 key 集合，适合并发 `add`/`remove`/`contains` |
| 几乎只读、偶尔改、遍历要稳定快照 | `CopyOnWriteArraySet`              | 写操作复制数组，迭代不抛 fail-fast，但看不到创建迭代器后的更新                           |
| 低并发且已有普通 Set     | `Collections.synchronizedSet(set)` | 每次操作加同一把锁；遍历时仍必须手工同步整个迭代过程                                     |

`CopyOnWriteArraySet` 内部委托 `CopyOnWriteArrayList`，`add` 调用 `addIfAbsent`。它的 `contains` 需要线性扫描，写入还要复制数组，所以不能用于大集合或高频写；监听器列表是它的经典用例。

# 8. 常见混淆点

### 8.1.1. HashSet 的 `add` 为什么能判断是否重复？

它把元素作为 `HashMap` 的 key，`map.put(e, PRESENT)` 只有在 key 原先不存在时返回 `null`；已存在 key 只覆盖同一个占位 value。

### 8.1.2. TreeSet 的去重和 HashSet 有什么本质差异？

`HashSet` 以 hash 与 `equals` 定义身份；`TreeSet` 以排序比较结果为 0 定义身份。前者为快速定位服务，后者同时服务于排序和红黑树查找。

### 8.1.3. 为什么不要依赖 ConcurrentModificationException 做并发控制？

fail-fast 是 best-effort 的错误检测机制，既不能保证每次并发修改都抛异常，也不能让操作具备原子性或可见性。并发安全必须由并发容器或外部同步来保证。

# 9. 小结：按需求选择 Set

1. 普通去重和成员判断用 `HashSet`；元素身份依赖 `hashCode + equals`，参与身份判断的字段不能在入集后变化。
2. 既要去重又要按首次出现顺序输出用 `LinkedHashSet`；若是最近访问淘汰，改用 `LinkedHashMap`。
3. 要排序、范围查询或最近邻用 `TreeSet`；强调 comparator 返回 0 就会判重，比较器与 `equals` 不一致可能丢掉业务上不同的对象。
4. 元素是枚举就优先 `EnumSet`；有限域以位图表示，通常比通用 Set 更省空间、更快。
5. 并发场景需按读写模型选择：读多写少选 `CopyOnWriteArraySet`，一般并发去重选 `ConcurrentHashMap.newKeySet()`。