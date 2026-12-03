#!/bin/bash
# WBR SSH Hub 安装脚本（macOS）
#   ./install.sh [仓库路径] [--clone | --no-clone] [--port 8765]
# 默认仓库路径: ~/Documents/TD-Universe/wbr-cadp-pipeline
# 可重复运行：重新安装/升级会保留已保存的凭据。
# shellcheck disable=SC1111  # 中文引号是提示文字的一部分
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
HUB_HOME="$HOME/.wbr-ssh-hub"
APP_DIR="$HUB_HOME/app"
LABEL="com.wbr.sshhub"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PORT=8765
REPO="$HOME/Documents/TD-Universe/wbr-cadp-pipeline"
CLONE_MODE=""

while [ $# -gt 0 ]; do
  case "$1" in
    --clone) CLONE_MODE=yes ;;
    --no-clone) CLONE_MODE=no ;;
    --port) PORT="$2"; shift ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) REPO="$1" ;;
  esac
  shift
done

say() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf '\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(uname)" = "Darwin" ] || die "这个安装脚本只支持 macOS。"

# ---------- 1. Python 3.8+ ----------
PY=""
for c in python3 /usr/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if command -v "$c" >/dev/null 2>&1 &&
     "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then
    PY="$("$c" -c 'import sys; print(sys.executable)')"
    break
  fi
done
[ -n "$PY" ] || die "找不到 Python 3.8+。先运行 xcode-select --install（或 brew install python）再重试。"
say "Python: $PY"

# ---------- 2. 仓库 ----------
REPO="${REPO/#\~/$HOME}"
[ -d "$REPO" ] || die "仓库路径不存在：$REPO（用法：./install.sh /path/to/wbr-cadp-pipeline）"
REPO="$(cd "$REPO" && pwd -P)"
SCAN_REPO="$REPO"
AUTO_PULL=0

