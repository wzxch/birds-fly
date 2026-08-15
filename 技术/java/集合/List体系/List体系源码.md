---
title: List体系源码
tags:
  - Java
  - 集合
  - List
  - 源码
related:
  - "[[Java集合源码体系]]"
  - "[[CopyOnWriteArrayList原理]]"
doc_id: "67e23812c8"
---

# 1. 直觉

`List` 的核心语义不是"能装一堆元素"，而是 **按位置组织元素**：元素有先后顺序，可以重复，也可以通过下标访问。

所以理解 `List` 体系时，第一层问题是：**这个位置关系用什么结构维护？**

- `ArrayList` 用数组维护位置：第 `i` 个元素天然就是 `elementData[i]`。
- `LinkedList` 用节点链维护位置：第 `i` 个元素需要沿着 `next/prev` 指针一步步走到对应节点。

这也是为什么不能简单背成 "`ArrayList` 查询快，`LinkedList` 增删快"。真实差异不在 API 名字上，而在 **定位成本** 和 **移动成本**：

- 数组定位快，但中间插删要搬移元素。
- 链表链接调整快，但很多操作要先线性定位节点。

# 2. ArrayList

`ArrayList` 的本质是动态数组。JDK 8 源码位置：`study-resources/jdk/java/util/ArrayList.java`。

核心字段是：

```java
transient Object[] elementData;
private int size;
```

这里有两个必须分清的概念：

- `size`：逻辑元素个数，也就是用户认为 List 里有几个元素。
- `elementData.length`：底层数组容量，可能大于 `size`。

例如一个 `ArrayList` 放了 3 个元素，但底层数组容量可能是 10：

```text
size = 3
elementData = [A, B, C, null, null, null, null, null, null, null]
```

用户真正关心的是 `[A, B, C]`，后面的 `null` 只是为了未来追加元素预留空间。

## 2.1. add

`add(E e)` 的主线很短：

```java
ensureCapacityInternal(size + 1);
elementData[size++] = e;
```

它先保证容量够用，再把元素放到 `size` 位置，然后 `size++`。

默认构造函数创建 `ArrayList` 时，`elementData` 已经指向一个长度为 0 的共享空数组，而不是长度为 10 的数组：

```java
private static final Object[] DEFAULTCAPACITY_EMPTY_ELEMENTDATA = {};

public ArrayList() {
    this.elementData = DEFAULTCAPACITY_EMPTY_ELEMENTDATA;
}
```

真正扩到默认容量 10，是第一次添加元素时由 `ensureCapacityInternal` 触发的：

```java
private static int calculateCapacity(Object[] elementData, int minCapacity) {
    if (elementData == DEFAULTCAPACITY_EMPTY_ELEMENTDATA) {
        return Math.max(DEFAULT_CAPACITY, minCapacity);
    }
    return minCapacity;
}
```

这是一种懒加载思想：创建对象时先用空数组占位，很多空 `ArrayList` 可能永远不会放元素，没必要一创建就分配 10 个槽位。

## 2.2. 扩容

容量不够时会进入 `grow`：

```java
int oldCapacity = elementData.length;
int newCapacity = oldCapacity + (oldCapacity >> 1);
```

`oldCapacity >> 1` 相当于除以 2，所以新容量大约是旧容量的 1.5 倍。

扩容的真实成本不只是"改一个长度"，因为 Java 数组长度固定，扩容必须创建新数组，再把旧元素复制过去：

```java
elementData = Arrays.copyOf(elementData, newCapacity);
```

所以 `ArrayList` 尾部追加通常很快，但某次触发扩容时会有一次数组复制。整体看是摊还 O(1)，不是每次都绝对 O(1)。

## 2.3. 插入和删除

按下标插入时，如果不是尾部追加，需要把后面的元素整体右移：

```java
System.arraycopy(elementData, index, elementData, index + 1, size - index);
elementData[index] = element;
size++;
```

删除中间元素时，也要把后面的元素整体左移：

```java
int numMoved = size - index - 1;
if (numMoved > 0)
    System.arraycopy(elementData, index+1, elementData, index, numMoved);
elementData[--size] = null;
```

最后一行 `elementData[--size] = null` 很重要。它不是为了逻辑删除，而是为了让旧尾部位置不再持有对象引用，方便 GC 回收。

