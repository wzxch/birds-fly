---
doc_id: e6ee40bb10
---

# 1. 索引基础原理

## 1.1. B+树数据结构

MySQL InnoDB 使用 B+树作为索引的底层数据结构。

**B+树核心特性：**

- **多路平衡树**：每个节点可以有多个子节点，降低树的高度
- **数据只存叶子节点**：非叶子节点只存储键值和指针，叶子节点存储完整数据（聚簇索引）或主键值（二级索引）
- **叶子节点有序链表连接**：支持高效的范围查询和顺序遍历
- **页为单位存储**：默认每页 16KB，是磁盘 I/O 的最小单位

**为什么是 B+树而不是二叉树或哈希：**

| 数据结构 | 优点 | 缺点 | 适用场景 |
|---------|------|------|---------|
| 哈希 | 等值查询 O(1) | 不支持范围查询、不能排序 | Memory 引擎、自适应哈希索引 |
| 二叉树 | 实现简单 | 数据量大时树太高，磁盘 I/O 多 | 内存数据 |
| B 树 | 降低树高 | 非叶子节点也存数据，同样空间存储的键值少 | 部分数据库 |
| **B+树** | 叶子节点存数据、支持顺序访问、树更矮 | 实现稍复杂 | **InnoDB 默认索引结构** |

## 1.2. InnoDB 数据页结构

**页（Page）是 InnoDB 存储的基本单位，默认 16KB。**

页的内部结构：

```
+-----------------+
| File Header     |  -- 文件头，记录页号、上下页指针等
+-----------------+
| Page Header     |  -- 页头，记录页内记录数、空闲空间等
+-----------------+
| Infimum         |  -- 虚拟最小记录
+-----------------+
| User Records    |  -- 用户数据记录（按主键有序排列）
| ...             |
+-----------------+
| Supremum        |  -- 虚拟最大记录
+-----------------+
| Page Directory  |  -- 页目录，加速页内查找（类似跳表）
+-----------------+
| File Trailer    |  -- 文件尾，校验和
+-----------------+
```

**页目录（Page Directory）作用：**
- 将页内记录分组，每组约 4-8 条记录
- 记录每组的最后一条记录的偏移量
- 查找时先用二分法定位到组，再组内遍历，提高效率

## 1.3. Buffer Pool 与索引缓存

**Buffer Pool 是 InnoDB 的内存缓存区，用于缓存数据页和索引页。**

```sql
-- 查看 Buffer Pool 大小（默认 128MB，生产建议设置为物理内存的 50-70%）
SHOW VARIABLES LIKE 'innodb_buffer_pool_size';
```

**索引查询的内存 vs 磁盘流程：**

1. **索引在 Buffer Pool 中**：直接从内存读取，微秒级延迟
2. **索引不在 Buffer Pool 中**：从磁盘读取页到 Buffer Pool，毫秒级延迟
3. **Buffer Pool 满了**：使用 LRU 算法淘汰不常用的页

# 2. 索引分类

## 2.1. 聚簇索引（Clustered Index）
将数据存储和索引放到了一起，找到索引也就找到了数据。

**特点：**

- 数据与索引合一：聚簇索引的叶子节点直接包含行数据，而不是指向数据的指针
- 逻辑顺序存储：表中的数据按照聚簇索引的键值顺序存储在数据页中
- 唯一性：每个表只能有一个聚簇索引

**Innodb中的聚簇索引**

- 在MySQL的InnoDB中，主键自动成为聚簇索引
- 如果没有主键，InnoDB会选择一个唯一非空索引代替
- 如果都没有，InnoDB会创建一个隐藏的聚簇索引

## 2.2. 二级索引（Secondary Index / 非聚簇索引）

**二级索引的叶子节点不存储完整行数据，而是存储主键值。**

```
二级索引结构示例（索引：idx_name）：

        [Alice]       [Bob]
       /        \     /      \
   [Alice]    [Bob]  [Carol] [David]

叶子节点存储：
- name: Alice, 主键: 100
- name: Bob, 主键: 101
- name: Carol, 主键: 102
```

**二级索引查询流程（回表操作）：**

```sql
SELECT * FROM users WHERE name = 'Alice';
```

