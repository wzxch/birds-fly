---
title: Docker入门
tags:
  - docker
  - 运维
  - 容器
doc_id: 5db2b5d780
---

# 1. 先把 Docker 想成什么

Docker 解决的核心问题不是“启动一个进程”，而是**把一个应用运行所需的环境一起打包，并用相对一致的方式运行起来**。

如果直接在本机运行一个应用，经常会遇到这些问题：

- 我的机器有 Java 17，你的机器只有 Java 8
- 本地 MySQL、Redis、Nginx 版本不一致
- 开发环境能跑，测试环境缺少配置或依赖
- 想临时验证一个中间件，却不想污染本机环境

Docker 的直觉是：把应用和它依赖的运行环境装进一个“隔离的小运行空间”里。这个小运行空间就是**容器**。

> [!note]
> 容器不是虚拟机。虚拟机通常会模拟一整套操作系统；容器共享宿主机内核，只隔离进程、文件系统、网络等资源，所以启动更快、占用更轻。

# 2. Docker 由哪些东西组成

真正使用 Docker 时，容易混淆的是：`docker` 命令、Docker Desktop、Docker Engine、容器并不是同一个东西。

它们的关系可以先记成一条链路：

```text
docker CLI
  -> Docker API / docker.sock
  -> Docker Engine
  -> containerd / runc
  -> container
```

在 macOS 上，还要多一层：

```text
终端里的 docker 命令
  -> ~/.docker/run/docker.sock
  -> Docker Desktop 后台服务
  -> Linux VM 里的 Docker Engine
  -> 容器
```

## 2.1. Docker CLI

Docker CLI 就是终端里的 `docker` 命令。

比如：

```bash
docker ps
docker run nginx
docker images
docker version
```

CLI 本身不负责真正运行容器。它更像一个客户端：把你输入的命令翻译成 API 请求，然后发给 Docker Engine。

所以当你执行：

```bash
docker ps
```

实际意思是：CLI 请求 Docker Engine 返回当前容器列表。

## 2.2. Docker Engine

Docker Engine 是真正管理容器的服务端，常见名称是 `dockerd`。

它负责：

- 创建、启动、停止容器
- 管理镜像
- 管理容器网络
- 管理 volume
- 调用更底层的 containerd、runc 去创建真实容器进程

如果 Docker Engine 没启动，CLI 还在，但命令会失败。

典型现象是：

```text
Cannot connect to the Docker daemon
```

或者：

```text
failed to connect to the docker API
```

这类错误通常不是 `docker` 命令坏了，而是后面的 Docker Engine 没起来。

## 2.3. Docker Desktop

Docker Desktop 是 macOS / Windows 上的一整套 Docker 运行环境。

它通常包含：

- Docker CLI
- Docker Engine
- Docker Compose 插件
- containerd、runc
- 图形界面
- 网络、文件共享、volume 管理
- macOS / Windows 上用于运行 Linux 容器的 Linux VM

Linux 上可以直接运行 Docker Engine，因为 Linux 容器依赖 Linux 内核。macOS 本身不是 Linux 内核，所以 Docker Desktop 会在后台启动一个 Linux VM，容器实际跑在这个 VM 里。

这也是为什么 macOS 上 Docker Desktop 出问题时，`docker` 命令还可能存在，但容器无法启动。

# 3. Docker 和虚拟机的关系

Docker 和虚拟机最容易混淆，因为它们都能让一个应用“跑在隔离环境里”。但两者隔离的层次不同。

先用一句话建立直觉：

```text
虚拟机隔离的是一整台机器
Docker 容器隔离的是一组进程
```

虚拟机会模拟出 CPU、内存、磁盘、网卡等硬件资源，然后在这套虚拟硬件上安装一个完整操作系统。容器不模拟硬件，也不启动完整操作系统，它是在同一个操作系统内核之上，为进程隔离出文件系统、网络、进程空间和资源限制。

## 3.1. 虚拟机怎么运行应用

如果用虚拟机运行一个 Nginx，大概是这样：

```text
物理机 / 宿主机
  -> 虚拟化软件
  -> 虚拟机
  -> 客户机操作系统
  -> Nginx 进程
```

虚拟机里有一套完整 OS。比如你的 Mac 上可以开一个 Ubuntu 虚拟机，Ubuntu 里再安装 Nginx。

好处是隔离强：虚拟机像一台独立机器，有自己的内核、系统服务和用户空间。

代价也明显：

- 启动慢
- 占用内存和磁盘更多
- 每个虚拟机都要维护一套操作系统

## 3.2. 容器怎么运行应用

如果用 Docker 容器运行 Nginx，大概是这样：

```text
宿主机操作系统内核
  -> Docker Engine
  -> containerd / runc
  -> Nginx 容器进程
```

容器里的 Nginx 本质上仍然是宿主机上的一个进程，只是这个进程看到的是被隔离过的世界：

- 它看到自己的文件系统
- 它看到自己的网络空间
- 它看到自己的进程列表
- 它有自己的环境变量和启动命令
- 它可以被限制 CPU、内存等资源