## 2.4. transient elementData

源码里 `elementData` 是：

```java
transient Object[] elementData;
```

这个点很容易误解成：`elementData` 不序列化，那元素不就丢了吗？

答案是：**不会丢**。`transient` 只是禁止 Java 默认序列化机制直接序列化这个字段；`ArrayList` 自己实现了 `writeObject` 和 `readObject`，手动控制真正要写入和读出的内容。

### 2.4.1. 为什么 elementData 要跳过默认序列化

`elementData` 是底层数组，不等于 List 的逻辑内容。

比如一个 `ArrayList` 只有 3 个元素，但底层容量可能是 10：

```text
size = 3
elementData = [A, B, C, null, null, null, null, null, null, null]
```

如果直接默认序列化 `elementData`，会把底层数组长度和后面的空槽位也带上。这样序列化出来的就不是单纯的 "List 里有哪些元素"，而是把 ArrayList 当时的内部容量也暴露出去了。

所以 `transient Object[] elementData` 的真正含义是：**不要把底层数组这个实现细节交给默认序列化，而是由 ArrayList 按 List 的逻辑语义自己序列化有效元素**。

### 2.4.2. writeObject 写了什么

序列化时，`ArrayList` 先写普通字段，再只写 `size` 范围内的有效元素：

```java
private void writeObject(java.io.ObjectOutputStream s)
    throws java.io.IOException {
    int expectedModCount = modCount;
    s.defaultWriteObject();
    s.writeInt(size);

    for (int i=0; i<size; i++) {
        s.writeObject(elementData[i]);
    }

    if (modCount != expectedModCount) {
        throw new ConcurrentModificationException();
    }
}
```

这里的 `s.defaultWriteObject()` 会按默认规则序列化非 `transient` 字段。`elementData` 是 `transient`，所以不会被它写出去；但 `size` 不是 `transient`，所以会被写入对象流。

后面的 `s.writeInt(size)` 容易让人误会。它不是 `readObject` 判断元素个数的主要来源，而是源码注释里说的 "as capacity for behavioural compatibility with clone()"：为了兼容历史行为，把一个 int 额外写进流里。

所以对象流里和 `ArrayList` 内容相关的信息可以理解成三部分：

1. `defaultWriteObject()` 写出的普通字段，其中包括 `size`。
2. `writeInt(size)` 额外写出的一个兼容字段，读取时会被忽略。
3. `for` 循环逐个写出的 `0..size-1` 有效元素。

### 2.4.3. 为什么 readObject 是 private

`ArrayList` 里的 `readObject` 不是普通业务方法，也不是给子类覆盖的模板方法。它是 Java 序列化机制约定识别的 **私有钩子方法**。

JDK 8 的 `ObjectStreamClass` 会专门按固定签名查找这个方法：

```java
readObjectMethod = getPrivateMethod(cl, "readObject",
    new Class<?>[] { ObjectInputStream.class },
    Void.TYPE);
```

`getPrivateMethod` 还会检查它必须是非 `static`、返回 `void`、并且是 `private`：

```java
return ((meth.getReturnType() == returnType) &&
        ((mods & Modifier.STATIC) == 0) &&
        ((mods & Modifier.PRIVATE) != 0)) ? meth : null;
```

找到以后，`ObjectStreamClass` 再通过反射调用：

```java
readObjectMethod.invoke(obj, new Object[]{ in });
```

所以 `readObject` 写成 `private` 不是为了让外部调用，而是为了告诉序列化框架：**这是当前类自己的反序列化逻辑，只对当前类的字段负责，不参与继承和多态覆盖**。

这点很重要。序列化恢复对象时，会沿着类层次结构分别处理每一层的字段。每个类如果有自己的 `private readObject`，就处理自己这一层的序列化细节；父类和子类不会通过 override 抢同一个 `readObject`。这样可以避免子类意外覆盖父类的序列化逻辑，也避免把序列化协议设计成普通多态调用。

一句话：**`private readObject` 是序列化协议识别的固定签名，不是面向对象继承里的重写点。**

### 2.4.4. defaultReadObject 凭什么能更新当前对象

反序列化不是先调用构造方法得到一个普通对象，再让你自己传进去恢复字段。`ObjectInputStream` 会先创建待恢复对象，然后在调用这个类自定义的 `readObject` 前，记录一个当前上下文。

