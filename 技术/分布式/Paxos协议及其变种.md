---
doc_id: 4e96de3e67
---
# 1. 基本概念
Paxos 协议是一种经典的分布式共识算法，用于在不可靠的异步网络环境中，使多个节点就某个值（或决策）达成一致。它通过**两阶段提交（Phase 1 和 Phase 2）和多数派（Quorum）机制**来保证安全性，即使存在节点故障或网络延迟也能达成共识。

**常见使用场景：**

+ 分布式数据库中，多个副本需要同步同一个数据更新；
+ 分布式集群中，多个节点需要选举出唯一的主节点；
+ 分布式锁服务中，多个客户端需要竞争同一把锁。

# 2. 核心实现流程
## 2.1. 关键角色
+ Proposer：提出提案（Proposal，包含一个唯一编号和提议的值）。
+ Acceptor：接受或拒绝提案，存储已接受的提案（类似“投票者”）。
+ Learner：学习最终被选定的值（不参与投票）。

实践中，一个节点可以扮演多个角色。

## 2.2. 两阶段流程
### 2.2.1. Prepare阶段（Phase 1）
1. Proposer 选择一个**全局唯一**的提案编号 `n`，向所有 Acceptor 发送 `Prepare(n)` 请求。
2. Acceptor 收到 `Prepare(n)` 后，有两种情况：

    **情况一：承诺（Promise）**
    - 条件：`n > max_promised_n`（即 `n` 大于该 Acceptor 之前已 Promise 的最大编号）。
    - 行为：更新 `max_promised_n = n`，承诺不再 Accept 编号 `< n` 的提案。
    - 返回内容：
        * 已 Accept 的最高编号提案 `(n_accepted, v_accepted)`（如果有）
        * Promise 确认

    **情况二：拒绝（Reject）**
    - 条件：`n < max_promised_n`
    - 行为：拒绝该 Prepare 请求。
    - 返回内容（工程优化）：
        * 当前 `max_promised_n`（让 Proposer 知道需要多大的编号才能成功）。
        * 已 Accept 的最高编号提案 `(n_accepted, v_accepted)`（如果有）。

    > **关键点**：Basic Paxos 原协议只要求 Acceptor 拒绝即可，不强制返回附加信息。工程实现中，无论 Promise 还是 Reject，Acceptor 通常都会返回已 Accept 的最高提案，以帮助 Proposer 快速"学习"已有共识状态。

### 2.2.2. Accept阶段（Phase 2）
**Proposer 行为：**
收到多数派 Acceptor 对 `Prepare(n)` 的 Promise 响应后：
1. 选择提案值 `v`：
    - 如果所有响应中的已 Accept 提案均为空 → 使用自己的提议值 `v`
    - 如果有响应返回了已 Accept 的提案 → 选择编号最大的那个提案的值作为 `v`（确保不覆盖已达成共识的值）
2. 向所有 Acceptor 发送 `Accept(n, v)` 请求。

**Acceptor 行为：**
收到 `Accept(n, v)` 后：
+ 如果 `n >= max_promised_n`（未 Promise 过更高编号）→ Accept 该提案，持久化 `(n, v)`。
+ 如果 `n < max_promised_n`（已 Promise 过更高编号）→ Reject。

> **注意**：Acceptor 收到 `Accept(n, v)` 时，只要未 Promise 过更高编号（即 `n >= max_promised_n`），就必须 Accept 该提案。这是 Paxos 安全性的基本约束。

> **工程优化——Accept 阶段隐含 Promise**：工程实现中，Acceptor 在 Accept 成功后通常会同时将 `max_promised_n` 更新为 `n`，以防止旧编号的提案再次骚扰。这是工程习惯，**不是 Basic Paxos 原协议的强制要求**。
>
> 对 **Proposer** 而言，必须严格遵守"先 Prepare 后 Accept"的流程。因为 Proposer 需要 Prepare 响应来学习已 Accept 的提案，确保不覆盖已 Chosen 的值。如果 Proposer 跳过 Prepare 直接 Accept，可能用一个新值覆盖已 Chosen 的值，破坏安全性。

**值被选定（Chosen）：**
当提案 `(n, v)` 被多数派 Acceptor Accept 后，值 `v` 即被 Chosen。Learner 通过 Acceptor 或 Proposer 广播学习到 Chosen 的值。

