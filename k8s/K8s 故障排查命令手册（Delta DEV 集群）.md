# K8s 故障排查命令手册（Delta DEV 集群）

Dec 2, 2026 · @fleshlight

## 使用说明与环境速查

本手册收录 2026-12-02 排查 webbroker 503 时用过的命令，按类型分组，可以直接复制使用。kubectl 命令都在 Master（r710）上用 sudo 执行；docker、crictl、journalctl 等节点级命令要 ssh 到对应节点执行。

占位符：`<ns>` 命名空间，`<pod>` Pod 名，`<node>` 节点完整主机名，`<img>` 带 registry 和 tag 的完整镜像名。

| 节点 | 角色 | IP | 容器运行时 |
| --- | --- | --- | --- |
| wmwbrapdzr710 | control-plane（Master） | 10.44.217.255 | docker 24.0.7 |
| wmwbrapdzpmb0 | worker | 10.44.218.0 | docker 24.0.5 |
| wmwbrapdzf860 | worker | 10.44.218.1 | docker 24.0.5 |
| wmwbrapdzvfz0 | worker | 10.44.218.3 | containerd 1.6.21 |
| wmwbrapdzclr0 | worker | 10.44.218.5 | docker 24.0.5 |

节点主机名后缀都是 `.dev.vmc2.td.com`。集群为 Kubernetes v1.28.1，系统 RHEL 8.10，内核 4.18.0-553.190.1。

| 镜像仓库 | 用途 |
| --- | --- |
| `webbroker-nexus.td.com:3341` | 应用镜像：hazelcast、config-server、wbr-\* 服务、splunk sidecar |
| `dockerhub.registry.td.com` | 公司内部的 Docker Hub 镜像，calico 镜像可以从这里拉 |
| `registry.td.com` | 公司统一 registry |
| `docker.io` | 节点上连不通（TLS 超时），但 calico 默认指向这里 |

常用命名空间：应用有 wbr、shared、mip、test、websphere；系统有 calico-system、calico-apiserver、ingress-nginx、kube-system。

## 排查流程总览

从用户看到的 503 开始，按 Ingress、Endpoints、Pod 的顺序逐层排除；到 Pod 这一层，按状态决定下一步查什么、怎么修。

&#91;embedded content: 排查顺序 · 4 层逐层排查 + 4 种 Pod 状态分流\]

左列自上而下逐层排查，右列是每种 Pod 状态对应的排查和修复方向。

**Pod 状态速查**

| 状态 | 含义 | 先查什么 | 本次遇到的原因 |
| --- | --- | --- | --- |
| `CreateContainerError` | 镜像在本地，但容器创建失败 | jsonpath 取 `waiting.message` | overlay2 层目录丢失 |
| `ImagePullBackOff` / `ErrImagePull` | 镜像拉不下来，kubelet 在退避 | message 里的镜像地址和报错 | 本地缓存丢失，docker.io 连不通 |
| `Init:ErrImagePull` | init 容器的镜像拉不下来 | `initContainerStatuses` | calico 的 flexvol、cni 镜像丢失 |
| `CrashLoopBackOff` | 容器能启动，应用自己退出 | `logs --previous` 和退出码 | 依赖的 hazelcast、config-server 没起来 |
| `1/2` 未 Ready | 多容器 Pod 里有一个容器失败 | 失败的是 app 还是 sidecar | sidecar 正常，app 容器失败 |
| `ContainerCreating` 卡住 | 网络或沙箱没准备好 | describe pod 的 Events | vfz0 的 CNI 没起来 |
| 节点 `NotReady` | kubelet 报告节点不可用 | describe node 的 Conditions | calico-node 没起来，CNI 未初始化 |
| Endpoints 为空 | Service 后面没有 Ready 的 Pod | 后端 Pod 的状态 | webbroker-be 不 Ready，Ingress 返回 503 |

## 集群与节点状态

先看全局：哪些节点不健康，哪些 Pod 不在 Running。