JDK 8 的 `ObjectInputStream.readSerialData` 里有这样一段：

```java
curContext = new SerialCallbackContext(obj, slotDesc);
slotDesc.invokeReadObject(obj, this);
```

也就是说，调用 `ArrayList.readObject` 之前，`ObjectInputStream` 已经把"当前正在恢复的对象 obj"和"当前类描述 slotDesc"放进了 `curContext`。

`defaultReadObject()` 里面再从这个上下文拿当前对象：

```java
SerialCallbackContext ctx = curContext;
Object curObj = ctx.getObj();
ObjectStreamClass curDesc = ctx.getDesc();
defaultReadFields(curObj, curDesc);
```

所以它不需要显式传 `this`。`defaultReadObject()` 是一个只能在当前类的 `readObject` 方法里调用的特殊 API；离开这个上下文调用，会因为 `curContext == null` 抛 `NotActiveException`。

一句话：**当前对象不是靠参数传进 `defaultReadObject()` 的，而是 `ObjectInputStream` 在调用自定义 `readObject` 前放进了内部上下文。**

### 2.4.5. readObject 怎么恢复 size 和元素

反序列化时，再根据 `size` 分配数组，并把元素逐个读回来：

```java
private void readObject(java.io.ObjectInputStream s)
    throws java.io.IOException, ClassNotFoundException {
    elementData = EMPTY_ELEMENTDATA;
    s.defaultReadObject();
    s.readInt();

    if (size > 0) {
        ensureCapacityInternal(size);
        Object[] a = elementData;
        for (int i=0; i<size; i++) {
            a[i] = s.readObject();
        }
    }
}
```

因此，`if (size > 0)` 里的 `size` 来自前面的 `s.defaultReadObject()`。它会把对象流里保存的普通字段恢复回来，其中就包括 `private int size`。

紧跟着的 `s.readInt()` 对应序列化时额外写入的那个 int。JDK 8 源码里注释是 `Read in capacity`，但读出来以后直接忽略；真正控制读多少个元素的，仍然是已经恢复好的 `size` 字段。

这样做至少有三个好处：

1. **避免序列化空槽位**：底层容量可能远大于 `size`，直接序列化数组会把大量无效 `null` 也写出去。
2. **隐藏实现细节**：序列化结果应该表达"这个 List 里有哪些元素"，而不是绑定到当时底层数组容量是多少。
3. **反序列化后容量更合理**：源码注释里明确提到，反序列化时按 `size` 分配数组，而不是恢复历史容量。

因此，关键元素确实会被序列化，只是序列化路径不是默认字段序列化，而是 `writeObject` 里的手写循环。

## 2.5. fail-fast

`ArrayList` 继承自 `AbstractList`，其中维护了 `modCount`。结构性修改时会增加 `modCount`，比如扩容、插入、删除。

迭代器创建时会记录：

```java
int expectedModCount = modCount;
```

每次 `next()` 前检查：

```java
final void checkForComodification() {
    if (modCount != expectedModCount)
        throw new ConcurrentModificationException();
}
```

这就是 fail-fast 的来源。它只是尽力发现"迭代过程中集合结构被外部修改"，不是线程安全机制，也不是强一致保证。

# 3. LinkedList

`LinkedList` 的本质是双向链表。JDK 8 源码位置：`study-resources/jdk/java/util/LinkedList.java`。

核心字段是：

```java
transient int size = 0;
transient Node<E> first;
transient Node<E> last;
```

节点结构是：

```java
private static class Node<E> {
    E item;
    Node<E> next;
    Node<E> prev;
}
```

`first` 指向头节点，`last` 指向尾节点。每个节点保存当前元素，以及前后节点引用。

## 3.1. 头尾插入

头插的关键逻辑是：

```java
final Node<E> f = first;
final Node<E> newNode = new Node<>(null, e, f);
first = newNode;
if (f == null)
    last = newNode;
else
    f.prev = newNode;
size++;
modCount++;
```

尾插也是类似逻辑，只是调整 `last` 和旧尾节点的 `next`。

如果已经拿到了头尾节点，链表插入删除只是改几个引用，所以是 O(1)。

## 3.2. index 定位