### 2.2.3. 完整示例：达成共识过程

**场景设置：**
+ Proposer：P1（提议值 v1）、P2（提议值 v2）。
+ Acceptor：A1、A2、A3。
+ 多数派阈值：2（至少 2 个 Acceptor Accept 才能 Chosen）。

---

#### (1) 阶段一：P1 发起 Prepare(1)

P1 向所有 Acceptor 发送 `Prepare(1)`：

| Acceptor | max_promised_n | 已 Accept 提案 | 响应          |
| -------- | -------------- | ----------- | ----------- |
| A1       | 0              | 空           | Promise，返回空 |
| A2       | 0              | 空           | Promise，返回空 |
| A3       | 0              | 空           | Promise，返回空 |

P1 收到 3 个 Promise（达到多数派），准备进入 Accept 阶段。

---

#### (2) 阶段二：P2 并发发起 Prepare(2)

P2 向所有 Acceptor 发送 `Prepare(2)`。此时 P1 还未发送 Accept：

| Acceptor | max_promised_n（收到前） | 响应 |
|----------|------------------------|------|
| A1 | 1 | Promise(2)，更新 max_promised_n=2 |
| A2 | 1 | Promise(2)，更新 max_promised_n=2 |
| A3 | 1 | （网络延迟，暂未收到）|

P2 收到 A1、A2 的 Promise（2 个，达到多数派），准备发送 `Accept(2, v2)`。

---

**阶段三：P1 尝试 Accept(1, v1)**

P1 发送 `Accept(1, v1)` 到所有 Acceptor：

| Acceptor | max_promised_n | 判断                   | 结果                |
| -------- | -------------- | -------------------- | ----------------- |
| A1       | 2              | 1 < 2，已 Promise 更高编号 | **Reject**        |
| A2       | 2              | 1 < 2，已 Promise 更高编号 | **Reject**        |
| A3       | 1              | 1 ≥ 1，可以 Accept      | **Accept(1, v1)** |


**结果**：只有 A3 Accept，未达多数派（需要 2 个）。P1 的提案 `(1, v1)` 失败。

---

**阶段四：P2 发送 Accept(2, v2)**

P2 发送 `Accept(2, v2)` 到 A1、A2（它只收到了这两个的 Promise）：

| Acceptor | max_promised_n | 判断              | 结果                |
| -------- | -------------- | --------------- | ----------------- |
| A1       | 2              | 2 ≥ 2，可以 Accept | **Accept(2, v2)** |
| A2       | 2              | 2 ≥ 2，可以 Accept | **Accept(2, v2)** |

**结果**：A1、A2 都 Accept → **值 v2 被 Chosen！**

---

**阶段五：P1 重试 Prepare(3)**

P1 发现 Accept 失败，选择更高编号 `n=3`，重新发起 Prepare：

P1 发送 `Prepare(3)` 到所有 Acceptor：

| Acceptor | max_promised_n | 已 Accept 提案 | 响应 |
|----------|---------------|---------------|------|
| A1 | 2 | (2, v2) | Promise(3)，返回 (2, v2) |
| A2 | 2 | (2, v2) | Promise(3)，返回 (2, v2) |
| A3 | 1 | (1, v1) | Promise(3)，返回 (1, v1) |

P1 收到 3 个 Promise，看到返回的已 Accept 提案中编号最大的是 **(2, v2)**。

---

**阶段六：P1 发送 Accept(3, v2)**

根据 Paxos 规则，P1 **必须使用返回中编号最大的提案的值**，即 `v2`（不能用自己的 `v1`）：

P1 发送 `Accept(3, v2)`：

| Acceptor | max_promised_n | 判断 | 结果 |
|----------|---------------|------|------|
| A1 | 3 | 3 ≥ 3，可以 Accept | **Accept(3, v2)** |
| A2 | 3 | 3 ≥ 3，可以 Accept | **Accept(3, v2)** |
| A3 | 3 | 3 ≥ 3，可以 Accept | **Accept(3, v2)** |

**最终状态**：
+ A1：存储 (3, v2)。
+ A2：存储 (3, v2)。
+ A3：存储 (3, v2)（覆盖之前的 (1, v1)）。

值仍为 `v2`，编号变为 3。**Chosen 的值永不改变。**

---

**关键观察：**

