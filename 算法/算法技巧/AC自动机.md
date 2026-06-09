---
doc_id: c4e91b7a63
tags:
  - 算法/字符串匹配
  - 数据结构/Trie
  - 面试/P7
aliases:
  - Aho-Corasick
  - 多模式匹配
---

# 1. 为什么需要它

AC 自动机解决的是**多模式字符串匹配**问题：给你很多模式串，再给你一段文本，要一次性找出文本里出现了哪些模式串。

敏感词匹配是最典型的例子：

```text
词库：支付、支付宝、优惠券、薅羊毛
文本：这个支付宝优惠券很好用
```

如果逐个词去文本里查，词库一大，每次请求都会被词库规模拖慢。AC 自动机的思路是：**先把所有词预处理成一台状态机，之后文本只扫描一遍**。

它的核心收益是把在线匹配复杂度从接近：

```text
O(模式串数量 * 文本长度)
```

降到接近：

```text
O(文本长度 + 命中数量)
```

## 1.1. 从 Trie 开始

AC 自动机建立在 Trie 树之上。Trie 的基础结构和常见操作见：

![[Trie树]]

放到 AC 自动机里，Trie 的作用是先把多个模式串共享的前缀合并起来。

例如模式串：

```text
he
she
his
hers
```

可以组织成：

```text
root
├── h
│   ├── e (he)
│   │   └── r
│   │       └── s (hers)
│   └── i
│       └── s (his)
└── s
    └── h
        └── e (she)
```

Trie 的问题是：如果当前路径匹配失败，它不知道应该跳到哪里，只能回到 root 或换起点重新试。文本会被重复扫描。

AC 自动机在 Trie 上加了一个东西：**fail 指针**。

## 1.2. fail 指针的直觉

fail 指针表示：**当前节点走不下去时，应该跳到哪个最长可复用后缀继续匹配**。

先看一个没有 fail 指针时的问题。

词库：

```text
he
she
hers
```

文本：

```text
ushers
```

如果只有 Trie，就需要从文本的不同起点分别尝试：

```text
u s h e r s
0 1 2 3 4 5
```

从位置 1 开始，`s -> h -> e` 可以命中 `she`。

但文本里的位置 2 到 5 又是：

```text
h e r s
```

它能命中 `hers`。普通 Trie 不知道 `she` 的后缀 `he` 可以继续作为 `hers` 的开头，所以只能回到位置 2，再从 `h` 重新扫描一遍。

问题就在这里：**已经扫过的 `h-e` 被重复扫描了**。

有 fail 指针后，状态机不需要回退文本指针。

当扫描到 `s-h-e` 并命中 `she` 时，`she` 末尾节点的 fail 指针会指向 `he` 的末尾节点，因为：

```text
she 的后缀里，最长能被 Trie 复用的是 he
```

这等价于告诉状态机：

```text
我刚才虽然走的是 she，但现在也可以看作已经走到了 he。
```

接下来继续读 `r-s`，就能命中 `hers`。

再回到 `she` 的局部例子：

- 当前匹配到了 `s-h-e`。
- `she` 的后缀里，`he` 也是一个模式串。
- 所以 `she` 末尾的 `e` 节点，可以通过 fail 指针跳到 `he` 末尾的 `e` 节点。

这样扫描 `ushers` 时：

1. 扫到 `s-h-e`，命中 `she`。
2. 顺着 fail 链，同时发现 `he` 也命中。
3. 继续读 `r-s`，还能命中 `hers`。

这就是 AC 自动机的关键：**文本指针不回退，状态自己通过 fail 指针调整**。

# 2. 构建过程

AC 自动机分两步构建：

1. 把所有模式串插入 Trie。
2. 用 BFS 为 Trie 上每个节点建立 fail 指针。

## 2.1. 插入模式串

节点结构可以先用最朴素的写法理解：

```java
class Node {
    Map<Character, Node> children = new HashMap<>();
    Node fail;
    List<String> outputs = new ArrayList<>();
}
```

插入模式串：

```java
void insert(String word) {
    Node cur = root;
    for (char c : word.toCharArray()) {
        cur = cur.children.computeIfAbsent(c, k -> new Node());
    }
    cur.outputs.add(word);
}
```

`outputs` 表示走到这个节点时命中的模式串。它用列表，是因为一个节点可能对应多个命中结果，或者从 fail 链继承其他命中。

## 2.2. 构建 fail 指针

fail 指针用 BFS 构建。直觉是：父节点的 fail 已经确定后，子节点的 fail 就可以沿着父节点的 fail 往上找。

