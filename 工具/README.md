# WBR SSH Hub

本地常驻的小服务：自动扫描 `wbr-cadp-pipeline` 里每个应用的
`cadp/Infrastructure/environments/*.yml`，在浏览器里按「应用 × 环境」显示所有服务器，
点一下就在 Terminal / iTerm2 里 SSH 过去，密码存在 macOS 钥匙串里自动填入。

![界面截图（模拟数据）](screenshot.png)

- 只用 macOS 自带的 Python 3（3.7+）和系统命令，不需要 pip、不需要联网下载任何东西
- 服务只监听 `127.0.0.1:8765`，局域网里其他机器访问不到
- yml 改了自动生效（每次打开页面都会重新扫描，有几秒缓存）

## 安装

```bash
cd wbr-ssh-hub
./install.sh                                   # 默认仓库 ~/Documents/TD-Universe/wbr-cadp-pipeline
./install.sh ~/path/to/wbr-cadp-pipeline       # 或指定路径
```

安装脚本会：

1. 把程序复制到 `~/.wbr-ssh-hub/app`
2. 注册 launchd 服务 `com.wbr.sshhub`：登录后自动启动，进程挂了 10 秒内自动拉起
3. 在 `~/Applications` 放一个「WBR SSH Hub」，Spotlight（⌘空格）搜它就能打开页面
4. 生成命令行工具 `~/.wbr-ssh-hub/bin/wssh`

**关于“文稿”目录：** 仓库在 `~/Documents` 里时，macOS 不让后台服务随便读。安装时会让你选：

- **单独 clone 一份（推荐）**：Hub 用自己的 `~/.wbr-ssh-hub/repos/` 副本，每 30 分钟 `git pull --ff-only`，不会碰你正在改的工作副本
- **直接读原目录**：第一次会弹窗问 python3 能否访问“文稿”，点“允许”即可

## 使用

打开 <http://127.0.0.1:8765>（或 Spotlight 搜 “WBR SSH Hub”）。

| 操作 | 说明 |
|---|---|
| 搜索 | 多个关键词同时匹配，例如 `search prd`、`quote pat`、`10.53.144`。`prd`/`dev` 这种词会精确过滤环境 |
| 单击服务器 | 直接 SSH；PRD 会先弹确认框（设置里可改哪些环境需要确认） |
| ↓ | 从搜索框进入结果，然后 ↑↓←→ 在格子里移动 |
| Enter | 连接当前选中的服务器 |
| ⌘C | 复制 SSH 命令 |
| 直接打字 / `/` | 回到搜索框 |
| 顶部环境按钮 | 隐藏/显示某个环境的列 |

底部面板显示完整主机名、IP、用哪条凭据登录、来自哪个 yml，以及复制 IP / 主机名的按钮。

命令行（先把 `~/.wbr-ssh-hub/bin` 加进 PATH，安装脚本会告诉你怎么加）：

```bash
wssh search prd          # 唯一结果直接连；多个结果列出来让你选编号
wssh ls quote            # 只列出，不连接
wssh search dev -- uptime  # 在远端执行一条命令
```

## 密码和凭据

在「设置 → SSH 凭据」里填。优先级：**单台主机 > 环境 > 默认**，用户名和密码来自同一条规则。
例如默认用你的 AD 账号，PRD 单独用一个服务账号，某台特殊机器在底部面板点「这台单独设密码」。

工作原理和安全措施：

- 密码只存在 macOS 钥匙串（服务名 `wbr-ssh-hub`），配置文件、网页、终端命令、shell 历史里都没有明文；在「钥匙串访问」里搜 `wbr-ssh-hub` 能看到
- 连接时 ssh 通过 `SSH_ASKPASS` 回调本程序，从钥匙串读密码交给 ssh
- 保存了密码的连接只尝试 **1 次** 密码（`NumberOfPasswordPrompts=1`），密码过期或错误时不会连续失败把 AD 账号锁住；终端里会提示你去 Hub 更新密码
- 遇到不是密码的提示（比如 OTP / passcode），会回到终端让你自己输入
- 新服务器的 host key 自动接受（`accept-new`），但已知服务器的 key 变了会拒绝连接
- 网页 API 需要一个随机 token（只有本机页面拿得到），并校验 Host 头，其他网站无法在后台调用它去连服务器

> 在公司电脑上保存密码前，最好确认一下团队的安全规定。如果服务器允许 SSH key，用 key 比存密码更好：配好 key 之后，在这里不存密码也能直接一键连接。

## 第一次使用可能出现的 macOS 弹窗

| 弹窗 | 原因 | 处理 |
|---|---|---|
| “python3”想访问“文稿”文件夹 | 选择了直接读原目录 | 点允许 |
| “python3”想控制“iTerm” | 终端选了 iTerm2 | 点允许（选 Terminal 不会出现这个弹窗） |
| 钥匙串询问是否允许 `security` 访问 | 少数公司电脑的钥匙串策略 | 点“始终允许” |

## 设置项

- **用什么地址连接**：IP（默认）或主机名
- **在哪个终端打开**：Terminal 或 iTerm2
- **额外的 ssh 参数**：默认 `-o ServerAliveInterval=60`，可以加 `-o ProxyJump=跳板机` 等
- **仓库路径**：可以写多个仓库，每行一个
- **自动拉取最新**：每隔 N 分钟执行一次 `git pull --ff-only`

## 支持的 yml 格式

按截图里的格式写的，也兼容常见变体：

```yaml
environment:
  dev:
    servers:
      - name: wmwbrspapszu010.dev.vmc2.td.com
        ip: 10.53.144.240
        alias: DEV
        role: wbr_wbrsvc-wbr-search-proxy
        # 可选：port: 2222   user: svc_account
```

会扫描仓库里所有叫 `environments` 的目录下的 `.yml`/`.yaml`。应用名取仓库下第一层目录名，
环境名取 `environment:` 下面的 key（没有就用文件名）。识别字段：`name/hostname`、`ip/ansible_host`、`port`、`user`，其他字段会显示在底部面板的「其它」里。

## 维护

```bash
tail -f ~/Library/Logs/wbr-ssh-hub.log                       # 日志
launchctl kickstart -k gui/$(id -u)/com.wbr.sshhub           # 重启服务
launchctl print gui/$(id -u)/com.wbr.sshhub | grep state     # 查看状态
./install.sh                                                 # 升级：直接重新运行，凭据会保留
./uninstall.sh                                               # 卸载（会询问是否删除钥匙串里的密码）
```

改端口：`./install.sh --port 9000`。

## 为什么是本地 Mac，而不是部署到服务器

- 你的 Mac 本来就能连到这些服务器（VPN / 内网），本地服务不用额外开网络权限
- 密码存在你自己的钥匙串里；如果放到共享服务器上，就得自己管加密存储和登录认证，风险大得多
- 一键打开的是本机原生终端，复制粘贴、多标签、iTerm 配置都照常可用

如果以后真要做成团队共享的服务器版，扫描和搜索部分（`wbrssh.py` 里的 `scan_repos`）可以直接复用。
但需要另外做网页终端（xterm.js + websocket）、公司 SSO 登录，并且不要在服务器上保存个人密码。
