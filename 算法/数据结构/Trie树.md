---
doc_id: e9f3a6c2b1
tags:
  - 数据结构/Trie
  - 算法/字符串匹配
aliases:
  - Trie
  - 前缀树
---

# 1. 为什么需要它

Trie 树，也叫**前缀树**，解决的是这样一类问题：有很多字符串，需要快速判断某个字符串是否存在，或者某个前缀下面有哪些字符串。

如果只存一个词，用 `HashSet` 就够了；但如果很多词共享前缀，Trie 会更自然。

例如：

```text
he
her
hers
his
```

这些词都以 `h` 开头，如果逐个字符串单独存储，会重复保存很多前缀。Trie 的思路是：**把公共前缀合并成一条路径**。

```text
root
└── h
    ├── e (he)
    │   └── r (her)
    │       └── s (hers)
    └── i
        └── s (his)
```

这样，查找一个词时，只需要沿着字符路径往下走。

## 1.1. 它适合什么问题

Trie 适合“前缀相关”的问题：

- 判断一个词是否存在。
- 判断是否存在某个前缀。
- 自动补全，例如输入 `app`，找出 `apple`、`application`。
- 字典树匹配，例如单词表、路由匹配、敏感词前缀扫描。
- 作为更复杂算法的基础，例如 [[AC自动机]]。

它不适合所有字符串问题。如果只是判断完整字符串是否存在，且不关心前缀，`HashSet` 往往更简单。

# 2. 基本结构

Trie 的每个节点代表一个前缀状态，而不是一个完整字符本身。

一个最小节点可以这样定义：

```java
class TrieNode {
    Map<Character, TrieNode> children = new HashMap<>();
    boolean end;
}
```

含义：

- `children`：从当前前缀继续走，下一个字符有哪些。
- `end`：当前路径是否刚好构成一个完整单词。

例如插入 `he` 和 `her`：

```text
root -> h -> e(end) -> r(end)
```

`e` 和 `r` 都是单词结尾，因为 `he` 和 `her` 都存在。

## 2.1. 为什么需要 end 标记

没有 `end` 标记，就无法区分“前缀存在”和“完整单词存在”。

例如 Trie 中有 `apple`：

```text
root -> a -> p -> p -> l -> e(end)
```

查询 `app` 时，路径存在，但 `app` 不是一个完整单词。只有走到 `e` 时，`end = true`，才说明 `apple` 存在。

# 3. 基本操作

Trie 常见操作有三个：插入、查完整词、查前缀。

## 3.1. 插入

```java
class Trie {
    private final TrieNode root = new TrieNode();

    public void insert(String word) {
        TrieNode cur = root;
        for (char c : word.toCharArray()) {
            cur = cur.children.computeIfAbsent(c, k -> new TrieNode());
        }
        cur.end = true;
    }
}
```

插入的过程就是沿着字符往下走。没有节点就新建，最后把末尾节点标记为完整单词。

## 3.2. 查询完整词

```java
public boolean search(String word) {
    TrieNode node = findNode(word);
    return node != null && node.end;
}
```

这里必须判断 `node.end`，不能只判断路径存在。

## 3.3. 查询前缀

```java
public boolean startsWith(String prefix) {
    return findNode(prefix) != null;
}

private TrieNode findNode(String s) {
    TrieNode cur = root;
    for (char c : s.toCharArray()) {
        cur = cur.children.get(c);
        if (cur == null) {
            return null;
        }
    }
    return cur;
}
```

查前缀只要求路径存在，不要求末尾节点是完整单词。

# 4. 复杂度

设 `L` 是字符串长度。

| 操作 | 时间复杂度 | 说明 |
|-----|------------|------|
| 插入 | `O(L)` | 每个字符走一步 |
| 查询完整词 | `O(L)` | 每个字符走一步 |
| 查询前缀 | `O(L)` | 每个字符走一步 |
| 空间 | `O(所有字符串总字符数)` | 共享前缀会减少实际节点数 |

Trie 的查询复杂度和词库大小无关，只和输入字符串长度有关。这是它在前缀匹配场景里的优势。

# 5. 和 HashSet 的区别

| 维度 | HashSet | Trie |
|-----|---------|------|
| 查完整词 | 很适合 | 也适合 |
| 查前缀 | 不擅长 | 很适合 |
| 自动补全 | 不擅长 | 很适合 |
| 空间 | 通常更省对象 | 节点较多，可能更占内存 |
| 实现复杂度 | 简单 | 稍复杂 |

如果只问“这个词在不在”，优先考虑 `HashSet`。如果问题里出现“前缀、补全、字典序、多词匹配的基础结构”，就要想到 Trie。

# 6. 工程注意点

## 6.1. 子节点存储方式

`children` 可以有不同实现：

```java
Map<Character, TrieNode> children;
TrieNode[] children = new TrieNode[26];
```

选择取决于字符集：

- 如果只处理小写英文字母，数组更快。
- 如果处理中文、大小写、符号，`Map` 更灵活。
- 如果词库很大，要关注对象数量和内存占用。

## 6.2. 删除单词

删除比插入复杂，因为要判断节点是否还能被其他单词复用。

例如 Trie 中有 `he` 和 `her`，删除 `he` 时不能删掉 `h -> e` 这条路径，因为 `her` 还要用它。通常做法是：

- 先把末尾节点 `end` 置为 `false`。
- 如果某些节点不再被任何单词使用，再从下往上清理。

面试里如果没有要求删除，一般不用主动展开。

## 6.3. 前缀枚举

自动补全类问题通常是：

1. 先找到前缀对应的节点。
2. 从这个节点 DFS，把下面所有 `end = true` 的路径收集出来。

如果要返回 Top N，还可以在节点里维护词频、热度或排序信息。

# 7. 和 AC 自动机的关系

[[AC自动机]] 是在 Trie 上增加了 **fail 指针**。

Trie 只知道“当前前缀往下还能走哪些字符”。如果匹配失败，它不知道该跳到哪里，只能回到 root 或换起点重新匹配。

AC 自动机通过 fail 指针告诉每个节点：当前路径走不通时，应该跳到哪个最长可复用后缀继续匹配。因此 AC 自动机可以用一次扫描完成多模式匹配。

一句话：

> Trie 负责组织词库前缀，AC 自动机负责让 Trie 在文本扫描时不回退。

# 8. 面试回答

如果面试官问 Trie 是什么，可以这样回答：

> Trie 是前缀树，用来存储一组字符串。它把多个字符串的公共前缀合并成路径，所以插入、查询完整词、查询前缀的复杂度都是 `O(字符串长度)`，和词库规模无关。它适合前缀查询、自动补全、字典匹配，也常作为 AC 自动机的基础结构。工程上要根据字符集选择数组或 Map 存子节点，并关注大词库下的内存占用。

## 8.1. 常见追问

### 8.1.1. 为什么 Trie 查找和词库大小无关

因为查找时只沿着输入字符串的字符路径走，每个字符最多访问一个节点，不需要遍历整个词库。

### 8.1.2. 为什么需要 end 标记

因为路径存在只能说明某个前缀存在，不能说明完整单词存在。`app` 是 `apple` 的前缀，但不一定是词库里的完整词。

### 8.1.3. Trie 一定比 HashSet 好吗

不是。如果只做完整词查询，HashSet 更简单。Trie 的优势在前缀查询、自动补全、字典序枚举和作为多模式匹配基础结构。