```bash
sudo kubectl get nodes -o wide          # 节点状态、IP、内核版本、容器运行时
sudo kubectl get ns                     # 所有命名空间
sudo kubectl get pods -A -o wide        # 所有 Pod，含所在节点
sudo kubectl get pods -A | grep -vE "Running|Completed"   # 只看有问题的 Pod
sudo kubectl get all -n <ns>            # 某命名空间的 pod、svc、deploy、rs、sts
sudo kubectl get deploy,sts,ds -A       # 所有工作负载
```

节点 NotReady 时看 Conditions 里的 Message。比如 `cni plugin not initialized`，说明 calico 没起来：

```bash
sudo kubectl describe node <node> | grep -A8 Conditions
```

普通用户和 root 的 kubeconfig 连的可能不是同一个集群，可以对比一下：

```bash
kubectl config current-context
sudo kubectl config current-context
```

## Service、Ingress 与连通性

返回 503 时先查 Endpoints：Service 后面没有 Ready 的 Pod，Ingress 就会返回 503。

**从 URL 找到服务**

```bash
nslookup <域名>                                   # 域名解析到哪个 IP
curl -vI https://<域名>                           # 看真实状态码和响应头
sudo kubectl get ingress -A | grep <域名关键字>    # 域名对应哪个 Service
```

浏览器 DevTools 的 Network 面板看 Request URL 和 Status Code。Remote Address 可能是代理地址，不代表后端端口。

**Service 和 Endpoints**

```bash
sudo kubectl get svc -A
sudo kubectl describe svc <svc> -n <ns>      # Selector、Port、TargetPort
sudo kubectl get endpoints -n <ns>           # 某行为空 = 该 Service 没有 Ready 的 Pod
sudo kubectl get endpoints <svc> -n <ns>
```

**在集群内测连通**

```bash
sudo kubectl run tmp --rm -it --image=<curl镜像> -- sh
# 进入后执行
curl -k https://<svc>.<ns>.svc.cluster.local:<port>
nslookup <svc>.<ns>
```

本环境连不上 docker.io，`<curl镜像>` 要换成内部仓库里有的镜像。

**绕过 Service 直接测**

```bash
sudo kubectl port-forward svc/<svc> 8080:<port> -n <ns>   # 另开终端 curl localhost:8080
curl <节点IP>:<nodePort>                                   # NodePort 类型的 Service
```

**在节点上按端口找进程**

```bash
sudo ss -tlnp | grep <port>    # 谁在监听这个端口
ps -fp <PID>                   # 进程详情
systemctl list-units --type=service --state=running
```

## Pod 状态与日志

定位问题要看报错原文。用 jsonpath 直接取出来，比翻 describe 快。本环境的应用容器叫 `app`，sidecar 叫 `splunk-uf`。

**基本查看**

```bash
sudo kubectl describe pod <pod> -n <ns>                         # State、Last State、Events
sudo kubectl describe pod <pod> -n <ns> | grep -A6 "State:"
sudo kubectl logs <pod> -n <ns> -c app --tail=100
sudo kubectl logs <pod> -n <ns> -c app --previous --tail=80     # 上次崩溃前的日志
sudo kubectl logs <pod> -n <ns> -c app --previous | grep -iE "error|exception|refused" | head -20
sudo kubectl get events -n <ns> --sort-by=.lastTimestamp | tail -40
```

**用 jsonpath 取关键信息**