1. **P2 "抢走" 了共识**：虽然 P1 先发起，但 P2 用更高编号获得 Promise，最终 v2 被 Chosen。
2. **P1 的 v1 被放弃**：只有 A3 Accept 了 (1, v1)，未达多数派，被后续提案覆盖。
3. **P1 最终"继承"了 v2**：重试时通过 Prepare 响应学习了已 Chosen 的值，必须用 v2。
4. **安全性保证**：即使并发竞争，最终只有一个值被 Chosen，且永不改变。

### 2.2.4. 关键机制
#### (1) 多数派
+ 任何两个多数派集合必然有交集，确保只有一个值能被最终选定。
+ 多数派机制是共识的基础，已经被 chosen 的值必然会被所有 Proposer 感知到。

#### (2) 编号的全序可比性为什么是一切的基础
Paxos 的安全性证明依赖于一个前提：编号 `n` 必须是**全序可比的（totally ordered）**，且**同一个编号 `n` 不能绑定两个不同的值 `v`**。

如果两个 Proposer 用**同一个编号**提出了**不同的值**（例如 P1 发 `Accept(5, v1)`，P2 发 `Accept(5, v2)`），Acceptor 无法用编号大小来拒绝后到的请求，就可能出现：一部分 Acceptor 接受了 `v1`，另一部分接受了 `v2`。Learner 看到同一个编号 5 却对应两个值，一致性就被破坏了。

**工程上如何确保全序与唯一：**
1. **分片自增**：每个节点分配独立编号段（如 A 用奇数、B 用偶数），这是工程实践中常见的简单做法。
2. **(seq, node_id) 复合结构**：按字典序比较，seq 单调递增且 node_id 不同，天然保证唯一性和全序。
3. **引入 epoch/term**：在复合结构中加入世代号 `(epoch, seq, node_id)`，既保证唯一，又能隔离旧 Leader 的提案。

+ 约束条件：
    - Acceptor 收到 `Accept(n, v)` 时，只要 `n >= max_promised_n`（未 Promise 过更高编号），就必须 Accept 该提案。
    - Proposer 必须选择 Prepare 响应中编号最大的已 Accept 提案的值（避免覆盖已 Chosen 的值）。

## 2.3. 安全性（Safety）与活性（Liveness）

Paxos 作为分布式共识算法的代表，其正确性由两个形式化性质保证：

+ **安全性（Safety）**：
    - 只有被提出的值才可能被选定。
    - 任意时刻，最多只有一个值能被选定。
    - 一旦某个值被选定，Learner 只能学到这个值。
    - **直觉理解**：Safety 保证系统"不会做错"。即使网络分区或节点故障，已经达成的共识也绝不会被覆盖或篡改。Paxos 的两阶段机制本质上就是 Safety 的守护者。

+ **活性（Liveness）**：
    - 最终，某个被提出的值一定会被选定。
    - 最终，所有 Learner 都会学到被选定的值。
    - **直觉理解**：Liveness 保证系统"最终能做对"。前提是存在足够多的节点存活且网络延迟有界（即不在异步 adversary 的极端假设下无限等待）。
    - **注意**：Basic Paxos 的活锁问题（第 3.1 节）正是 Liveness 层面的缺陷——系统没有做错（Safety 仍满足），但可能永远选不出值。

# 3. 理论Paxos的局限性
## 3.1. 活锁问题
### 3.1.1. 问题描述
如果多个 Proposer 并发提出提案，可能导致活锁（例如不断生成更高编号的 Prepare 请求），使得系统永远停留在 Prepare → Reject → 再 Prepare 的循环中，没有任何值能被 Chosen。

下面的时序图用**表格纵横**形式展示了活锁的产生过程：**每一行代表一个实例**（P1/P2 为 Proposer，A1/A2/A3 为 Acceptor），**每一列代表一个时间阶段从左到右推进**。每个单元格就是该实例在那个阶段的行为。

![[img/paxos-liveness-lock.canvas]]

**图的解读：**