```java
void buildFailPointers() {
    Queue<Node> queue = new ArrayDeque<>();
    root.fail = root;

    for (Node child : root.children.values()) {
        child.fail = root;
        queue.offer(child);
    }

    while (!queue.isEmpty()) {
        Node parent = queue.poll();

        for (Map.Entry<Character, Node> entry : parent.children.entrySet()) {
            char c = entry.getKey();
            Node child = entry.getValue();

            Node fallback = parent.fail;
            while (fallback != root && !fallback.children.containsKey(c)) {
                fallback = fallback.fail;
            }

            if (fallback.children.containsKey(c)) {
                child.fail = fallback.children.get(c);
            } else {
                child.fail = root;
            }

            child.outputs.addAll(child.fail.outputs);
            queue.offer(child);
        }
    }
}
```

`child.outputs.addAll(child.fail.outputs)` 很重要：如果当前节点命中了长词，它的 fail 节点命中了短词，那么短词也应该被识别出来。

# 3. 匹配过程

匹配时只需要扫描文本一次：

```java
List<Match> match(String text) {
    List<Match> result = new ArrayList<>();
    Node cur = root;

    for (int i = 0; i < text.length(); i++) {
        char c = text.charAt(i);

        while (cur != root && !cur.children.containsKey(c)) {
            cur = cur.fail;
        }

        if (cur.children.containsKey(c)) {
            cur = cur.children.get(c);
        }

        for (String word : cur.outputs) {
            int start = i - word.length() + 1;
            result.add(new Match(start, i, word));
        }
    }

    return result;
}
```

注意这里的 `start = i - word.length() + 1` 只适合没有做跳字符、全半角、大小写等归一化的场景。如果做了文本归一化，工程上需要维护“归一化字符下标 -> 原始字符下标”的映射。

# 4. 复杂度

设：

- `L` 是所有模式串的总字符数。
- `N` 是待匹配文本长度。
- `Z` 是命中结果数量。

复杂度通常记为：

```text
构建：O(L)
匹配：O(N + Z)
空间：O(L)
```

实际工程里，空间复杂度虽然是 `O(L)`，但常数项很重要。节点对象、`HashMap`、字符装箱、输出列表都会带来额外内存开销。

# 5. 和其他算法的区别

| 方案 | 适合场景 | 不适合场景 |
|-----|----------|------------|
| `contains` 逐词匹配 | 词库很小、低频任务 | 大词库、高并发在线匹配 |
| KMP | 单个模式串匹配 | 一次匹配大量模式串 |
| Trie | 前缀匹配、自动补全 | 一次扫描找所有位置的多模式命中 |
| AC 自动机 | 大词库、多模式、短文本扫描 | 语义理解、模糊语义审核 |

可以这样记：

- **KMP**：一个词找一篇文章。
- **Trie**：很多词共享前缀，适合前缀查询。
- **AC 自动机**：很多词同时找一篇文章，而且文章只扫一遍。

# 6. 面试回答

如果面试官问 AC 自动机是什么，可以这样回答：

> AC 自动机本质是 Trie 树加 fail 指针，用来解决多模式字符串匹配。Trie 负责把多个模式串按前缀合并，fail 指针负责在当前路径匹配失败时跳到最长可复用后缀，避免文本指针回退。构建时先插入所有词，再 BFS 建 fail 指针；匹配时文本只扫描一遍，复杂度接近 `O(文本长度 + 命中数量)`。它很适合敏感词匹配、关键词扫描这类大词库短文本场景。

## 6.1. 常见追问

### 6.1.1. AC 自动机和 Trie 的区别是什么

Trie 主要解决前缀查询。AC 自动机在 Trie 上加 fail 指针，让匹配失败后可以跳到最长可复用后缀，因此能一次扫描文本找出多个模式串。

### 6.1.2. fail 指针为什么要 BFS 构建

因为子节点的 fail 依赖父节点的 fail。BFS 可以保证处理某个节点时，它父节点以及父节点的 fail 链已经处理完成。

### 6.1.3. 为什么匹配时文本不用回退

因为失败后的回退逻辑被编码到了 fail 指针里。文本指针继续向前，自动机状态通过 fail 指针跳转到可复用后缀状态。

### 6.1.4. 为什么还要记录 outputs

因为一个状态可能同时代表多个命中。例如匹配到 `she` 时，沿 fail 链还可能命中 `he`。把 fail 节点的 outputs 合并过来，可以在当前状态一次性拿到所有命中。