```bash
# 容器名
sudo kubectl get pod <pod> -n <ns> -o jsonpath='{.spec.containers[*].name}'; echo

# 每个容器的镜像
sudo kubectl get pod <pod> -n <ns> \
  -o jsonpath='{range .spec.containers[*]}{.name}{" | "}{.image}{"\n"}{end}'

# 卡住的原因和报错原文
sudo kubectl get pod <pod> -n <ns> \
  -o jsonpath='{range .status.containerStatuses[*]}{.name}{" | "}{.state.waiting.reason}{" | "}{.state.waiting.message}{"\n"}{end}'

# init 容器：镜像、上次成功时间（UTC）、当前报错
sudo kubectl get pod <pod> -n <ns> \
  -o jsonpath='{range .status.initContainerStatuses[*]}{.name}{" | "}{.image}{" | lastSuccess="}{.lastState.terminated.finishedAt}{" | "}{.state.waiting.message}{"\n"}{end}'

# 上次退出码和原因：137 加 OOMKilled 表示内存超限
sudo kubectl get pod <pod> -n <ns> \
  -o jsonpath='{range .status.containerStatuses[*]}{.name}{" | exit="}{.lastState.terminated.exitCode}{" | reason="}{.lastState.terminated.reason}{"\n"}{end}'
```

**批量列出**

```bash
# 某个节点上出错的 Pod 和它们的镜像
NODE=<node>
sudo kubectl get pods -A --field-selector spec.nodeName=$NODE \
  -o jsonpath='{range .items[*]}{.metadata.namespace}/{.metadata.name}{"  "}{.status.containerStatuses[*].state.waiting.reason}{"  "}{.spec.containers[*].image}{"\n"}{end}' \
  | grep -E "CreateContainer|ImagePull|CrashLoop"

# 全集群出错 Pod 的报错原文
sudo kubectl get pods -A \
  -o jsonpath='{range .items[*]}{.metadata.namespace}/{.metadata.name}{"\t"}{.spec.nodeName}{"\t"}{range .status.initContainerStatuses[*]}{.state.waiting.message}{end}{range .status.containerStatuses[*]}{.state.waiting.message}{end}{"\n"}{end}' \
  | grep -iE "overlay|pull|daemon"

# 某类 Pod（如 hazelcast、config-server）的节点、状态和镜像
sudo kubectl get pods -A \
  -o jsonpath='{range .items[*]}{.metadata.namespace}/{.metadata.name}{"  "}{.spec.nodeName}{"  "}{.status.containerStatuses[0].state.waiting.reason}{"  "}{.spec.containers[0].image}{"\n"}{end}' \
  | grep -E "hazelcast|config-server"

# 整个命名空间每个 Pod 的镜像
sudo kubectl get pods -n <ns> \
  -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{range .spec.containers[*]}{"   "}{.image}{"\n"}{end}{end}'
```

## 节点 OS 与 patch 排查

判断问题是不是 patch 引起的：先确认 patch 改了什么、什么时候重启，再看重启前后的服务日志。

**patch 内容**

```bash
sudo dnf history list | head -5          # 最近的事务和时间
sudo dnf history info <事务ID>            # 该事务安装、升级、删除了哪些包
sudo dnf history info <事务ID> | grep -iE "kernel|container-selinux|fuse-overlayfs|runc|docker|containerd"
rpm -qa --last | head -30                # 最近安装或升级的包
rpm -q kernel                            # 已安装的内核，回滚时用
uname -r                                 # 当前运行的内核
```

**重启时间**

```bash
journalctl --list-boots | tail -3
last reboot | head -3
uptime
```

**服务日志**

```bash
sudo journalctl -u docker --since "2026-12-01 23:00" | grep -iE "error|fail" | tail -30
sudo journalctl -u kubelet --since "12 hours ago" | grep -i error | tail -30
sudo journalctl -u containerd --since "2026-12-02 00:00" | tail -30   # containerd 节点
sudo journalctl -b -1 -u docker | tail -30    # 上次开机期间的日志：重启前 Docker 是否正常停止

# 对比 patch 前后同一个报错的次数
sudo journalctl -u docker --since "2026-11-25" --until "2026-12-01 23:00" | grep -c "error creating overlay mount"
sudo journalctl -u docker --since "2026-12-01 23:00" | grep -c "error creating overlay mount"

# 镜像是否被 kubelet 回收过
sudo journalctl -u kubelet --since "2026-11-18" | grep -iE "image.*(garbage|remov|delet)" | head
```