+ **阶段 1**：P1 发起 `Prepare(N1)`。
+ **阶段 2**：A1~A3 均 Promise N1；但随后 P2 发起更高编号的 `Prepare(N2)`，A1~A3 的 `max_promised_n` 被覆盖为 N2。
+ **阶段 3**：P1 以为自己拿到了多数派，发送 `Accept(1,v1)`。
+ **阶段 4**：A1、A2 因已 Promise N2，拒绝 N1；A3 虽然 Accept 了 N1，但未达多数派。P1 提案失败。与此同时，P2 收到 A1、A2 的 Promise，发送 `Accept(2,v2)`。
+ **阶段 5**：P1 不甘失败，提高编号发起 `Prepare(N3)`，A1、A2 的 `max_promised_n` 又被覆盖为 N3，导致 P2 的 `Accept(2,v2)` 在 A1、A2 处被拒绝。P2 也失败了。
+ **阶段 6**：P1 再发 `Accept(3,v1)`，但 P2 已准备 `Prepare(N4)`…

**结果**：两个 Proposer 轮流用更高编号打断对方的 Accept 阶段，系统永远停留在 Prepare → Reject → 再 Prepare 的循环中，**没有任何值能被 Chosen**，这就是活锁。

**Q：既然活锁是编号不断升级导致的，P2 学到了已接受的 `(n1, v1)` 后，能不能直接复用 `n1` 继续发 Accept，而不用换更高的 `n2`？**

A：**不能。** 核心原因有两个：

1. **P2 无法确定 `n1` 已经形成多数派（Chosen）**
   P2 在 Prepare 响应中只看到「某些」Acceptor 接受了 `(n1, v1)`，但不知道具体是 1 个还是多数派。如果直接用 `n1` 推进，而 `n1` 其实只被少数派接受，系统可能永远卡在这个未完成的编号上。

2. **即使 `v1` 已经被 Chosen，复用 `n1` 也可能被拒绝**
   有些 Acceptor 可能已经响应了 P3 的 `Prepare(n3)` 且 `n3 > n1`。根据协议，这些 Acceptor 会拒绝任何编号 `≤ n3` 的 Accept 请求——包括 P2 重发的 `Accept(n1, v1)`。 **P2 必须用比所有现承诺都大的新编号，才能重新获得这些 Acceptor 的"投票许可"**。

编号不断升级不是 bug，而是 Paxos 用来「向 Acceptor 证明我是最新的一方」的必需机制。没有这个机制，一个旧 Proposer 重启后可能拿着老编号继续骚扰集群，导致系统永远无法收敛到一个稳定状态。

### 3.1.2. 解决办法：引入主 Proposer（Leader）
Paxos 通过选举主 Proposer（Leader）的优化（如 Multi-Paxos）来减少冲突，提升效率。

核心思路是：
+ 选举一个唯一的 Leader 作为所有提案的入口。
+ 非 Leader 节点不直接发起提案，而是将请求转发给 Leader。
+ 由于只有一个 Proposer 主动推进，编号冲突和互相打断的概率大幅降低。

这样虽然不能完全消除网络分区等极端情况下的竞争，但在正常运行的集群中，可以显著降低活锁风险。Multi-Paxos 正是基于这一思想发展起来的工程框架。

## 3.2. 单值问题

### 3.2.1. 问题描述
+ 一旦一个值被选定（Chosen），后续所有的提案都只能选择这个值。这确保了整个集群的共识不会被推翻，是分布式一致性的根本要求。
+ 理论 Paxos 只对一个值达成共识，而实际系统（如分布式数据库）需要日志序列的连续共识（即状态机复制）。

### 3.2.2. 单值问题的本质与解决思路

单值问题的核心矛盾是：**Basic Paxos 只能对一个值达成共识，但实际系统需要”换届”（更换主节点）。**

如果 `(A, 1)` 已被 Chosen，根据 Basic Paxos 规则，任何新 Proposer 都必须继承这个值，无法提议 `(B, 2)`。这就是单值问题。

**解决思路：任期隔离机制**

纯 Basic Paxos 无法实现”换届”，需要工程扩展。核心思想是：**让高任期的提案自动覆盖/忽略低任期的状态**。

具体实现方式：

1. **提案编号包含任期号**：`n = (term, seq, node_id)`，例如 `(2, 1, B)`
2. **Acceptor 按任期隔离状态**：收到 Prepare(n) 时，如果请求的 `term > 本地已 Accept 提案的 term`，则清空旧状态，返回空响应

这样，Server B 发起 Term 2 选举时，由于 `term=2 > term=1`，Acceptor 会返回空响应，Server B 就可以用 `(B, 2)` 了。