1. 在二级索引 `idx_name` 中找到 `name='Alice'` 的记录，获取主键值 100
2. 拿着主键值 100 去聚簇索引中查找完整行数据
3. 这个第二步称为**回表（Lookup）**

**覆盖索引（Covering Index）避免回表：**

```sql
-- 只需要 name 和 age，而 (name, age) 是联合索引
SELECT name, age FROM users WHERE name = 'Alice';
-- 直接在二级索引中获取所有需要的数据，无需回表
```

**聚簇索引 vs 二级索引对比：**

| 特性 | 聚簇索引 | 二级索引 |
|-----|---------|---------|
| 叶子节点存储 | 完整行数据 | 主键值 |
| 每张表数量 | 只能有 1 个 | 可以有多个 |
| 查询方式 | 直接定位数据 | 可能需要回表 |
| 插入性能 | 需要按主键排序插入 | 只需维护索引结构 |
| 占用空间 | 数据即索引 | 额外存储索引数据 |

## 2.3. 主键形态对写入性能的影响

理解 InnoDB 主键性能时，不要只看“主键是否唯一”，还要看这个主键在 B+树里的**插入顺序**和**存储体积**。

InnoDB 的表数据按聚簇索引组织，而主键默认就是聚簇索引。也就是说，插入一行数据并不是简单地把记录放到文件末尾，而是要按照主键顺序放进 B+树叶子页中。

### 2.3.1. 自增主键为什么快

自增 `BIGINT` 主键通常是趋势递增的：

```text
1, 2, 3, 4, 5, 6 ...
```

新记录大多插入到聚簇索引最右侧叶子页。这个过程接近顺序追加：

1. 热点集中在右侧少量数据页，Buffer Pool 命中率高
2. 页内记录移动少，页分裂相对少
3. 磁盘写入更接近顺序写，写放大较小
4. `BIGINT` 只有 8 字节，聚簇索引和二级索引都更紧凑

所以自增主键的优势不是“数字类型天然快”，而是它同时满足了两个条件：**有序**和**短小**。

### 2.3.2. 随机 UUID 为什么慢

Java `UUID.randomUUID()` 生成的是 128 bit UUID，本体是 16 字节；转成字符串后通常是 36 个字符：

```text
550e8400-e29b-41d4-a716-446655440000
```

如果把随机 UUID 直接作为 InnoDB 主键，新的主键值会随机落到 B+树的不同位置。它不像自增主键那样总是追加到最右侧，而是可能插入到任意叶子页。

这会带来几个连锁影响：

1. **缓存命中变差**：自增主键主要反复访问右侧热点页；随机 UUID 会频繁访问分散的数据页，Buffer Pool 更容易发生换入换出
2. **页分裂增加**：随机插入可能落到已经接近满的页中，InnoDB 需要拆分页、移动记录、维护页链表和上层索引节点
3. **写放大更明显**：一次逻辑插入可能变成多个数据页、索引页的修改，还可能触发更多 redo log 和脏页刷盘
4. **范围局部性变差**：相邻插入的数据在主键顺序上不相邻，后续按主键范围扫描或批量处理时局部性更差

可以把它理解为：自增主键是在 B+树右边“排队追加”，随机 UUID 是在整棵树里“到处插队”。B+树能处理这种插入，但处理成本更高。

### 2.3.3. UUID 体积也会放大索引

UUID 的另一个问题是体积。常见主键存储方式对比如下：

| 主键类型 | 典型大小 | 特点 |
|---------|---------|------|
| `BIGINT` | 8 字节 | 短小、递增、索引最紧凑 |
| `BINARY(16)` | 16 字节 | 保存 UUID 原始二进制，比字符串紧凑 |
| `CHAR(36)` | 36 字节 | 保存带连字符 UUID，可读但占空间大 |
| `VARCHAR(64)` | 取决于实际字符和字符集 | 存 UUID 字符串通常约 36 字节内容，再加长度开销 |

如果字符集是 `utf8mb4`，`VARCHAR(64)` 的最大空间不是 64 字节，而是最多 `64 * 4 = 256` 字节。但 UUID 字符串只包含数字、字母和连字符，这些都是 ASCII 字符，在 `utf8mb4` 下通常每个字符仍然只占 1 字节。因此存一个标准 UUID 字符串，内容本身通常是 36 字节，不是固定 128 bit，也不是固定 64 字节。