**SELinux、磁盘和挂载**

```bash
getenforce
sudo ausearch -m avc -ts today | tail -20     # SELinux 拦截记录
df -h /var/lib/docker
mount | grep -i docker                        # /var/lib/docker 是否挂载上
grep docker /etc/fstab
lsmod | grep overlay                          # overlay 内核模块是否已加载
```

**回滚（先和平台团队确认）**

```bash
sudo grubby --default-kernel
sudo grubby --set-default /boot/vmlinuz-<旧内核版本>    # 下次开机用旧内核
sudo dnf history undo <事务ID>                         # 回滚整个事务
```

## Docker 运行时与镜像

r710、pmb0、f860、clr0 用 Docker（kubelet 通过 cri-dockerd 调用）；vfz0 用 containerd，见后面单独一节。

**查看**

```bash
sudo docker info | grep -A3 -iE "storage driver|root dir|registry mirrors|insecure"
cat /etc/docker/daemon.json                  # mirror 和 insecure registry 配置；本环境没有这个文件
sudo docker images | grep -E "calico|hazelcast"
sudo docker ps --format '{{.Names}}\t{{.Status}}' | grep -E "calico|kube-proxy|ingress"
sudo docker ps -a --filter status=created    # 创建失败后残留的容器
```

**某个镜像被哪些容器使用**

```bash
IMG=<img>
ID=$(sudo docker image inspect -f '{{.Id}}' $IMG)
sudo docker ps -a --filter ancestor=$ID --format '{{.ID}}  {{.Status}}  {{.Names}}'
```

容器名的格式是 `k8s_<容器名>_<pod>_<ns>_...`，可以看出属于哪个 Pod。

**检查镜像的层目录是否完整**

```bash
sudo docker image inspect $IMG --format '{{.GraphDriver.Data.LowerDir}}:{{.GraphDriver.Data.UpperDir}}' \
  | tr ':' '\n' | while read d; do sudo test -d "$d" || echo "MISSING $d"; done
```

**删除、重拉和测试**

```bash
sudo docker rm $(sudo docker ps -aq --filter ancestor=$ID)    # 先删引用它的已停止容器
sudo docker rmi $IMG                                          # 不要加 -f
sudo docker pull $IMG
sudo docker run --rm --entrypoint sh $IMG -c "echo ok"        # 输出 ok 说明能正常创建容器
```

## overlay2 坏层排查与修复

这次的根因是 layerdb 元数据还记录着某些层，但 `/var/lib/docker/overlay2/` 下对应的目录已经不在了。典型报错是 `error creating overlay mount ... no such file or directory`，以及拉取时的 `failed to register layer`。

**1. 扫描整台节点的坏层**

镜像已经在本地时也能查出来，比 find\_bad 准确。

```bash
sudo sh -c 'for c in /var/lib/docker/image/overlay2/layerdb/sha256/*/cache-id; do
  id=$(cat $c); [ -d /var/lib/docker/overlay2/$id ] || echo "MISSING $id  chain=$(basename $(dirname $c))"; done'
```

**2. 三个辅助函数**

shell 函数不会保存，每次 ssh 登录后都要重新粘贴。