> **关键区分**：任期号 `term` 和提案编号 `n` 是两个概念：
> - `n`：用于 Paxos 竞争优先级，全局唯一递增
> - `term`：用于标识主节点任期，每次换届自增
> 工程实现中，两者通常绑定：`n = (term, seq, node_id)`

### 3.2.3. 工程实践：选主场景（lease 过期机制）

**场景设定**：
- 集群中旧主 Server A（Term 1）已运行一段时间，Acceptor 都已 Accept `(n_A, (A, 1))`
- Server A 宕机，Server B 发现心跳超时，想要竞选 Term 2 的主

**问题**：如果按照纯 Basic Paxos 规则，Server B 的 Prepare 会收到 `(n_A, (A, 1))`，必须继承这个值，选举永远失败。

**解决方案**：引入 lease（租约）过期机制。

#### (1) 核心机制：租约过期自动失效

选主 Paxos 实例的值不是单纯的 `(leader_id, term)`，而是包含租约时间：

```
value = (leader_id, term, lease_expire_time)
```

主节点定期发送 Accept 延长租约。如果主宕机，租约到期后：

- Acceptor 的状态自动标记为”过期/无效”
- 新候选人 Prepare 时，收到的响应是**空**（过期状态不返回）
- 可以用新值 `(B, 2, new_lease)` 进行 Accept

#### (2) 选主流程示例

**步骤 1**：Server A 宕机，租约到期，Acceptor 状态变为”过期”

**步骤 2**：Server B 发起 Prepare，Acceptor 返回空响应（过期状态不返回）

**步骤 3**：Server B 用 `(B, 2, new_lease)` 发送 Accept

**步骤 4**：Accept 成功，Server B 成为 Term 2 的主

> **关键点**：lease 过期机制确保”换届”不会破坏 Paxos 安全性——旧值不是被覆盖，而是过期失效后允许新选举。

#### (3) 脑裂问题

任期机制 + 多数派约束可缓解脑裂，但不完美。工程上常用 **PreVote（预投票）**：

- 候选人先确认能联系多数派节点再发起选举
- 防止网络隔离节点反复发起无效选举、扰乱正常集群

# 4. Multi-Paxos（Paxos的工程实现）
Multi-Paxos不是一个截然不同的算法，而是将Paxos应用于连续共识（如复制日志）的一整套工程方法和优化策略的统称。它并非一个由某篇权威论文严格定义的协议，本章描述的是一个**抽象化的教学模型**，融合了 Chubby、《Paxos Made Live》以及各类分布式存储系统的共识实践。不同系统（如 PhxPaxos、OceanBase X-Paxos 等）在具体细节上可能存在差异。

## 4.1. 提案编号
提案编号通常是一个 复合结构，包含两部分：

+ 逻辑时间戳（Epoch/Generation）：用于区分不同主节点（Leader）的任期，避免旧主节点复活后产生冲突。
+ 节点唯一标识（Server ID）：确保同一任期内不同节点生成的编号不会重复。

例如，提案编号可以表示为 `(epoch, server_id)`，按字典序比较大小：

+ 先比较 `epoch`，`epoch` 更大的编号更大。
+ 若 `epoch` 相同，则比较 `server_id`，`server_id` 更大的编号更大。

示例：

+ 节点 A 的提案编号：`(3, A)`
+ 节点 B 的提案编号：`(3, B)`

此时 `(3, B) > (3, A)`。

### 4.1.1. 编号与日志槽位的关系

提案编号只解决**“谁有权利写”**，它并不直接包含日志槽位信息。在工程实现中，槽位索引（`slot_index`）是 Accept 请求中**独立的参数**：

```text
Accept(proposal_id=(epoch, server_id), slot_index=i, value=...)
```

因此，Acceptor 的 `max_promised_n` 和已 Accept 提案都是**按槽位隔离维护**的。同一个 `(epoch, server_id)` 在 slot 1、slot 2、slot 3 中各自独立生效，互不冲突。