这里要区分三个层次：

1. UUID 本体：128 bit，也就是 16 字节
2. UUID 文本：32 个十六进制字符 + 4 个连字符，共 36 个字符
3. Java `String` 内存表示：和 MySQL 落库后的字节数不是一回事

主键变大不只影响聚簇索引。InnoDB 的二级索引叶子节点保存的是“二级索引列 + 主键值”，所以主键越大，每一个二级索引都会跟着变大。表上的二级索引越多，UUID 主键带来的空间放大越明显。

### 2.3.4. 更推荐的选择

如果业务不要求分布式全局唯一，优先使用自增 `BIGINT` 或应用层生成的趋势递增 `BIGINT`，例如雪花算法 ID。

如果必须使用 UUID，优先考虑：

```sql
id BINARY(16) PRIMARY KEY
```

并尽量使用时间有序或趋势递增的 UUID 变体，例如 UUIDv7、ULID，或者 MySQL 中配合 `UUID_TO_BIN(uuid, 1)` 调整字节顺序，降低随机插入导致的页分裂。

最终判断可以简化为一句话：

> 随机 UUID 做主键性能较差，核心原因是“随机”破坏了聚簇索引的顺序插入优势，“较大”又放大了聚簇索引和二级索引的存储成本。

## 2.4. 索引类型总结

### 2.4.1. 按功能分类

| 类型 | 特点 | 使用场景 |
|-----|------|---------|
| **主键索引** | 非空唯一，自动聚簇 | 表的主键 |
| **唯一索引** | 值不能重复，允许 NULL | 业务唯一约束（如手机号） |
| **普通索引** | 无特殊约束 | 普通查询优化 |
| **前缀索引** | 只索引字符串的前 N 个字符 | 长字符串字段（如 VARCHAR(255)） |
| **全文索引** | 支持全文检索 | 大文本搜索 |

### 2.4.2. 前缀索引的使用

```sql
-- 创建前缀索引，只索引 email 的前 10 个字符
CREATE INDEX idx_email_prefix ON users(email(10));

-- 选择合适的前缀长度：区分度 > 95%
SELECT
    COUNT(DISTINCT LEFT(email, 6)) / COUNT(DISTINCT email) as distinct_6,
    COUNT(DISTINCT LEFT(email, 10)) / COUNT(DISTINCT email) as distinct_10,
    COUNT(DISTINCT LEFT(email, 15)) / COUNT(DISTINCT email) as distinct_15
FROM users;
```

# 3. 联合索引与最左前缀原则

## 3.1. 最左前缀匹配原则

**联合索引（Composite Index）的匹配必须从最左列开始，且不能跳过中间列。**

```sql
-- 创建联合索引 (a, b, c)
CREATE INDEX idx_abc ON table_name(a, b, c);

-- 以下查询能使用索引：
WHERE a = 1                    -- 使用 a
WHERE a = 1 AND b = 2          -- 使用 a, b
WHERE a = 1 AND b = 2 AND c = 3 -- 使用 a, b, c
WHERE a = 1 AND c = 3          -- 只使用 a，c 不走索引
WHERE a = 1 AND b > 2 AND c = 3 -- 使用 a, b，c 不走索引（b 是范围查询）

-- 以下查询不能使用索引：
WHERE b = 2                    -- 缺少 a
WHERE b = 2 AND c = 3          -- 缺少 a
WHERE c = 3                    -- 缺少 a, b
```

**原理说明：**
联合索引在 B+树中是按列顺序排序的，先按 a 排序，a 相同再按 b 排序，b 相同再按 c 排序。如果跳过 a 直接查 b，索引树无法确定从哪里开始查找。

## 3.2. 索引失效的常见场景

