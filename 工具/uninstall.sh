#!/bin/bash
# WBR SSH Hub 卸载脚本（macOS）
set -uo pipefail
LABEL="com.wbr.sshhub"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || launchctl unload "$PLIST" 2>/dev/null || true
rm -f "$PLIST"
rm -rf "$HOME/Applications/WBR SSH Hub.app"
echo "后台服务已停止并移除。"

read -r -p "同时删除钥匙串里保存的 SSH 密码？[y/N] " a
if [[ "${a:-}" =~ ^[Yy] ]]; then
  n=0
  while [ $n -lt 500 ] && security delete-generic-password -s wbr-ssh-hub >/dev/null 2>&1; do
    n=$((n + 1))
  done
  echo "已从钥匙串删除 $n 条密码。"
fi

read -r -p "删除 ~/.wbr-ssh-hub（配置、Hub 专用 clone、wssh 命令）？[y/N] " b
if [[ "${b:-}" =~ ^[Yy] ]]; then
  rm -rf "$HOME/.wbr-ssh-hub"
  echo "已删除 ~/.wbr-ssh-hub"
fi
echo "卸载完成。如果在 ~/.zshrc 里加过 wssh 的 PATH，可以手动删掉那一行。"