## 4.2. 层面一：领导权优化
+ 目标：避免每次日志追加都进行两轮 RPC，从而提升效率。
+ 方法：首先运行一个**独立的 Paxos 实例**来选举一个稳定的领导者（Leader），其提案值为 `(leader_id, term_number)`。一旦该值被 Chosen，意味着集群达成共识：在此任期内，该 Leader 是唯一活跃的 Proposer。
+ 如何实现：这个“选主”的 Paxos 实例（通常占用一个固定的 slot/key，如 `slot 0`）与后续的数据日志实例完全隔离。Leader 上任后，对于后续**新的、空的数据日志槽位**（`slot 1, 2, 3...`），可以跳过 Prepare 阶段，直接使用包含当前 `epoch` 和 `server_id` 的提案编号发送 Accept 请求。
    - **能跳过的原因**：Leader 在选举时已经获得了多数派的 Promise（Phase 1），其任期身份已被“担保”；且它是唯一活跃 Proposer，不会与其他节点并发竞争同一个槽位。
    - **仍能打断的情况**：如果集群中出现更高任期的 Leader 竞选（某个 Follower 已 Promise 了更高的提案编号），当前 Leader 的 Accept 仍会被拒绝。此时需要重新选举。
    - **何时必须跑完整 Paxos**：Leader 宕机后，新 Leader 上任时对于那些只被旧 Leader 写入了少数派的“未决槽位”，必须重新运行完整的两阶段 Paxos（含 Prepare）来恢复和达成共识。

## 4.3. 层面二：日志复制
+ 领导者将客户端请求序列化成一个个日志条目，每个条目对应一个日志索引（第 i 个位置）。
+ **每一个日志索引位置都可以看作一个独立的 Paxos 实例**，运行一次 Paxos 来决定该位置的值。
+ 由于有了稳定的领导者，这些实例大部分都可以**简化为直接发送 Accept（Phase 2）**，但底层共识机制仍然是 Paxos：必须经多数派 Acceptor 成功 Accept 后，该槽位的值才算 Chosen。

**Accept 请求示例：**

```text
// 选主实例（通常使用固定的 slot，如 slot 0）
Accept(proposal_id=(epoch=2, server_id=B), slot_index=0, value=(B, 2))

// 数据日志实例（如 slot 5）
Accept(proposal_id=(epoch=2, server_id=B), slot_index=5, value="set x=1")
```

- 选主实例的 `value` 是 `(leader_id, term_number)`，用于确定任期内的主节点。
- 数据日志实例的 `value` 是纯业务数据。
- 它们共用同一个 `proposal_id` 以证明 Leader 的任期合法性，但**属于各自完全独立的 Paxos 实例**。

# 5. 变种协议——Raft
Raft 等协议将 Paxos 的“一次共识”扩展为“连续共识”。它明确规定了：

+ 每个节点都本地维护一个当前已知的最大任期编号。
+ 想要成为候选者的节点，必须先将自己的任期编号加一，然后才能发起投票请求。
+ 任何节点收到一个比自己本地任期编号高的消息时，必须立即更新自己的任期编号并退化为 follower。
+ 这样就从机制上杜绝了低任期节点扰乱集群的可能。

## 5.1. Raft 与 Multi-Paxos 的核心区别

Raft 本质上是 **Multi-Paxos 的一种工程特化与简化实现**。两者目标一致（在集群中实现连续日志的强一致复制），但设计哲学和具体机制差异显著。

### 5.1.1. 本质定位

| 维度 | Multi-Paxos | Raft |
|------|-------------|------|
| **本质** | Paxos 的工程优化框架，是一类方法的统称 | Multi-Paxos 的一个具体实现变种 |
| **核心思想** | 每个槽位独立共识，可以灵活优化 | 强日志连续性，一切按顺序来 |

### 5.1.2. Leader 选举机制

**Multi-Paxos**
+ 用**一个独立的 Paxos 实例**来选主。提案值是 `(leader_id, term_number)`，需跑完整两阶段。
+ 新 Leader 上任后，对于旧 Leader 只写入了少数派的**未决槽位**，可能需要逐个重新跑完整 Paxos 来恢复和确认。

**Raft**
+ 用**独立的投票 RPC（`RequestVote`）**选主，不依赖 Paxos 实例。
+ 候选人必须**先自增 `term`**，然后向其他节点索要选票。
+ **选举限制（Election Restriction）**：只有日志最新、最完整的节点才能当选。这保证了新 Leader 一定拥有所有已提交日志，不需要像 Multi-Paxos 那样去“填补”未决槽位。