```sql
-- 1. 使用函数或表达式
WHERE YEAR(create_time) = 2024    -- 失效
WHERE create_time >= '2024-01-01' AND create_time < '2025-01-01' -- 有效

-- 2. 隐式类型转换
WHERE phone = 13800138000         -- phone 是 VARCHAR，会失效
WHERE phone = '13800138000'       -- 有效

-- 3. LIKE 以 % 开头
WHERE name LIKE '%abc'            -- 失效
WHERE name LIKE 'abc%'            -- 有效（使用前缀索引）
WHERE name LIKE '%abc%'           -- 失效

-- 4. OR 条件中部分列无索引
WHERE a = 1 OR b = 2              -- 如果 b 无索引，可能全表扫描

-- 5. 不等于、NOT IN（大部分情况）
WHERE status != 1                 -- 可能失效
WHERE id NOT IN (1,2,3)          -- 可能失效

-- 6. IS NULL 和 IS NOT NULL（视情况）
-- 如果列大部分为 NULL，IS NULL 可能用索引；反之亦然

-- 7. 索引列参与计算
WHERE id + 1 = 100                -- 失效
WHERE id = 99                     -- 有效
```

## 3.3. 索引设计原则

1. **区分度高的列优先**：区分度 = 不同值数 / 总行数，接近 1 最好
2. **最左前缀原则设计联合索引**：把等值查询列放前面，范围查询列放后面
3. **避免冗余索引**：已有 (a,b) 索引，就不需要单独的 (a) 索引
4. **考虑覆盖索引**：减少回表次数
5. **控制索引数量**：单表索引不超过 5-6 个，过多影响写入性能
6. **小表不必建索引**：数据量小的表，全表扫描可能更快

# 4. MySQL的查询优化技术

## 4.1. 索引合并(Index Merge)机制
索引合并是MySQL优化器的一种查询优化技术，它允许对单个表的查询同时使用多个索引，然后将这些索引的结果进行合并。

- 通常不如一个设计良好的复合索引高效
- 可能需要多次回表操作

### 4.1.1. 支持的三种算法
#### (1) Index Merge Intersection(交集合并)
```sql
SELECT * FROM table WHERE index1_col = 1 AND index2_col = 2;
```

- 同时使用index1和index2两个索引
- 取两个索引结果集的交集
- 要求所有使用的索引都是等值条件

#### (2) Index Merge Union(并集合并)
```sql
SELECT * FROM table WHERE index1_col = 1 OR index2_col = 2;
```

- 同时使用index1和index2两个索引
- 取两个索引结果集的并集
- 适用于OR条件的查询

#### (3) Index Merge Sort-Union(排序并集合并)
```sql
SELECT * FROM table WHERE index1_col < 10 OR index2_col > 100;
```

- 对各个索引结果先按主键排序再合并
- 处理非等值条件(如范围查询)的OR操作

### 4.1.2. 执行计划表现
在EXPLAIN输出中：

- `type`列显示为`index_merge`
- `Extra`列显示具体合并类型：
    - `Using intersect(...)`
    - `Using union(...)`
    - `Using sort_union(...)`

## 4.2. 优化器成本模型
MySQL优化器基于成本模型而非实际执行时间做决策，优化器在生成执行计划时：

- 不会实际执行查询来测量时间
- 而是基于内部计算公式预估每个可能执行计划的"成本"
- 选择预估成本最低的执行计划

### 4.2.1. 成本模型组成要素
优化器主要考虑以下成本因素：

#### (1) I/O成本
- 从磁盘读取数据页的成本
- 随机I/O比顺序I/O成本高
- 包含：
    - 读取索引页的成本
    - 回表读取数据页的成本

#### (2) CPU成本
- 处理WHERE条件判断
- 排序操作
- 聚合计算
- 行记录比较等

#### (3) 内存使用成本
- 排序缓冲区
- 连接缓冲区
- 临时表等

### 4.2.2. 成本估算的局限性
由于是基于模型估算，可能导致：

#### (1) 低估某些成本
- 随机I/O的实际延迟可能被低估
- 网络传输成本未被计入(对于远程数据库)
- 缓存命中率影响未被充分考虑

#### (2) 统计信息不准确
- 表统计信息过期
- 索引选择性估算偏差
- 数据分布不均匀但统计信息未能反映

#### (3) 模型简化假设
- 假设I/O是查询主要瓶颈(对CPU密集型查询不准确)
- 不考虑并发查询的资源竞争

# 5. 执行计划

## 5.1. 获取执行计划
```sql
EXPLAIN SELECT * FROM users WHERE age > 25 AND name LIKE '张%';
-- 或
EXPLAIN FORMAT=JSON SELECT * FROM users WHERE age > 25 AND name LIKE '张%';
```

## 5.2. 执行计划核心字段
### 5.2.1. type列（访问类型，性能从优到劣排序）
system：系统表，只有一行记录