```bash
# fix_img <img>：删掉镜像和引用它的已停止容器，再重新拉取；有容器在运行就跳过
fix_img() {
  IMG=$1; ID=$(sudo docker image inspect -f '{{.Id}}' $IMG 2>/dev/null)
  if [ -n "$ID" ]; then
    if [ -n "$(sudo docker ps -q --filter ancestor=$ID)" ]; then echo "SKIP (running): $IMG"; return; fi
    sudo docker rm $(sudo docker ps -aq --filter ancestor=$ID) 2>/dev/null
    sudo docker rmi $IMG
  fi
  sudo docker pull $IMG
}

# find_bad <img>：拉取报 failed to register layer 时，找出共用这个坏层的所有镜像
find_bad() {
  LDB=/var/lib/docker/image/overlay2/layerdb/sha256
  BAD=$(sudo docker pull $1 2>&1 | grep -o 'overlay2/[a-f0-9]\{64\}' | head -1 | cut -d/ -f2)
  [ -z "$BAD" ] && { echo "pull OK, no bad layer"; return; }
  CHAIN=$(sudo sh -c "grep -l $BAD $LDB/*/cache-id" | head -1 | xargs dirname | xargs basename)
  DIFF=$(sudo cat $LDB/$CHAIN/diff); echo "BAD=$BAD  CHAIN=$CHAIN"
  for i in $(sudo docker images -q | sort -u); do
    sudo docker image inspect -f '{{range .RootFS.Layers}}{{.}} {{end}}' $i | grep -q "$DIFF" && \
    echo "$(sudo docker image inspect -f '{{join .RepoTags ","}}' $i)  running=$(sudo docker ps -q --filter ancestor=$i | wc -l)"
  done
}

# rm_imgs <img1> <img2> ...：删除列出的镜像和引用它们的已停止容器
rm_imgs() {
  for IMG in "$@"; do
    ID=$(sudo docker image inspect -f '{{.Id}}' $IMG) || continue
    sudo docker rm $(sudo docker ps -aq --filter ancestor=$ID) 2>/dev/null
    sudo docker rmi $IMG
  done
}
```

**3. 修复流程**

1. 在 r710 上按节点列出出错的 Pod 和镜像，见“Pod 状态与日志”。
2. 在 Pod 所在节点执行 `fix_img <img>`，最后显示 `Downloaded newer image` 就修好了。
3. 报 `failed to register layer`：执行 `find_bad <img>`，确认列出的镜像都是 `running=0`，再执行 `rm_imgs <列出的镜像>`。有 `running=1` 就先停下来。
4. 执行 `sudo ls -d $LDB/$CHAIN`，报 No such file 说明坏层已经清掉。再用 `fix_img` 把这些镜像逐个拉回来。
5. 回 r710 删掉对应的 Pod，让它重建。
6. 显示 `SKIP (running)`：先用第 1 步扫描。没有坏层就直接删 Pod 重建。

## containerd 节点（vfz0）

vfz0 的 kubelet 只认 containerd 的 `k8s.io` 命名空间，用 `docker load` 导入的镜像它看不到。节点用的是哪种运行时，看 `sudo kubectl get nodes -o wide` 的 CONTAINER-RUNTIME 列。

```bash
# crictl 必须指定 endpoint，否则会去连已经废弃的 dockershim.sock
CR="sudo crictl --runtime-endpoint unix:///run/containerd/containerd.sock"
$CR images | grep calico
$CR ps -a
$CR pull <img>
$CR rmi <img>

# ctr 直接操作 k8s.io 命名空间
sudo ctr -n k8s.io images ls -q | wc -l              # 镜像总数
sudo ctr -n k8s.io images ls -q | grep calico
sudo ctr -n k8s.io images import /tmp/<file>.tar     # 导入 docker save 的 tar；报错就加 --all-platforms
sudo ctr -n k8s.io images tag <源镜像> <目标镜像>

# 把本机 Docker 里的镜像直接转进 containerd
sudo docker save calico/pod2daemon-flexvol:v3.26.1 calico/cni:v3.26.1 | sudo ctr -n k8s.io images import -

# 从内部镜像仓库拉，再改成 Pod 期望的名字
$CR pull dockerhub.registry.td.com/calico/node:v3.26.1
sudo ctr -n k8s.io images tag dockerhub.registry.td.com/calico/node:v3.26.1 docker.io/calico/node:v3.26.1
```

## Calico 与 CNI

节点 NotReady 且报 `cni plugin not initialized` 时，先查 calico-node。calico 的 init 容器（flexvol-driver、install-cni）拉不到镜像，Pod 就会卡在 `Init:ErrImagePull`。