> **结果**：Raft 的 Leader 选举天然具备日志完整性校验，而 Multi-Paxos 的选举只保证“选出了主”，不保证新主一定拥有最全日志。

### 5.1.3. 日志复制方式

**Multi-Paxos**
+ 每个 `slot_index` 是一个**独立的 Paxos 实例**。
+ 理论上，不同槽位可以**乱序提交**。例如 slot 3 已达成共识，slot 2 仍可能处于未决状态。
+ 旧 Leader 宕机后，新 Leader 需要处理可能的“日志空洞”和未决槽位。

**Raft**
+ 日志是**严格连续**的。Leader 只能按顺序发送 `AppendEntries`（对应 Multi-Paxos 的 Accept）。
+ **只有前一个索引已经匹配，后一个才能被确认**，不允许日志空洞。
+ 如果某条日志没复制成功，后续日志都卡在那里，直到该索引成功落盘到多数派。

> **结果**：Raft 牺牲了一定的并行乱序能力，换取了状态机恢复和正确性推理的极大简化。

### 5.1.4. 安全性保障机制

| 维度 | Multi-Paxos | Raft |
|------|-------------|------|
| **已提交日志不丢失** | 靠 Paxos 的 Quorum 和 Prepare 学习旧值 | 靠**选举限制**——只有拥有全部已提交日志的节点才能当选 Leader |
| **防止旧 Leader 捣乱** | 靠提案编号 `(epoch, server_id)` 比价 | 靠**强任期机制**：收到更高 `term` 立即退位；旧 Leader 的请求因 term 过旧被拒绝 |
| **未决日志处理** | 新 Leader 可能需要重新跑两阶段 Paxos 确认 | 新 Leader 的日志天然最全，直接把缺失部分复制给 Follower 即可 |

### 5.1.5. 工程实现复杂度

**Multi-Paxos**
+ 更灵活，支持乱序提交、灵活 Quorum 配置、细粒度并发。
+ 但工程细节复杂：遗留未决槽位怎么恢复？新 Leader 怎么知道哪些槽位已 chosen？不同实现（Chubby、PaxosStore 等）差异很大。

**Raft**
+ 设计目标是**“可理解性（Understandability）”**。模块清晰：Leader 选举、日志复制、安全性三个独立模块。
+ 节点状态只有三种：Leader、Follower、Candidate。
+ 没有“未决槽位恢复”的头疼问题，因此成为现代分布式系统的事实标准。

## 5.2. Raft 的工程实践应用

Raft 因其清晰易懂和稳定的实现，成为大量工业级系统的共识基石。