const：通过主键或唯一索引等值查询

**eq_ref：关联查询中主键或唯一索引关联**

**ref：非唯一索引等值查询**

**range：索引范围扫描**

index：全索引扫描

ALL：全表扫描

通常希望看到const、eq_ref、ref，避免ALL

### 5.2.2. key列
实际使用的索引，NULL表示未使用索引

### 5.2.3. rows列
MySQL估计需要检查的行数，重要成本指标

### 5.2.4. filtered列
表示存储引擎返回的数据在Server层过滤后，剩余多少百分比

### 5.2.5. Extra列（重要提示信息）
**Using index：覆盖索引，无需回表**

**Using where：Server层过滤**

Using temporary：使用临时表

Using filesort：额外排序操作

**Using index condition：使用索引条件下推(ICP)**

## 5.3. 执行成本评估
### 5.3.1. 定性评估
-检查是否使用了合适的索引(type列)
-检查是否有全表扫描(ALL)或全索引扫描(index)
-检查是否有高成本操作(filesort/temporary)

### 5.3.2. 定量评估
- 关注`rows × filtered`的乘积，表示预估返回给客户端的行数
- 对比不同执行计划的rows值
- rows值占表总行数比例较高时需警惕

# 6. 使用索引的奇淫技巧

## 6.1. 组合索引的最佳方式ESR原则
1. 精准匹配（Equals）放前面
2. 排序（Sort）放中间
3. 范围查询（Range）放最后

![ESR原则](/img/mysql_index_esr.png)


- 如果范围匹配放中间，会导致索引无法用于排序，可能触发filesort操作

## 6.2. 三星索引原则
- 一星：WHERE子句中的列形成索引的最左前缀
- 二星：ORDER BY子句的列顺序与索引顺序一致
- 三星：查询的所有列都包含在索引中(覆盖索引)

## 6.3. 索引条件下推(ICP-Index Condition Pushdown)
- MySQL 5.6+特性，将WHERE条件推到存储引擎层处理
- 减少回表操作，提高查询效率
- 假设有表`users`和联合索引`idx_name_age(name, age)`：

```sql
-- ICP典型使用场景
SELECT * FROM users WHERE name LIKE '张%' AND age = 25;
```

在没有ICP时，存储引擎会找到所有`name LIKE '张%'`的记录（回表），然后Server层再过滤`age = 25`。有ICP时，存储引擎会同时检查`age = 25`的条件。

### 6.3.1. 传统处理方式 vs ICP处理方式
**传统方式（无ICP）：**

1. 存储引擎通过索引定位到符合条件的记录位置
2. 将这些记录全部返回给Server层
3. Server层根据WHERE条件过滤这些记录

**ICP方式：**

1. 存储引擎通过索引定位到记录位置
2. 在存储引擎层就检查WHERE条件中可以使用索引的部分
3. 只将真正符合条件的记录返回给Server层

### 6.3.2. 适用场景和限制
**适用场景：**

- 范围查询：如`WHERE a > 10 AND b = 20`，其中a是索引前导列
- 多列索引：联合索引中非最左列的条件判断
- LIKE查询：如`WHERE name LIKE '张%' AND age = 30`

**限制：**

- 仅适用于二级索引（非聚簇索引）
- 适用于range、ref、eq_ref和ref_or_null访问方法
- 子查询和存储函数条件不能下推

### 6.3.3. 如何确认使用了ICP
```sql
EXPLAIN SELECT * FROM users WHERE name LIKE '张%' AND age = 25;
```

如果Extra列显示`Using index condition`，则表示使用了ICP。

## 6.4. 强制指定索引
### 6.4.1. 强制指定索引的语法
MySQL提供了两种强制使用索引的方式：

- 使用FORCE INDEX

```sql
SELECT * FROM table_name FORCE INDEX (index_name) WHERE ...;
```

- 使用USE INDEX（建议优化器优先使用指定索引，但优化器仍可能选择其他索引）

```sql
SELECT * FROM table_name USE INDEX (index_name) WHERE ...;
```

- 忽略特定索引（强制不使用）

```sql
SELECT * FROM table_name IGNORE INDEX (index_name) WHERE ...;
```