但 `LinkedList` 暴露给用户的常见操作是 `get(index)`、`add(index, e)`、`remove(index)`。这些操作并没有直接拿到节点，必须先根据下标找节点。

源码里的 `node(index)` 会做一个小优化：如果 index 靠前，就从头遍历；如果 index 靠后，就从尾遍历。

```java
if (index < (size >> 1)) {
    Node<E> x = first;
    for (int i = 0; i < index; i++)
        x = x.next;
    return x;
} else {
    Node<E> x = last;
    for (int i = size - 1; i > index; i--)
        x = x.prev;
    return x;
}
```

这个优化只能减少大约一半遍历距离，复杂度仍然是 O(n)。

## 3.3. 删除

删除一个节点时，`LinkedList` 会断开前后链接，并把被删除节点的引用清空：

```java
x.item = null;
x.prev = null;
x.next = null;
size--;
modCount++;
```

这和 `ArrayList` 删除后把旧尾部槽位置为 `null` 是同一个思路：让无用对象尽快脱离引用链，方便 GC。

# 4. 对比

`ArrayList` 和 `LinkedList` 的选择，不应该从"查询/增删"这四个字开始，而应该从访问模式开始。

| 场景                    | 更常见选择             | 原因                        |
| --------------------- | ----------------- | ------------------------- |
| 普通业务列表                | `ArrayList`       | 内存连续，遍历快，随机访问快            |
| 大量尾部追加                | `ArrayList`       | 摊还 O(1)，缓存友好              |
| 按下标频繁访问               | `ArrayList`       | `elementData[index]` 直接定位 |
| 头部频繁入队出队              | `ArrayDeque`      | 比 `LinkedList` 更常用，节点开销更低 |
| 已持有迭代器位置并频繁插删         | `LinkedList` 可考虑  | 链接调整成本低                   |
| 频繁中间插删但每次都按 index 找位置 | 通常不选 `LinkedList` | 定位仍是 O(n)                 |


一个更贴近工程的结论是：**大多数普通 List 场景优先用 `ArrayList`；需要队列语义优先看 `ArrayDeque`；只有明确需要链表节点特性时再考虑 `LinkedList`。**

# 5. 常见误解

## 5.1. "LinkedList 增删一定比 ArrayList 快"

不一定。`LinkedList` 的链接调整快，但定位节点慢；`ArrayList` 的数组搬移慢，但 CPU 缓存友好，实际小规模数据经常更快。

例如删除第 5000 个元素：

- `ArrayList` 可以直接定位到数组下标，然后搬移后续元素。
- `LinkedList` 要先从头或尾走到第 5000 个节点，再调整链接。

如果定位成本占主导，`LinkedList` 未必占优。

## 5.2. "ArrayList 删除只是 size--"

不是。删除中间元素需要 `System.arraycopy` 搬移后续元素；删除后还会把旧尾部位置置为 `null`，方便 GC 回收。

只有删除最后一个元素时，才接近于 `size--` 加清空引用。

## 5.3. "elementData 被 transient 修饰，所以元素不会序列化"

不是。`elementData` 不走默认字段序列化，但 `ArrayList` 在 `writeObject` 中手动把 `0..size-1` 的元素逐个写出。

可以这样记：

- 默认序列化跳过的是 **底层数组字段**。
- 自定义序列化保留的是 **List 的有效元素**。

## 5.4. "fail-fast 是线程安全机制"

不是。`modCount` 只是尽力发现并发结构修改，抛出 `ConcurrentModificationException`。它不能保证线程安全，也不能作为并发控制手段。

真正需要并发 List 时，要考虑 `Collections.synchronizedList`、`CopyOnWriteArrayList` 或其他并发容器，但它们适用场景完全不同。

# 6. 小结

讲 `List` 源码，不要只说"底层数组/链表"。更好的表达顺序是：

1. 先说 `List` 的核心语义是按位置组织元素。
2. 再说 `ArrayList` 用数组表达位置，所以随机访问快，但插删可能搬移元素。
3. 接着补充容量和 `size` 的区别，解释扩容为什么是复制新数组。
4. 如果问到序列化，强调 `elementData` 是 `transient`，但元素通过 `writeObject` 手动序列化。
5. 最后再说 `LinkedList` 链接调整快，但 Java API 常常要先定位节点，所以不能笼统说增删一定快。