这也是容器比虚拟机轻的原因：容器不需要启动一套完整操作系统。

## 3.3. Linux 上为什么 Docker 不需要虚拟机

Docker 最核心的容器能力来自 Linux 内核能力，比如 namespace、cgroup、overlay filesystem 等。

在 Linux 机器上运行 Linux 容器时，结构很直接：

```text
Linux 宿主机
  -> Docker Engine
  -> Linux 容器
```

因为宿主机已经是 Linux 内核，容器可以直接共享这个内核。

例如一台 Linux 服务器上跑 MySQL 容器：

```text
Linux kernel
  -> dockerd
  -> mysql container
```

这里没有额外虚拟机。容器共享宿主机 Linux 内核，只是在进程、网络、文件系统等维度做隔离。

## 3.4. macOS 上为什么 Docker Desktop 需要虚拟机

macOS 的内核不是 Linux。Linux 容器依赖 Linux 内核能力，所以 macOS 不能直接运行 Linux 容器。

Docker Desktop 的解决方式是：在 macOS 后台启动一个轻量 Linux VM。

结构变成：

```text
macOS
  -> Docker Desktop
  -> Linux VM
  -> Docker Engine
  -> Linux 容器
```

所以在 macOS 上说“Docker 需要虚拟机”，准确含义是：

```text
Docker 容器本身不是虚拟机
但 Docker Desktop 需要一个 Linux VM 来提供 Linux 内核
```

这也是为什么 Docker Desktop 出问题时，报错里经常出现这些词：

- VM
- engine
- virtualization
- hyperkit
- Docker.raw
- LinuxKit

它们大多不是容器本身的问题，而是 Docker Desktop 为了在 macOS 上运行 Linux 容器而维护的虚拟化环境出了问题。

## 3.5. 容器里为什么看起来像一个小系统

刚进入容器时，很容易误以为容器就是一台小虚拟机。

比如：

```bash
docker exec -it <container_id> sh
```

进入之后可以看到：

```text
/bin
/etc
/usr
/var
```

这些目录看起来像一个完整 Linux 系统。但它通常只是镜像提供的一套用户态文件系统，并不包含独立内核。

可以这样理解：

```text
容器镜像提供用户态文件
宿主机或 Linux VM 提供 Linux 内核
Docker 把两者组合成一个隔离进程环境
```

所以容器里执行 `ps`、`ls`、`cat /etc/os-release` 会有“像系统一样”的体验，但它和虚拟机最大的区别是：它没有自己独立启动一个内核。

## 3.6. 为什么容器镜像常说基于 Ubuntu 或 Alpine

既然容器不是完整虚拟机，那为什么镜像还会说：

```text
ubuntu
alpine
debian
centos
```

这里说的不是“容器里运行了一个完整 Ubuntu 内核”，而是镜像里的用户态环境来自 Ubuntu、Alpine、Debian 等发行版。

比如 `ubuntu` 镜像通常提供：

- `/bin/bash`
- `apt`
- Ubuntu 的基础目录结构
- Ubuntu 的 libc 和常用系统库

但容器运行时用的内核仍然来自宿主机 Linux 内核，或者 macOS 上 Docker Desktop 的 Linux VM 内核。

所以更准确的表达是：

```text
Ubuntu 镜像 = Ubuntu 用户态文件系统
Ubuntu 容器 = 使用 Ubuntu 用户态文件系统的隔离进程
```

## 3.7. 用一句话区分三层关系

可以把三层关系记成：

```text
虚拟机提供一台机器
Linux 内核提供容器能力
Docker 管理容器生命周期
```

在 Linux 上：

```text
Linux 机器
  -> Linux 内核
  -> Docker
  -> 容器
```

在 macOS 上：

```text
Mac
  -> Docker Desktop 启动 Linux VM
  -> Linux VM 提供 Linux 内核
  -> Docker
  -> 容器
```

所以 Docker 和虚拟机不是同一种东西。更准确地说：**Docker 是容器管理工具；虚拟机是在非 Linux 或强隔离场景下，为 Docker 提供运行环境的一种方式**。

# 4. Client 和 Server 怎么看

最推荐的检查命令是：

```bash
docker version
```

正常时会看到两段：

```text
Client:
 Version: 29.5.2

Server: Docker Desktop 4.76.0
 Engine:
  Version: 29.5.2
```

这里的含义是：

- `Client`：终端里的 Docker CLI
- `Server`：Docker Desktop 后台提供的 Docker Engine
- `Engine Version`：真正运行容器的 Docker Engine 版本

如果只能看到 `Client`，看不到 `Server`，说明 CLI 在，但 Docker Engine 没连上。

常见原因包括：

- Docker Desktop 没启动
- Docker Desktop 启动失败
- Docker Engine 崩溃
- `docker.sock` 权限或路径异常
- 当前 Docker context 指向了不可用的环境

# 5. 镜像和容器的关系

Docker 里最常见的两个概念是镜像和容器。

可以这样理解：

```text
镜像 image = 程序包 / 模板
容器 container = 镜像运行后的进程实例
```