### 6.4.2. 何时需要强制指定索引
- 优化器选择了次优索引时
	- **优化器可能因统计信息不准确而选择错误索引**
	- **优化器可能高估了某个索引的选择性**
* 特定查询模式需要特殊处理
	- 报表查询需要稳定的执行计划
	- **分页查询需要特定索引避免filesort**
	- 你知道某些索引在特定查询条件下表现更好
* 处理索引合并问题
	* 优化器错误地使用了Index Merge优化，而你知道单个索引更高效时
* 对于大表查询，当优化器意外选择了全表扫描而非可用索引时
# 7. 索引优化实战案例

## 7.1. 案例1：慢查询优化全流程

**场景**：用户表 `users` 有 1000 万数据，查询最近7天注册的用户并按注册时间排序，页面加载需要 5 秒。

```sql
-- 原始慢查询
SELECT * FROM users
WHERE create_time > DATE_SUB(NOW(), INTERVAL 7 DAY)
ORDER BY create_time DESC
LIMIT 20;
```

**优化步骤：**

**Step 1：查看执行计划**
```sql
EXPLAIN SELECT * FROM users WHERE create_time > '2024-01-01' ORDER BY create_time DESC LIMIT 20;
```

发现：
- type: ALL（全表扫描）
- rows: 10000000（扫描所有行）
- Extra: Using where; Using filesort

**Step 2：分析原因**
1. `create_time` 没有索引，导致全表扫描
2. `ORDER BY create_time DESC` 需要排序操作（filesort）

**Step 3：创建索引**
```sql
-- 为查询条件和排序字段创建索引
CREATE INDEX idx_create_time ON users(create_time);
```

**Step 4：再次查看执行计划**
- type: range（索引范围扫描）
- key: idx_create_time
- rows: 10000（预估扫描行数大幅降低）
- Extra: Using where; Using filesort

> **注意**：此处仍有 `Using filesort`，原因是查询使用 `DESC` 降序，而索引默认是 `ASC` 升序，方向不匹配导致需要额外排序。MySQL 8.0 之前无法避免。如需解决，可以：
> 1. 业务允许的话，查询改为 `ORDER BY create_time ASC`
> 2. 或 MySQL 8.0+ 创建降序索引，但需注意范围查询与排序方向的权衡（见下文）

**Step 5：进一步优化（覆盖索引）**
如果查询的字段不多，可以创建覆盖索引避免回表：
```sql
-- 假设只需要 id, username, email（id 是主键，会自动包含在二级索引中）
CREATE INDEX idx_create_time_cover ON users(create_time, username, email);

-- 修改查询，只取需要的字段
SELECT id, username, email FROM users
WHERE create_time > DATE_SUB(NOW(), INTERVAL 7 DAY)
ORDER BY create_time DESC
LIMIT 20;
```

结果：
- Extra: `Using index; Using filesort`
- **覆盖索引**：`Using index` 表示无需回表，直接在索引中获取所有数据
- **仍有排序**：`Using filesort` 仍然存在，因为索引是升序，查询是降序

**关于降序索引的权衡**

MySQL 8.0+ 支持降序索引：
```sql
CREATE INDEX idx_time_desc ON users(create_time DESC, username, email);
```

但这会引入新的问题：

| 索引类型 | 范围查询 `WHERE create_time > ?` | 排序 `ORDER BY create_time DESC` | 适用场景 |
|---------|-------------------------------|--------------------------------|---------|
| `(create_time ASC)` | ✅ 高效（直接定位起点） | ❌ 需要 filesort | 范围查询为主 |
| `(create_time DESC)` | ❌ 不友好（难以定位起点） | ✅ 无需 filesort | 无范围条件，纯排序 |

**结论**：对于 `WHERE range + ORDER BY` 混合场景，通常选择升序索引接受 filesort 更优，因为范围查询的性能收益通常大于避免 filesort。

## 7.2. 案例2：联合索引设计优化

**场景**：订单表 `orders` 经常有以下查询：

```sql
-- 查询1：按用户查订单
SELECT * FROM orders WHERE user_id = 100;

-- 查询2：按状态查订单（状态只有几种，区分度低）
SELECT * FROM orders WHERE status = 1;

-- 查询3：按用户和状态查订单
SELECT * FROM orders WHERE user_id = 100 AND status = 1;

-- 查询4：按用户查订单并按时间排序
SELECT * FROM orders WHERE user_id = 100 ORDER BY create_time DESC;
```