PROTECTED=0
case "$REPO" in
  "$HOME/Documents"/*|"$HOME/Desktop"/*|"$HOME/Downloads"/*) PROTECTED=1 ;;
esac

if [ "$PROTECTED" = 1 ] && [ -z "$CLONE_MODE" ]; then
  echo
  echo "仓库在“文稿/桌面/下载”里，macOS 会限制后台服务读取这些目录。选一种方式："
  echo "  1) 为 Hub 单独 clone 一份到 ~/.wbr-ssh-hub/repos（推荐：不碰你的工作副本，每 30 分钟自动拉取最新）"
  echo "  2) 直接读取原目录（第一次读取时 macOS 会弹窗问 python3 能否访问“文稿”，需要点允许）"
  read -r -p "选择 [1/2]，默认 1：" ans || ans=1
  if [ "${ans:-1}" = "2" ]; then CLONE_MODE=no; else CLONE_MODE=yes; fi
fi

if [ "$CLONE_MODE" = "yes" ]; then
  URL="$(git -C "$REPO" remote get-url origin 2>/dev/null || true)"
  [ -n "$URL" ] || die "原仓库没有 origin 远程地址，无法 clone。改用：./install.sh \"$REPO\" --no-clone"
  SCAN_REPO="$HUB_HOME/repos/$(basename "$REPO")"
  mkdir -p "$HUB_HOME/repos"
  if [ -d "$SCAN_REPO/.git" ]; then
    say "更新 Hub 专用 clone：$SCAN_REPO"
    git -C "$SCAN_REPO" pull --ff-only || echo "（拉取失败，继续使用现有内容）"
  else
    BR="$(git -C "$REPO" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null | sed 's#^origin/##' || true)"
    say "clone $URL → $SCAN_REPO"
    if [ -n "$BR" ]; then
      git clone --depth 1 --branch "$BR" "$URL" "$SCAN_REPO"
    else
      git clone --depth 1 "$URL" "$SCAN_REPO"
    fi
  fi
  AUTO_PULL=30
fi

# ---------- 3. 安装程序文件 ----------
mkdir -p "$APP_DIR"
chmod 700 "$HUB_HOME"
cp "$SRC/wbrssh.py" "$APP_DIR/wbrssh.py"
rm -rf "$APP_DIR/web"
cp -R "$SRC/web" "$APP_DIR/web"
chmod 755 "$APP_DIR/wbrssh.py"

export WBR_HUB_PORT="$PORT" WBR_HUB_HOME="$HUB_HOME"
"$PY" "$APP_DIR/wbrssh.py" init --repo "$SCAN_REPO" --auto-pull "$AUTO_PULL"

# ---------- 4. launchd：开机/登录自动启动，崩溃自动重启 ----------
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
"$PY" "$APP_DIR/wbrssh.py" agent-plist > "$PLIST"
plutil -lint "$PLIST" >/dev/null || die "生成的 plist 无效：$PLIST"
DOMAIN="gui/$(id -u)"
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
ok=0
for _ in 1 2 3 4 5; do
  if launchctl bootstrap "$DOMAIN" "$PLIST" 2>/dev/null; then ok=1; break; fi
  sleep 1
done
[ "$ok" = 1 ] || launchctl load -w "$PLIST" || die "launchd 加载失败，看日志：~/Library/Logs/wbr-ssh-hub.log"
launchctl enable "$DOMAIN/$LABEL" 2>/dev/null || true

# ---------- 5. 命令行 wssh ----------
mkdir -p "$HUB_HOME/bin"
printf '#!/bin/bash\nexport WBR_HUB_PORT=%q WBR_HUB_HOME=%q\nexec %q %q "$@"\n' \
  "$PORT" "$HUB_HOME" "$PY" "$APP_DIR/wbrssh.py" > "$HUB_HOME/bin/wssh"
chmod 755 "$HUB_HOME/bin/wssh"

# ---------- 6. Spotlight / 启动台里的入口 ----------
mkdir -p "$HOME/Applications"
rm -rf "$HOME/Applications/WBR SSH Hub.app"
osacompile -o "$HOME/Applications/WBR SSH Hub.app" \
  -e "open location \"http://127.0.0.1:$PORT/\"" >/dev/null 2>&1 || true

# ---------- 7. 检查服务 ----------
say "等待服务启动…"
if [ "$PROTECTED" = 1 ] && [ "$CLONE_MODE" = "no" ]; then
  echo "  如果弹出“python3 想访问“文稿”文件夹中的文件”，请点“允许”。"
fi
H=""
for _ in $(seq 1 90); do
  H="$(curl -s --max-time 2 "http://127.0.0.1:$PORT/api/health" || true)"
  [ -n "$H" ] && break
  sleep 1
done
[ -n "$H" ] || die "服务没有响应。看日志：tail -50 ~/Library/Logs/wbr-ssh-hub.log"
printf '%s' "$H" | "$PY" -c '
import json, sys
d = json.load(sys.stdin)
print("  找到 %d 台服务器（%d 个 yml）" % (d["servers"], d["files"]))
for e in d["errors"]:
    print("  ! %s: %s" % (e["path"], e["error"]))
    if e.get("hint"):
        print("    " + e["hint"])
'

echo
say "✓ 安装完成"
echo "  打开界面：http://127.0.0.1:$PORT  （或 Spotlight 搜“WBR SSH Hub”）"
case ":$PATH:" in
  *":$HUB_HOME/bin:"*) ;;
  *) echo "  命令行：执行下面这行把 wssh 加进 PATH，然后新开一个终端"
     echo "          echo 'export PATH=\"\$HOME/.wbr-ssh-hub/bin:\$PATH\"' >> ~/.zshrc" ;;
esac
echo "          用法：wssh search prd    wssh ls quote"
echo "  日志：  ~/Library/Logs/wbr-ssh-hub.log"
open "http://127.0.0.1:$PORT/" >/dev/null 2>&1 || true