```bash
sudo kubectl get pods -n calico-system -o wide
sudo kubectl get pods -n calico-apiserver -o wide

# calico-node 的 init 容器是否执行完，两个都应该是 Completed
sudo kubectl get pod <calico-node-xxx> -n calico-system \
  -o jsonpath='{range .status.initContainerStatuses[*]}{.name}{" | "}{.state.terminated.reason}{" | "}{.state.waiting.message}{"\n"}{end}'

# DaemonSet 里 init 容器用的镜像和拉取策略
sudo kubectl get ds calico-node -n calico-system \
  -o jsonpath='{range .spec.template.spec.initContainers[*]}{.name}{" | "}{.image}{" | "}{.imagePullPolicy}{"\n"}{end}'

# calico 镜像从哪个 registry 拉；正式修复要改这里，交给平台团队
sudo kubectl get installation default -o yaml | grep -iE "registry|imagePath"

# 节点能不能连上 Docker Hub
curl -sv --max-time 15 https://registry-1.docker.io/v2/ 2>&1 | tail -3

# calico 主容器日志
sudo kubectl logs <calico-node-xxx> -n calico-system -c calico-node --tail=30
```

每台 worker 都要有 calico v3.26.1 的这些镜像：`node`、`cni`、`pod2daemon-flexvol`、`typha`、`csi`、`node-driver-registrar`。calico-apiserver 所在的节点还要有 `apiserver`。

## 镜像搬运

节点拉不到镜像时有两种补法：从内部镜像仓库拉，或者从有这个镜像的节点拷过去。`docker pull` 后面跟镜像名，不能跟 URL。

**从内部镜像仓库拉，再改成 Pod 期望的名字**

```bash
sudo docker pull dockerhub.registry.td.com/calico/cni:v3.26.1
sudo docker tag  dockerhub.registry.td.com/calico/cni:v3.26.1 calico/cni:v3.26.1
```

**从别的节点拷：save、scp、load**

```bash
# 源节点
df -h /tmp                                             # 确认空间够
sudo docker save -o /tmp/<name>.tar <img1> <img2>      # 可以一次打包多个镜像
sudo chmod 644 /tmp/<name>.tar
scp /tmp/<name>.tar <node>:/tmp/

# 目标节点（containerd 节点改用 ctr -n k8s.io images import）
sudo docker load -i /tmp/<name>.tar
sudo docker images | grep <关键字>                     # 确认名字和 tag 对得上
rm /tmp/<name>.tar
```

**查内部 registry 里有什么**

```bash
curl -s https://registry.td.com/v2/_catalog | tr ',' '\n' | grep -i calico
curl -s https://registry.td.com/v2/<repo>/tags/list
```

## 恢复操作与最终验证

补好镜像后删掉 Pod，让控制器马上重建。ImagePullBackOff 时 kubelet 会退避，最长要等 5 分钟才重试一次。

```bash
sudo kubectl delete pod <pod> -n <ns>
sudo kubectl get pods -n <ns> -o wide -w | grep <关键字>    # 持续观察，Ctrl+C 退出

# 暂停节点调度，比如清理镜像时不让 kubelet 不断新建容器
sudo kubectl cordon <node>
sudo kubectl uncordon <node>        # 处理完一定要恢复
```

删掉正在运行的 calico-node 会让该节点短暂断网，一次只处理一台。本次的恢复顺序是：calico，hazelcast 和 mancenter，config-server，最后是各应用服务。依赖恢复 5 分钟后还在 CrashLoopBackOff 的，再删 Pod 重建。

**最终验证**

```bash
sudo kubectl get nodes                                         # 全部 Ready，没有 SchedulingDisabled
sudo kubectl get pods -A | grep -vE "Running|Completed"        # 理想情况没有输出
sudo kubectl get endpoints -n wbr | grep -E "hazelcast|config-server"
sudo kubectl get endpoints webbroker-be webbroker-be-blue -n wbr     # 要有 IP
```