**问题分析：**

1. 单独给 `user_id` 和 `status` 建索引，查询3可能用不上联合索引
2. `status` 区分度低，单独建索引意义不大
3. ORDER BY create_time 可能触发 filesort

**优化方案：**

```sql
-- 方案1：针对查询1、3、4
CREATE INDEX idx_user_status_time ON orders(user_id, status, create_time);

-- 方案2：如果查询4最频繁，按 ESR 原则调整顺序
CREATE INDEX idx_user_time_status ON orders(user_id, create_time, status);
```

**方案选择分析：**

- 方案1：`user_id = 100 AND status = 1` 能快速定位，但 `ORDER BY create_time` 不走索引
- 方案2：`user_id = 100` 走索引，create_time 有序，自然支持 ORDER BY，也能覆盖 `status` 的过滤

**最终选择方案2**，因为：
1. 方案2 同时支持查询1、3、4
2. 方案2 避免 filesort
3. 对于查询3，虽然 status 是索引第三列，但前导列 user_id 能大幅缩小范围

---

## 7.3. 案例3：分页深度优化

**场景**：百万级数据的分页查询，越往后越慢。

```sql
-- 原始查询（页码大时极慢）
SELECT * FROM articles WHERE category_id = 5 ORDER BY id DESC LIMIT 1000000, 20;
```

**问题分析：**

即使 `category_id` 有索引，MySQL 也需要扫描 1000020 行，然后丢弃前 1000000 行。

**优化方案1：延迟关联（Deferred Join）**

```sql
-- 先查出需要的 id
SELECT id FROM articles
WHERE category_id = 5
ORDER BY id DESC
LIMIT 1000000, 20;

-- 再用 id 关联查完整数据（使用覆盖索引避免回表）
SELECT a.* FROM articles a
INNER JOIN (
    SELECT id FROM articles
    WHERE category_id = 5
    ORDER BY id DESC
    LIMIT 1000000, 20
) tmp ON a.id = tmp.id;
```

**优化方案2：记住上一页的位置**

```sql
-- 前端记住上一页最后一条的 id
SELECT * FROM articles
WHERE category_id = 5 AND id < 上一页最后一条的id
ORDER BY id DESC
LIMIT 20;
```

复杂度从 O(N) 降到 O(1)。

---

## 7.4. 案例4：索引失效排查

**场景**：有索引但查询还是慢。

```sql
-- 表结构
CREATE TABLE logs (
    id BIGINT PRIMARY KEY,
    user_id VARCHAR(32),
    action VARCHAR(50),
    create_time DATETIME,
    INDEX idx_user_id (user_id),
    INDEX idx_create_time (create_time)
);

-- 慢查询
SELECT * FROM logs WHERE user_id = 12345;
```

**排查过程：**

**Step 1：查看执行计划**
```sql
EXPLAIN SELECT * FROM logs WHERE user_id = 12345;
```

发现：
- type: ALL（全表扫描）
- possible_keys: idx_user_id
- key: NULL

**Step 2：分析原因**

`user_id` 是 VARCHAR，但查询时传入的是数字 12345，发生**隐式类型转换**。

```sql
-- 实际执行的 SQL 相当于
SELECT * FROM logs WHERE CAST(user_id AS UNSIGNED) = 12345;
```

对索引列使用函数，导致索引失效。

**Step 3：修复**
```sql
-- 传入正确的类型
SELECT * FROM logs WHERE user_id = '12345';
```

---

## 7.5. 案例5：统计信息与索引选择

**场景**：表有 1000 万数据，查询某状态的记录（该状态只有 1% 的数据）。

```sql
SELECT * FROM orders WHERE status = 9;  -- status=9 的数据约 10 万条
```

**问题：**
执行计划显示全表扫描，但明明 status 列有索引。

**原因：**
MySQL 优化器认为走索引后回表的成本 > 直接全表扫描的成本。

**解决方案：**

**方案1：强制使用索引（临时）**
```sql
SELECT * FROM orders FORCE INDEX(idx_status) WHERE status = 9;
```