### 5.2.1. etcd
+ **场景**：Kubernetes 的默认分布式键值存储，用于持久化集群的元数据、配置和事件。
+ **Raft 作用**：etcd 内部使用自研的 **raft 库**（[etcd-io/raft](https://github.com/etcd-io/raft)）实现多副本强一致。所有写请求先由 Leader 处理，日志复制到多数派后返回成功，确保 K8s 在节点故障时元数据不会丢失或分裂。

### 5.2.2. Consul
+ **场景**：HashiCorp 出品的服务发现与配置管理工具。
+ **Raft 作用**：Consul 使用 Raft 来保证服务目录、KV 存储和健康检查等核心数据的一致性。其 Server 节点通过 Raft 选举 Leader，只有 Leader 能处理写操作。

### 5.2.3. TiKV
+ **场景**：TiDB 的分布式事务型键值存储层，采用 Region 分片架构。
+ **Raft 作用**：每个 Region（默认约 96MB 数据）构成一个独立的 Raft Group。每个 Region 内部通过 Raft 协议选举 Leader、复制日志。这种“Multi-Raft”架构让 TiKV 能水平扩展到数百节点，同时保证每个数据分片的强一致性。

### 5.2.4. RocketMQ DLedger
+ **场景**：Apache RocketMQ 的自动主从切换架构（DLedger CommitLog）。
+ **Raft 作用**：传统 RocketMQ 的主从切换依赖人工介入或外部 NameServer。DLedger 模式引入 Raft 协议，让 Broker 节点自动完成 Leader 选举和日志复制，实现消息存储的高可用和自动故障转移。

### 5.2.5. Nacos / Sentinel / Seata
+ **场景**：阿里中间件的注册中心、熔断限流、分布式事务框架。
+ **Raft 作用**：Nacos 的 CP 模式选择使用 **JRaft**（SOFAJRaft，基于 Raft 的 Java 实现）来保证服务注册、配置变更的持久化一致性。SOFAJRaft 在国内被广泛集成到各类金融级分布式系统中。

### 5.2.6. 总结

> Raft 与 Multi-Paxos 的核心差异可以概括为：**Multi-Paxos 是“一堆独立的 Paxos 实例共用一个 Leader”，灵活但复杂；Raft 是“一条顺序的日志流配合强任期机制”，规则化且简单。Raft 用日志连续性和选举限制，解决了 Multi-Paxos 里最让人头疼的“未决槽位恢复”问题，因而成为现代工程系统的首选共识算法。**

## 5.3. 其他工程变种简介

除了 Raft，Paxos 家族还有若干面向特定场景的工程优化：

+ **Fast Paxos**：
    - 目标：在高度竞争或跨地域延迟高的场景下，进一步降低达成共识的延迟。
    - 核心思想：允许 Client 直接把提案发送给 Acceptor（跳过一次 Leader 转发），由 Acceptor 自行处理冲突。Leader 只在发生冲突时介入协调。
    - 适用场景：广域网部署、领导者成为网络瓶颈的系统。

+ **EPaxos（Egalitarian Paxos）**：
    - 目标：完全消除 Leader 瓶颈，让每个节点都能独立提案。
    - 核心思想：通过依赖追踪（dependency tracking）来检测提案之间的冲突。无冲突的命令可以乱序并行提交；有冲突的命令才需要附加的协调阶段。
    - 适用场景：高并发、低冲突率的分布式事务数据库（如 CockroachDB 早期曾受其启发）。

+ **Flexible Paxos**：
    - 目标：放宽 Quorum 的约束，使得读写操作可以使用不同大小的多数派。
    - 核心思想：只要读 Quorum 和写 Quorum 必有交集即可。例如，5 节点集群中写只需 3 票，读也只需 3 票——这是传统做法；而 Flexible Paxos 允许写 2 票、读 4 票，以牺牲读取性能换取写入性能。

> 面试提示：对于 P7 面试，提到 Raft 和 Multi-Paxos 已足够展示深度；若能顺带提及 Fast Paxos/EPaxos 的适用场景，可以体现技术广度。

---

# 6. 结语：Java 生态中的 Multi-Paxos 实现

在 Java 技术栈中，虽然 Raft 的实现（如 SOFAJRaft）占据主流，但 Multi-Paxos 也有不少知名落地：

+ **SOFAJRaft**：蚂蚁金服开源的 Java 版 Raft 共识库，基于 braft 改进，在国内广泛应用于 Nacos CP 模式、蚂蚁各类金融级中间件中。它在 Raft 基础上引入了大量工程优化（如批量日志复制、预投票、流水线复制等），性能与成熟的 Multi-Paxos 实现相当。
+ **PhxPaxos（Java 版）**：腾讯微信团队开源的 C++ Multi-Paxos 库**PhxPaxos**，社区也有其 Java 移植版本。其核心设计完全遵循 Multi-Paxos 框架：独立的 Leader 选举实例、按槽位的未决日志恢复、以及灵活的 Quorum 配置。
+ **OceanBase（X-Paxos 的 Java 封装层）**：阿里 OceanBase 的共识层 X-Paxos 虽然底层是 C++，但其上层Proxy/客户端以及部分 OBProxy 逻辑采用 Java 实现。X-Paxos 是典型的 Multi-Paxos 工程实现，支持成员在线变更、自动故障恢复、以及读写分离的降级策略。
+ **DLedger（RocketMQ）**：RocketMQ 的 DLedger 模式虽然底层算法更像 Raft，但在 Java 实现细节（如 `DLedgerCommitLog`、`DLedgerServer`）中保留了大量 Multi-Paxos 的影子，比如将每个 topic-queue 的偏移量管理视为独立的日志实例。

> **选型建议**：如果团队追求协议的可理解性和成熟的社区生态，Java 项目中优先选择 **SOFAJRaft**（Raft 系）。如果业务场景需要更高的并发灵活性、乱序提交能力或特殊的 Quorum 策略，可以关注 **PhxPaxos** 或 **OceanBase X-Paxos** 这类 Multi-Paxos 实现。