例如：

```bash
docker pull nginx
docker run -p 8080:80 nginx
```

第一行是下载 `nginx` 镜像。第二行是用这个镜像启动一个容器。

一个镜像可以启动多个容器：

```text
nginx image
  -> nginx container A
  -> nginx container B
  -> nginx container C
```

这有点像“类和对象”的关系：镜像像类，容器像对象实例。但这个类比只帮助建立直觉，不要过度套用。

# 6. 容器为什么需要端口映射

容器默认有自己的网络空间。应用在容器里监听端口，并不等于宿主机可以直接访问。

比如 Nginx 在容器里监听 `80` 端口：

```text
container:80
```

如果希望本机浏览器访问它，需要把宿主机端口映射到容器端口：

```bash
docker run -p 8080:80 nginx
```

含义是：

```text
host:8080 -> container:80
```

所以浏览器访问：

```text
http://localhost:8080
```

实际请求会被转发到容器里的 `80` 端口。

# 7. 数据为什么需要 volume

容器本身通常被看作可以随时删除和重建的运行实例。

如果数据只写在容器内部，删除容器时数据可能一起丢失。比如 MySQL 容器里的数据库文件，如果没有挂载 volume，就不适合长期保存。

volume 的作用是把数据放到容器生命周期之外：

```text
container
  -> volume
```

这样容器删了，volume 还可以保留。

示例：

```bash
docker run -v mysql-data:/var/lib/mysql mysql
```

这里的含义是：把 Docker 管理的 `mysql-data` volume 挂载到容器内的 `/var/lib/mysql`。

# 8. 常用命令怎么形成工作流

刚入门时，不需要背很多命令，先掌握一条最小工作流。

查看版本：

```bash
docker version
```

查看正在运行的容器：

```bash
docker ps
```

查看所有容器，包括已停止的：

```bash
docker ps -a
```

运行一个容器：

```bash
docker run nginx
```

后台运行并映射端口：

```bash
docker run -d -p 8080:80 nginx
```

停止容器：

```bash
docker stop <container_id>
```

删除容器：

```bash
docker rm <container_id>
```

查看镜像：

```bash
docker images
```

删除镜像：

```bash
docker rmi <image_id>
```

查看日志：

```bash
docker logs <container_id>
```

进入容器：

```bash
docker exec -it <container_id> sh
```

如果容器里有 bash，也可以用：

```bash
docker exec -it <container_id> bash
```

# 9. Docker Compose 解决什么问题

单个容器可以用 `docker run`。但真实开发环境往往不止一个容器。

比如一个 Java 应用可能依赖：

- MySQL
- Redis
- MQ
- Nginx

如果每个服务都手写一长串 `docker run`，很难维护。Docker Compose 的作用是把多容器环境写进一个配置文件里。

典型文件名是：

```text
compose.yaml
```

启动：

```bash
docker compose up
```

后台启动：

```bash
docker compose up -d
```

停止并清理：

```bash
docker compose down
```

直觉上可以把 Compose 理解成：**用一个文件描述一组容器怎么一起启动**。

# 10. 入门时容易混淆的点

## 10.1. Docker 不是虚拟机

容器不是完整虚拟机。容器共享宿主机内核，只隔离运行环境。

但在 macOS 上，因为宿主机不是 Linux 内核，所以 Docker Desktop 会额外启动一个 Linux VM。这里容易让人误以为“Docker 等于虚拟机”。更准确地说：

```text
Docker 容器本身不是虚拟机
macOS 上 Docker Desktop 需要 Linux VM 来运行 Linux 容器
```

## 10.2. CLI 正常不代表 Engine 正常

`docker` 命令能输出 Client 版本，只说明 CLI 在。

真正能跑容器，需要 Server 也正常：

```text
Client 正常 + Server 正常 = Docker 可用
Client 正常 + Server 异常 = 只能说明命令行工具还在
```

## 10.3. 删除容器不等于删除镜像

容器和镜像是两层东西。

删除容器：

```bash
docker rm <container_id>
```

删除镜像：

```bash
docker rmi <image_id>
```

一个镜像可以创建多个容器，所以删除某个容器不会自动删除镜像。

## 10.4. 删除容器不一定删除数据

如果数据写在 volume 里，删除容器后 volume 可能还在。

这也是为什么 MySQL、Redis 这类有状态服务通常要明确管理 volume。

# 11. 小结

Docker 入门先抓住四个核心关系：

```text
Docker CLI 是客户端
Docker Engine 是服务端
Docker Desktop 是 macOS / Windows 上的一整套运行环境
容器是镜像运行后的实例
```

在 macOS 上再多记一层：

```text
Docker Desktop 负责启动 Linux VM
Docker Engine 跑在 Linux VM 里
容器最终也跑在 Linux VM 里
```

所以排查 Docker 问题时，不要只看 `docker` 命令是否存在，而要看：

```bash
docker version
```

是否同时出现 `Client` 和 `Server`。这一步能快速判断问题是在命令行工具，还是在 Docker Desktop / Docker Engine 后台。