**方案2：覆盖索引（推荐）**
```sql
-- 只查询索引包含的字段
SELECT status, create_time FROM orders WHERE status = 9;
-- 或创建覆盖索引
CREATE INDEX idx_status_cover ON orders(status, user_id, amount);
SELECT user_id, amount FROM orders WHERE status = 9;
```

**方案3：更新统计信息**
```sql
ANALYZE TABLE orders;
```

## 7.6. 案例6：冗余索引识别与清理

**问题**：索引过多影响写入性能。

```sql
-- 表上有以下索引
INDEX idx_a (a)
INDEX idx_ab (a, b)
INDEX idx_abc (a, b, c)
```

**分析：**
- `idx_a` 是冗余的，因为 `idx_ab` 和 `idx_abc` 都能满足 a 的查询
- 如果 `idx_abc` 使用频繁，`idx_ab` 也可能是冗余的

**识别冗余索引的 SQL：**
```sql
SELECT
    t.TABLE_SCHEMA,
    t.TABLE_NAME,
    s.INDEX_NAME,
    s.SEQ_IN_INDEX,
    s.COLUMN_NAME
FROM information_schema.STATISTICS s
JOIN information_schema.TABLES t
    ON s.TABLE_SCHEMA = t.TABLE_SCHEMA
    AND s.TABLE_NAME = t.TABLE_NAME
WHERE t.TABLE_SCHEMA = 'your_database'
ORDER BY t.TABLE_NAME, s.INDEX_NAME, s.SEQ_IN_INDEX;
```

**清理原则：**
1. 保留最完整的联合索引（如保留 idx_abc，删除 idx_a 和 idx_ab）
2. 检查慢查询日志，确认被删除的索引确实没有被使用

## 7.7. 案例7：大数据量下的索引维护

**场景**：给 5000 万数据的表在线加索引。

**问题：**
```sql
-- 直接创建索引会锁表，业务不可用
CREATE INDEX idx_name ON big_table(name);  -- 风险极高！
```

**解决方案（使用 pt-online-schema-change）：**

```bash
# Percona Toolkit 的在线 DDL 工具
pt-online-schema-change \
    --alter "ADD INDEX idx_name (name)" \
    --execute \
    D=database,t=big_table
```

**原理：**
1. 创建空的新表，结构与原表相同，加上新索引
2. 创建触发器，同步原表的增量数据到新表
3. 分批复制原表数据到新表（chunk 方式，不锁表）
4. 复制完成后，原子性 rename 表

**MySQL 8.0+ 的 INSTANT ALGORITHM：**
```sql
-- 部分 DDL 操作支持瞬间完成
ALTER TABLE big_table ADD INDEX idx_name (name), ALGORITHM=INSTANT;
```

# 8. 索引相关面试高频题

## 8.1. Q1：InnoDB 为什么用 B+树而不是 B 树？

**答案要点：**
1. B+树非叶子节点不存数据，同样空间能存更多键值，树更矮，I/O 更少
2. B+树叶子节点有序链表连接，范围查询只需遍历叶子节点
3. B 树的数据分散在各层，范围查询需要跨层访问

## 8.2. Q2：聚簇索引和非聚簇索引的区别？

**答案要点：**
1. 聚簇索引叶子节点存完整数据，非聚簇索引叶子节点存主键值
2. 一张表只能有一个聚簇索引，可以有多个非聚簇索引
3. 非聚簇索引查询可能需要回表（除非覆盖索引）

## 8.3. Q3：什么情况下索引会失效？

**答案要点：**
1. 对索引列使用函数或表达式
2. 隐式类型转换
3. LIKE 以 % 开头
4. OR 条件部分列无索引
5. 不满足最左前缀原则
6. 全表扫描成本低于索引时优化器放弃索引

## 8.4. Q4：如何设计一个高效的联合索引？

**答案要点：**
1. ESR 原则：Equals 等值在前，Sort 排序居中，Range 范围在后
2. 区分度高的列优先
3. 考虑覆盖索引减少回表
4. 避免冗余索引

## 8.5. Q5：MySQL 优化器如何选择索引？

**答案要点：**
1. 基于成本模型（CBO）而非规则（RBO）
2. 成本包含 I/O 成本、CPU 成本、内存成本
3. 依赖统计信息（表行数、索引区分度等）
4. 可能因统计信息不准选错索引，需要 ANALYZE TABLE 或强制索引