最后在浏览器重新调用 `/waw/brk/wb/services/public/authentication/init`，确认不再返回 503。

## 证据收集

给平台团队的证据，边查边存到文件里。

```bash
mkdir -p ~/patch-evidence && cd ~/patch-evidence
script -a session-$(hostname -s)-$(date +%H%M).log    # 录下整个会话，结束时输入 exit
<任意命令> | tee <文件名>.txt                         # 屏幕显示的同时存一份
```

这次邮件用的 3 条关键证据：

```bash
# 1. patch 内容（在 worker 上）
sudo dnf history info 129 | grep -iE "kernel|container-selinux|fuse-overlayfs"

# 2. 容器创建报错（在 r710 上）
sudo kubectl get pods -A | grep -E "CreateContainer|ImagePull" | head -15
sudo kubectl get pod <pod> -n <ns> -o jsonpath='{.status.containerStatuses[*].state.waiting.message}'

# 3. calico init 镜像缺失和上次成功时间（在 r710 上）
sudo kubectl get pod <calico-node-xxx> -n calico-system \
  -o jsonpath='{range .status.initContainerStatuses[*]}{.name}{" | lastSuccess="}{.lastState.terminated.finishedAt}{" | "}{.state.waiting.message}{"\n"}{end}'
```

lastSuccess 是 UTC 时间，比如 `06:33:09Z` 就是 EST 01:33。

## 踩过的坑

这次排查中实际碰到的问题和正确做法。

| 现象 | 原因和正确做法 |
| --- | --- |
| 不加 sudo 运行 kubectl 报错 | 集群配置在 root 下，要用 `sudo kubectl` |
| `get pod -n -A` 报 No resources found | `-n` 后面要跟命名空间名；看全部只用 `-A` |
| `get pod <pod> jsonpath=...` 报 NotFound | 少了 `-o`，要写成 `-o jsonpath='...'` |
| jsonpath 打印出整段 JSON | 路径少写了一层，取容器名要写 `{.spec.containers[*].name}` |
| Events 是空的 | 事件默认只保留约 1 小时；改看 describe 里的 State，或用 jsonpath 取 message |
| 补好镜像后仍是 ImagePullBackOff | kubelet 在退避，最长 5 分钟；删 Pod 可以立即重试 |
| vfz0 上 `docker load` 后仍拉不到 | vfz0 是 containerd，要用 `ctr -n k8s.io images import` |
| `crictl` 报 dockershim.sock 不存在 | 加 `--runtime-endpoint unix:///run/containerd/containerd.sock` |
| `docker rmi` 一直 conflict，容器 ID 每次不同 | kubelet 在不断新建失败的容器；删容器和删镜像写在同一行，或先 cordon 节点再删 Pod |
| 想用 `docker rmi -f` | 不要用：它只删 tag，坏层还在，重新 pull 会复用坏层 |
| 重新 pull 报 `failed to register layer` | 共用的基础层坏了；用 find\_bad 找出共用镜像，一起删掉再拉 |
| find\_bad 显示 no bad layer | 镜像已在本地时 pull 不下载任何层；改用全节点坏层扫描 |
| `fix_img: command not found` | 函数不会保存，每次 ssh 登录都要重新粘贴 |
| `&&` 后面的 docker 命令报权限错误 | `&&` 后面的命令也要加 sudo |
| `docker pull https://...` 报错 | pull 后面跟镜像名，不是 URL |
| 删 Pod 后变成 CrashLoopBackOff | 是进展：容器已能创建，是应用在报错；看 `logs --previous`，多数是依赖还没恢复 |
| 浏览器 Remote Address 显示 :80 | 可能是代理的端口，不代表后端端口 |
| 应用容器的 `imagePullPolicy` 是 Always | 每次启动都会重新拉镜像，删 Pod 就会用上新拉的镜像 |
