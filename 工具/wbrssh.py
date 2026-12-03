#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WBR SSH Hub
===========
扫描 wbr-cadp-pipeline 仓库里每个 app 的 cadp/Infrastructure/environments/*.yml，
提供本地 Web UI（http://127.0.0.1:8765）和命令行 wssh：
  - 按 app / 环境 / 主机名 / IP / role 搜索
  - 点击即在 Terminal / iTerm2 里 SSH 到目标服务器
  - SSH 密码保存在 macOS 钥匙串（Keychain），通过 SSH_ASKPASS 自动填入，不落盘、不出现在命令行

只依赖 Python 3.8+ 标准库；如果装了 PyYAML 会优先用它解析 yml。

子命令:
  wbrssh.py serve                 启动 Web 服务（launchd 用这个）
  wbrssh.py ls [关键词...]          列出服务器
  wbrssh.py [关键词...]             搜索并 SSH（唯一结果直接连，多个则让你选）
  wbrssh.py ui                    在浏览器打开 UI
  wbrssh.py init --repo PATH      初始化配置
  wbrssh.py agent-plist           输出 launchd plist（install.sh 使用）
  wbrssh.py askpass PROMPT        （内部）SSH_ASKPASS 回调
"""
from __future__ import print_function

import base64
import getpass
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import threading
import time
import uuid

try:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
except ImportError:  # pragma: no cover
    print("需要 Python 3.7+", file=sys.stderr)
    sys.exit(1)
from urllib.parse import urlparse, parse_qs

try:
    import yaml as _pyyaml  # 可选
except Exception:  # noqa
    _pyyaml = None

VERSION = "1.0.0"
APP_LABEL = "com.wbr.sshhub"
HOME = os.path.expanduser("~")
DATA_DIR = os.environ.get("WBR_HUB_HOME") or os.path.join(HOME, ".wbr-ssh-hub")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
TOKEN_PATH = os.path.join(DATA_DIR, "token")
LAUNCH_DIR = os.path.join(DATA_DIR, "launch")
ASKPASS_PATH = os.path.join(DATA_DIR, "askpass.sh")
FILE_SECRETS_PATH = os.path.join(DATA_DIR, "secrets.json")
KEYCHAIN_SERVICE = "wbr-ssh-hub"
SCRIPT_PATH = os.path.abspath(__file__)
WEB_DIR = os.path.join(os.path.dirname(SCRIPT_PATH), "web")
IS_MAC = sys.platform == "darwin"
PORT = int(os.environ.get("WBR_HUB_PORT", "8765"))
BIND = "127.0.0.1"

ENV_ORDER = ["dev", "sit", "qa", "uat", "pat", "perf", "drp", "dr", "prd", "prod"]
ENV_SYNONYMS = {"prod": "prd", "production": "prd", "dr": "drp", "development": "dev"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".idea",
             ".vscode", "target", "build", "dist", ".terraform"}
SCOPE_RE = re.compile(r"^(default|env:[A-Za-z0-9_.-]{1,40}|host:[A-Za-z0-9_.:-]{1,253})$")
TCC_DIRS = [os.path.join(HOME, d) for d in ("Documents", "Desktop", "Downloads")]

DEFAULT_CONFIG = {
    "repos": [os.path.join(HOME, "Documents", "TD-Universe", "wbr-cadp-pipeline")],
    "default_user": getpass.getuser(),
    "address": "ip",            # ip | name ：SSH 时用 IP 还是主机名
    "terminal": "Terminal",     # Terminal | iTerm
    "ssh_options": "-o ServerAliveInterval=60",
    "confirm_envs": ["prd"],    # 连接前需要确认的环境
    "auto_pull_minutes": 0,     # 0 = 不自动 git pull
    "creds": {},                # scope -> {"user": str, "has_password": bool}
    "recent": [],               # 最近连接的 server key
}

_cfg_lock = threading.RLock()


# --------------------------------------------------------------------------- utils
def ensure_dirs():
    for d in (DATA_DIR, LAUNCH_DIR):
        if not os.path.isdir(d):
            os.makedirs(d, mode=0o700, exist_ok=True)
    try:
        os.chmod(DATA_DIR, 0o700)
    except OSError:
        pass


def _atomic_write(path, data, mode=0o600):
    tmp = path + ".tmp-" + uuid.uuid4().hex[:6]
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(data)
    os.replace(tmp, path)
    os.chmod(path, mode)


def load_config():
    with _cfg_lock:
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        if os.path.exists(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, encoding="utf-8") as f:
                    cfg.update(json.load(f))
            except Exception as e:  # noqa
                print("配置文件读取失败，使用默认值: %s" % e, file=sys.stderr)
        return cfg


def save_config(cfg):
    with _cfg_lock:
        ensure_dirs()
        _atomic_write(CONFIG_PATH, json.dumps(cfg, ensure_ascii=False, indent=2))


def get_token():
    ensure_dirs()
    if os.path.exists(TOKEN_PATH):
        with open(TOKEN_PATH) as f:
            t = f.read().strip()
            if len(t) >= 32:
                return t
    t = secrets.token_urlsafe(32)
    _atomic_write(TOKEN_PATH, t)
    return t


def env_rank(env):
    e = (env or "").lower()
    return (ENV_ORDER.index(e) if e in ENV_ORDER else len(ENV_ORDER), e)


# --------------------------------------------------------------------------- mini YAML
def _strip_comment(line):
    out, q = [], None
    for i, ch in enumerate(line):
        if q:
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _scalar(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.match(r"^-?\d+$", s):
        return int(s)
    return s


def _flow(s):
    s = s.strip()
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        return [_scalar(x) for x in inner.split(",")] if inner else []
    if s.startswith("{") and s.endswith("}"):
        inner = s[1:-1].strip()
        out = {}
        for part in inner.split(","):
            if ":" in part:
                k, v = part.split(":", 1)
                out[_scalar(k)] = _scalar(v)
        return out
    return _scalar(s)


_KEY_RE = re.compile(r"^(\"[^\"]*\"|'[^']*'|[^\s:\"'][^:]*?)\s*:(?:\s+(.*))?$")


def yaml_lite(text):
    """足够解析环境 yml 的 YAML 子集：映射、列表、标量、注释、块标量。"""
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "..."):
            continue
        s = _strip_comment(raw.replace("\t", "    "))
        if not s.strip():
            continue
        lines.append([len(s) - len(s.lstrip(" ")), s.strip()])
    pos = [0]

    def is_item(c):
        return c == "-" or c.startswith("- ")

    def block(ind):
        if pos[0] >= len(lines):
            return None
        return parse_list(ind) if is_item(lines[pos[0]][1]) else parse_map(ind)

    def parse_map(ind):
        res = {}
        while pos[0] < len(lines):
            i, c = lines[pos[0]]
            if i < ind or (i == ind and is_item(c)):
                break
            if i > ind:
                pos[0] += 1
                continue
            m = _KEY_RE.match(c)
            if not m:
                pos[0] += 1
                continue
            key, rest = _scalar(m.group(1)), m.group(2)
            pos[0] += 1
            if rest is None or rest == "":
                if pos[0] < len(lines) and (lines[pos[0]][0] > ind or
                                            (lines[pos[0]][0] == ind and is_item(lines[pos[0]][1]))):
                    res[key] = block(lines[pos[0]][0])
                else:
                    res[key] = None
            elif rest in ("|", ">", "|-", ">-", "|+", ">+"):
                buf = []
                while pos[0] < len(lines) and lines[pos[0]][0] > ind:
                    buf.append(lines[pos[0]][1])
                    pos[0] += 1
                res[key] = ("\n" if rest[0] == "|" else " ").join(buf)
            else:
                res[key] = _flow(rest)
        return res

    def parse_list(ind):
        res = []
        while pos[0] < len(lines):
            i, c = lines[pos[0]]
            if i != ind or not is_item(c):
                if i > ind:
                    pos[0] += 1
                    continue
                break
            item = c[1:].lstrip()
            if item == "":
                pos[0] += 1
                if pos[0] < len(lines) and lines[pos[0]][0] > ind:
                    res.append(block(lines[pos[0]][0]))
                else:
                    res.append(None)
            elif _KEY_RE.match(item) and not (item[0] in "\"'" and item.endswith(item[0])):
                lines[pos[0]] = [i + (len(c) - len(item)), item]
                res.append(parse_map(lines[pos[0]][0]))
            else:
                res.append(_flow(item))
                pos[0] += 1
        return res

    return block(lines[0][0]) if lines else None


def parse_yaml(text):
    if _pyyaml is not None:
        try:
            return _pyyaml.safe_load(text)
        except Exception:  # noqa  — 回退到内置解析
            pass
    return yaml_lite(text)


# --------------------------------------------------------------------------- scanning
_IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _looks_like_host(v):
    return isinstance(v, str) and ("." in v or _IP_RE.match(v) is not None)


def _is_server(d):
    keys = {str(k).lower() for k in d}
    if keys & {"ip", "ip_address", "ansible_host", "hostname"}:
        return True
    return "name" in keys and _looks_like_host(d.get("name") or d.get("Name"))


def extract_servers(doc, file_env):
    found = []

    def walk(node, env, parent_key):
        if isinstance(node, dict):
            if _is_server(node):
                found.append((env, node))
                return
            for k, v in node.items():
                child_env = env
                if str(parent_key).lower() in ("environment", "environments", "envs"):
                    child_env = str(k)
                walk(v, child_env, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, env, parent_key)

    walk(doc, file_env, "")
    return found


def _norm_env(e):
    e = (e or "").strip().lower()
    return ENV_SYNONYMS.get(e, e)


def _server_record(repo, app, env, node, relfile):
    low = {str(k).lower(): v for k, v in node.items()}

    def g(*keys):
        for k in keys:
            v = low.get(k)
            if v not in (None, ""):
                return str(v).strip()
        return ""

    name = g("name", "hostname", "fqdn")
    ip = g("ip", "ip_address", "ansible_host", "address", "host")
    port = g("port", "ssh_port", "ansible_port") or "22"
    rec = {
        "repo": os.path.basename(repo.rstrip("/")),
        "app": app,
        "env": _norm_env(env),
        "name": name,
        "ip": ip,
        "alias": g("alias"),
        "role": g("role", "roles"),
        "port": int(port) if port.isdigit() else 22,
        "yml_user": g("user", "username", "ansible_user", "ssh_user"),
        "file": relfile,
        "extra": {k: str(v) for k, v in low.items()
                  if k not in ("name", "hostname", "fqdn", "ip", "ip_address", "ansible_host",
                               "address", "host", "alias", "role", "roles", "port", "ssh_port",
                               "ansible_port", "user", "username", "ansible_user", "ssh_user")
                  and not isinstance(v, (dict, list))},
    }
    rec["host_id"] = name or ip
    rec["key"] = "%s|%s|%s|%s" % (rec["repo"], app, rec["env"], rec["host_id"])
    rec["id"] = hashlib.sha1(rec["key"].encode()).hexdigest()[:12]
    return rec


def _tcc_hint(path):
    if IS_MAC and any(os.path.abspath(path).startswith(d + os.sep) or os.path.abspath(path) == d
                      for d in TCC_DIRS):
        return ("macOS 隐私保护拦截了后台进程读取“文稿/桌面/下载”目录。两种解决方法任选其一："
                "① 系统设置 → 隐私与安全性 → 文件和文件夹（或完全磁盘访问权限）里允许 python3；"
                "② 重新运行 install.sh 并选择“为 Hub 单独 clone 一份仓库”。")
    return ""


def scan_repos(repos):
    servers, errors, files = [], [], 0
    seen = set()
    for repo in repos:
        repo = os.path.expanduser(repo.strip())
        if not repo:
            continue
        if not os.path.isdir(repo):
            errors.append({"path": repo, "error": "目录不存在", "hint": "在设置里检查仓库路径。"})
            continue

        def onerr(e, _repo=repo):
            errors.append({"path": getattr(e, "filename", _repo) or _repo, "error": str(e),
                           "hint": _tcc_hint(_repo) if isinstance(e, PermissionError) else ""})

        for root, dirs, fnames in os.walk(repo, onerror=onerr):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            if os.path.basename(root).lower() != "environments":
                continue
            rel_root = os.path.relpath(root, repo)
            parts = rel_root.split(os.sep)
            app = parts[0] if parts and parts[0] not in (".", "environments") else os.path.basename(repo)
            for fn in sorted(fnames):
                if not fn.lower().endswith((".yml", ".yaml")):
                    continue
                fp = os.path.join(root, fn)
                rel = os.path.relpath(fp, repo)
                files += 1
                try:
                    with open(fp, encoding="utf-8") as f:
                        doc = parse_yaml(f.read())
                except PermissionError as e:
                    errors.append({"path": fp, "error": str(e), "hint": _tcc_hint(fp)})
                    continue
                except Exception as e:  # noqa
                    errors.append({"path": fp, "error": "解析失败: %s" % e, "hint": ""})
                    continue
                file_env = os.path.splitext(fn)[0]
                for env, node in extract_servers(doc, file_env):
                    rec = _server_record(repo, app, env or file_env, node, rel)
                    if rec["key"] in seen:
                        continue
                    seen.add(rec["key"])
                    servers.append(rec)
    servers.sort(key=lambda s: (s["app"].lower(), env_rank(s["env"]), s["name"], s["ip"]))
    return {"servers": servers, "errors": errors, "files": files, "scanned_at": time.time()}


class Catalog(object):
    """带短缓存的扫描结果，文件改了下次请求自动刷新。"""

    def __init__(self, ttl=8.0):
        self.ttl = ttl
        self._lock = threading.Lock()
        self._data = None
        self._repos = None

    def get(self, force=False):
        repos = load_config()["repos"]
        with self._lock:
            stale = (self._data is None or force or self._repos != repos or
                     time.time() - self._data["scanned_at"] > self.ttl)
            if stale:
                self._data = scan_repos(repos)
                self._repos = list(repos)
            return self._data

    def find(self, key_or_id):
        for s in self.get()["servers"]:
            if s["key"] == key_or_id or s["id"] == key_or_id:
                return s
        return None


CATALOG = Catalog()


# --------------------------------------------------------------------------- secrets
class MacKeychain(object):
    name = "macOS 钥匙串"
    secure = True

    def _run(self, args):
        return subprocess.run(["/usr/bin/security"] + args, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, timeout=20)

    def set(self, scope, password):
        r = self._run(["add-generic-password", "-U", "-s", KEYCHAIN_SERVICE, "-a", scope,
                       "-l", "WBR SSH Hub (%s)" % scope, "-w", password])
        if r.returncode != 0:
            raise RuntimeError("写入钥匙串失败: %s" % r.stderr.strip())

    def get(self, scope):
        r = self._run(["find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", scope, "-w"])
        if r.returncode != 0:
            return None
        out = r.stdout
        return out[:-1] if out.endswith("\n") else out

    def delete(self, scope):
        self._run(["delete-generic-password", "-s", KEYCHAIN_SERVICE, "-a", scope])


class FileStore(object):
    """非 macOS（仅用于测试）：明文混淆存储在 0600 文件里，不安全。"""
    name = "本地文件（仅测试用，未加密）"
    secure = False

    def _load(self):
        if not os.path.exists(FILE_SECRETS_PATH):
            return {}
        with open(FILE_SECRETS_PATH, encoding="utf-8") as f:
            return json.load(f)

    def set(self, scope, password):
        ensure_dirs()
        d = self._load()
        d[scope] = base64.b64encode(password.encode("utf-8")).decode("ascii")
        _atomic_write(FILE_SECRETS_PATH, json.dumps(d))

    def get(self, scope):
        v = self._load().get(scope)
        return base64.b64decode(v).decode("utf-8") if v is not None else None

    def delete(self, scope):
        d = self._load()
        if d.pop(scope, None) is not None:
            _atomic_write(FILE_SECRETS_PATH, json.dumps(d))


def secret_store():
    if os.environ.get("WBR_HUB_SECRET_BACKEND") == "file" or not IS_MAC:
        return FileStore()
    return MacKeychain()


# --------------------------------------------------------------------------- credentials
def resolve_cred(server, cfg):
    """凭据优先级：单台主机 > 环境 > 默认。用户名和密码来自同一条规则。"""
    creds = cfg.get("creds") or {}
    for scope in ("host:%s" % server["host_id"], "env:%s" % server["env"], "default"):
        c = creds.get(scope)
        if c and (c.get("user") or c.get("has_password")):
            return {"scope": scope,
                    "user": c.get("user") or server.get("yml_user") or cfg.get("default_user") or "",
                    "has_password": bool(c.get("has_password"))}
    return {"scope": None, "user": server.get("yml_user") or cfg.get("default_user") or "",
            "has_password": False}


def ssh_target(server, cfg):
    if cfg.get("address") == "name" and server["name"]:
        return server["name"]
    return server["ip"] or server["name"]


def build_ssh_argv(server, cfg, remote_cmd=None):
    cred = resolve_cred(server, cfg)
    argv = ["ssh"]
    if server.get("port") and int(server["port"]) != 22:
        argv += ["-p", str(server["port"])]
    argv += ["-o", "StrictHostKeyChecking=accept-new"]
    if cred["has_password"]:
        # 只尝试一次密码，避免密码过期/错误时连续失败把 AD 账号锁掉
        argv += ["-o", "NumberOfPasswordPrompts=1"]
    try:
        argv += shlex.split(cfg.get("ssh_options") or "")
    except ValueError:
        pass
    target = ssh_target(server, cfg)
    argv.append("%s@%s" % (cred["user"], target) if cred["user"] else target)
    if remote_cmd:
        argv += list(remote_cmd)
    return argv, cred


def plain_ssh_cmd(server, cfg):
    cred = resolve_cred(server, cfg)
    target = ssh_target(server, cfg)
    parts = ["ssh"]
    if int(server.get("port") or 22) != 22:
        parts += ["-p", str(server["port"])]
    parts.append("%s@%s" % (cred["user"], target) if cred["user"] else target)
    return " ".join(shlex.quote(p) for p in parts)


def askpass_env(scope):
    env = dict(os.environ)
    env.update({"SSH_ASKPASS": ASKPASS_PATH, "SSH_ASKPASS_REQUIRE": "force",
                "DISPLAY": os.environ.get("DISPLAY") or ":0", "WBR_HUB_SCOPE": scope})
    return env


def write_askpass():
    ensure_dirs()
    body = "#!/bin/sh\n# WBR SSH Hub: ssh 调用它来获取密码（从钥匙串读取）\nexec %s %s askpass \"$@\"\n" % (
        shlex.quote(sys.executable), shlex.quote(SCRIPT_PATH))
    _atomic_write(ASKPASS_PATH, body, mode=0o700)


def server_title(s):
    short = re.sub(r"^(wbr_wbrsvc-wbr-|wbr_wbrsvc-|wbr_)", "", s["app"])
    return "%s %s %s" % (short, s["env"].upper(), (s["name"] or s["ip"]).split(".")[0])


# --------------------------------------------------------------------------- terminal launch
def _cleanup_launch_dir(max_age=3600):
    try:
        for fn in os.listdir(LAUNCH_DIR):
            p = os.path.join(LAUNCH_DIR, fn)
            if time.time() - os.path.getmtime(p) > max_age:
                os.remove(p)
    except OSError:
        pass


def make_launch_script(server, cfg):
    argv, cred = build_ssh_argv(server, cfg)
    title = server_title(server)
    q = shlex.quote
    lines = [
        "#!/bin/bash",
        "rm -f \"$0\"  # 启动后自删除，里面不含密码",
        "printf '\\033]0;%%s\\007' %s" % q(title),
    ]
    if cred["has_password"]:
        lines.append("export SSH_ASKPASS=%s SSH_ASKPASS_REQUIRE=force DISPLAY=\"${DISPLAY:-:0}\" WBR_HUB_SCOPE=%s"
                     % (q(ASKPASS_PATH), q(cred["scope"])))
    banner = "▶ %s  [%s]  %s  %s" % (server["app"], server["env"].upper(), server["name"], server["ip"])
    lines += [
        "echo %s" % q(banner),
        "echo %s" % q("  $ " + " ".join(q(a) for a in argv)),
        " ".join(q(a) for a in argv),
        "rc=$?",
        "if [ $rc -eq 255 ]; then",
        "  echo",
        "  echo %s" % q("✗ SSH 连接失败（退出码 255）。如果是 Permission denied，请在 Hub 里更新这条凭据的密码："
                         + (cred["scope"] or "未设置凭据")),
        "fi",
    ]
    ensure_dirs()
    _cleanup_launch_dir()
    path = os.path.join(LAUNCH_DIR, "ssh-%s.command" % uuid.uuid4().hex[:10])
    _atomic_write(path, "\n".join(lines) + "\n", mode=0o700)
    return path


def open_in_terminal(server, cfg):
    path = make_launch_script(server, cfg)
    if not IS_MAC:
        return {"ok": False, "error": "只有 macOS 能自动打开终端。脚本已生成：%s" % path, "script": path}
    term = cfg.get("terminal") or "Terminal"
    if term.lower().startswith("iterm"):
        osa = ('tell application "iTerm"\n'
               '  activate\n'
               '  if (count of windows) = 0 then\n'
               '    create window with default profile\n'
               '  else\n'
               '    tell current window to create tab with default profile\n'
               '  end if\n'
               '  tell current session of current window to write text %s\n'
               'end tell') % json.dumps(shlex.quote(path))
        r = subprocess.run(["/usr/bin/osascript", "-e", osa], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True, timeout=20)
        if r.returncode != 0:
            err = r.stderr.strip()
            if "-1743" in err:
                err = "没有控制 iTerm 的权限：系统设置 → 隐私与安全性 → 自动化 里允许 python3 控制 iTerm。"
            return {"ok": False, "error": err}
    else:
        r = subprocess.run(["/usr/bin/open", "-a", "Terminal", path], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True, timeout=20)
        if r.returncode != 0:
            return {"ok": False, "error": r.stderr.strip() or "无法打开 Terminal"}
    return {"ok": True}


def remember_recent(key):
    with _cfg_lock:
        cfg = load_config()
        rec = [k for k in cfg.get("recent", []) if k != key]
        cfg["recent"] = [key] + rec[:11]
        save_config(cfg)


# --------------------------------------------------------------------------- git
def git_pull(repos):
    results = []
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    for repo in repos:
        repo = os.path.expanduser(repo)
        if not os.path.isdir(os.path.join(repo, ".git")):
            results.append({"repo": repo, "ok": False, "output": "不是 git 仓库"})
            continue
        try:
            r = subprocess.run(["git", "-C", repo, "pull", "--ff-only"], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True, timeout=90, env=env)
            results.append({"repo": repo, "ok": r.returncode == 0, "output": r.stdout.strip()[-800:]})
        except Exception as e:  # noqa
            results.append({"repo": repo, "ok": False, "output": str(e)})
    return results


def auto_pull_loop():
    last = 0.0
    while True:
        time.sleep(30)
        cfg = load_config()
        mins = int(cfg.get("auto_pull_minutes") or 0)
        if mins > 0 and time.time() - last >= mins * 60:
            last = time.time()
            res = git_pull(cfg["repos"])
            for r in res:
                if not r["ok"]:
                    print("[auto-pull] %s: %s" % (r["repo"], r["output"]), file=sys.stderr)
            CATALOG.get(force=True)


# --------------------------------------------------------------------------- HTTP
def public_server(s, cfg):
    cred = resolve_cred(s, cfg)
    d = dict(s)
    d.update({"user": cred["user"], "cred_scope": cred["scope"], "has_password": cred["has_password"],
              "ssh_cmd": plain_ssh_cmd(s, cfg),
              "confirm": s["env"] in [e.lower() for e in cfg.get("confirm_envs", [])]})
    return d


def settings_payload(cfg, data=None):
    data = data or CATALOG.get()
    envs = sorted({s["env"] for s in data["servers"]}, key=env_rank)
    store = secret_store()
    return {
        "repos": cfg["repos"], "default_user": cfg["default_user"], "address": cfg["address"],
        "terminal": cfg["terminal"], "ssh_options": cfg["ssh_options"],
        "confirm_envs": cfg["confirm_envs"], "auto_pull_minutes": cfg["auto_pull_minutes"],
        "creds": cfg.get("creds", {}), "envs": envs,
        "secret_backend": store.name, "secret_secure": store.secure,
        "version": VERSION, "platform": sys.platform, "data_dir": DATA_DIR,
    }


def _clean_str(v, maxlen=500):
    if not isinstance(v, str):
        raise ValueError("类型错误")
    v = v.strip()
    if len(v) > maxlen or any(ord(c) < 32 for c in v):
        raise ValueError("包含非法字符或过长")
    return v


def update_settings(body):
    with _cfg_lock:
        cfg = load_config()
        if "repos" in body:
            repos = body["repos"]
            if isinstance(repos, str):
                repos = repos.splitlines()
            cfg["repos"] = [_clean_str(r, 1000) for r in repos if str(r).strip()]
        if "default_user" in body:
            u = _clean_str(body["default_user"], 64)
            if u and not re.match(r"^[A-Za-z0-9_.\-\\@]+$", u):
                raise ValueError("用户名包含非法字符")
            cfg["default_user"] = u
        if "address" in body:
            if body["address"] not in ("ip", "name"):
                raise ValueError("address 只能是 ip 或 name")
            cfg["address"] = body["address"]
        if "terminal" in body:
            if body["terminal"] not in ("Terminal", "iTerm"):
                raise ValueError("terminal 只能是 Terminal 或 iTerm")
            cfg["terminal"] = body["terminal"]
        if "ssh_options" in body:
            opts = _clean_str(body["ssh_options"], 500)
            shlex.split(opts)  # 校验引号
            cfg["ssh_options"] = opts
        if "confirm_envs" in body:
            cfg["confirm_envs"] = [_norm_env(_clean_str(e, 40)) for e in body["confirm_envs"] if e]
        if "auto_pull_minutes" in body:
            cfg["auto_pull_minutes"] = max(0, min(1440, int(body["auto_pull_minutes"])))
        save_config(cfg)
        return cfg


def update_cred(body):
    scope = body.get("scope", "")
    if not SCOPE_RE.match(scope or ""):
        raise ValueError("无效的凭据范围")
    store = secret_store()
    with _cfg_lock:
        cfg = load_config()
        creds = cfg.setdefault("creds", {})
        c = creds.get(scope, {"user": "", "has_password": False})
        if "user" in body:
            u = _clean_str(body.get("user") or "", 64)
            if u and not re.match(r"^[A-Za-z0-9_.\-\\@]+$", u):
                raise ValueError("用户名包含非法字符")
            c["user"] = u
        pw = body.get("password")
        if body.get("clear_password"):
            store.delete(scope)
            c["has_password"] = False
        elif isinstance(pw, str) and pw != "":
            if len(pw) > 1024 or "\n" in pw:
                raise ValueError("密码格式不正确")
            store.set(scope, pw)
            c["has_password"] = True
        if c.get("user") or c.get("has_password"):
            creds[scope] = c
        else:
            creds.pop(scope, None)
        save_config(cfg)
        return cfg


def delete_cred(scope):
    if not SCOPE_RE.match(scope or ""):
        raise ValueError("无效的凭据范围")
    secret_store().delete(scope)
    with _cfg_lock:
        cfg = load_config()
        cfg.get("creds", {}).pop(scope, None)
        save_config(cfg)
        return cfg


class Handler(BaseHTTPRequestHandler):
    server_version = "WBRSSHHub/" + VERSION
    protocol_version = "HTTP/1.1"
    token = None

    def log_message(self, fmt, *args):
        if os.environ.get("WBR_HUB_DEBUG"):
            BaseHTTPRequestHandler.log_message(self, fmt, *args)

    # -- helpers
    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in ("127.0.0.1:%d" % PORT, "localhost:%d" % PORT)

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                             "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                             "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _authed(self):
        t = self.headers.get("X-Hub-Token") or ""
        return secrets.compare_digest(t.encode(), (self.token or "").encode())

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1024 * 1024:
            raise ValueError("请求太大")
        if n and "application/json" not in (self.headers.get("Content-Type") or ""):
            raise ValueError("需要 JSON")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    # -- routes
    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden host"})
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            with open(os.path.join(WEB_DIR, "index.html"), encoding="utf-8") as f:
                html = f.read().replace("__HUB_TOKEN__", self.token)
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/favicon.svg":
            p = os.path.join(WEB_DIR, "favicon.svg")
            if os.path.exists(p):
                with open(p, "rb") as f:
                    return self._send(200, f.read(), "image/svg+xml")
        if u.path == "/api/health":
            d = CATALOG.get()
            return self._send(200, {"ok": True, "version": VERSION, "servers": len(d["servers"]),
                                    "files": d["files"], "errors": d["errors"][:5]})
        if not u.path.startswith("/api/"):
            return self._send(404, {"error": "not found"})
        if not self._authed():
            return self._send(401, {"error": "unauthorized"})
        try:
            if u.path == "/api/servers":
                force = parse_qs(u.query).get("refresh", ["0"])[0] == "1"
                data = CATALOG.get(force=force)
                cfg = load_config()
                return self._send(200, {
                    "servers": [public_server(s, cfg) for s in data["servers"]],
                    "errors": data["errors"], "files": data["files"],
                    "scanned_at": data["scanned_at"], "recent": cfg.get("recent", []),
                    "settings": settings_payload(cfg, data)})
            if u.path == "/api/settings":
                return self._send(200, settings_payload(load_config()))
        except Exception as e:  # noqa
            return self._send(500, {"error": str(e)})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden host"})
        if not self._authed():
            return self._send(401, {"error": "unauthorized"})
        u = urlparse(self.path)
        try:
            body = self._body()
            if u.path == "/api/connect":
                s = CATALOG.find(body.get("key") or body.get("id") or "")
                if not s:
                    return self._send(404, {"error": "找不到这台服务器，可能 yml 已变更，请刷新"})
                cfg = load_config()
                res = open_in_terminal(s, cfg)
                if res.get("ok"):
                    remember_recent(s["key"])
                return self._send(200 if res.get("ok") else 500, res)
            if u.path == "/api/settings":
                cfg = update_settings(body)
                return self._send(200, settings_payload(cfg, CATALOG.get(force="repos" in body)))
            if u.path == "/api/cred":
                return self._send(200, settings_payload(update_cred(body)))
            if u.path == "/api/cred/delete":
                return self._send(200, settings_payload(delete_cred(body.get("scope", ""))))
            if u.path == "/api/pull":
                res = git_pull(load_config()["repos"])
                CATALOG.get(force=True)
                return self._send(200, {"results": res})
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:  # noqa
            return self._send(500, {"error": str(e)})
        return self._send(404, {"error": "not found"})


def cmd_serve(_args):
    ensure_dirs()
    write_askpass()
    if not os.path.exists(CONFIG_PATH):
        save_config(load_config())
    Handler.token = get_token()
    threading.Thread(target=auto_pull_loop, daemon=True).start()
    httpd = ThreadingHTTPServer((BIND, PORT), Handler)
    httpd.daemon_threads = True
    print("[%s] WBR SSH Hub %s 已启动: http://%s:%d" % (time.strftime("%F %T"), VERSION, BIND, PORT),
          flush=True)

    def first_scan():
        # 放在后台线程：macOS 首次读取“文稿”目录可能弹权限框并阻塞，不能挡住 HTTP 服务
        d = CATALOG.get(force=True)
        print("  扫描完成：%d 台服务器, %d 个 yml, %d 个错误" % (len(d["servers"]), d["files"], len(d["errors"])),
              flush=True)
        for e in d["errors"][:5]:
            print("  ! %s: %s %s" % (e["path"], e["error"], e.get("hint", "")), flush=True)

    threading.Thread(target=first_scan, daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


# --------------------------------------------------------------------------- CLI
def _match(s, tokens):
    hay = " ".join([s["app"], s["env"], s["alias"], s["name"], s["ip"], s["role"], s["repo"]]).lower()
    for t in tokens:
        t = ENV_SYNONYMS.get(t, t)
        if t not in hay:
            return False
    return True


def _print_table(rows):
    if not rows:
        return
    w_app = min(48, max(len(r["app"]) for r in rows))
    w_name = max(len(r["name"]) for r in rows)
    for i, s in enumerate(rows, 1):
        print("%3d  %-5s %-*s  %-*s  %-15s" % (i, s["env"].upper(), w_app, s["app"][:w_app],
                                                w_name, s["name"], s["ip"]))


def cmd_ls(args):
    data = CATALOG.get(force=True)
    tokens = [a.lower() for a in args]
    rows = [s for s in data["servers"] if _match(s, tokens)]
    _print_table(rows)
    for e in data["errors"]:
        print("! %s: %s %s" % (e["path"], e["error"], e.get("hint", "")), file=sys.stderr)
    print("\n%d / %d 台服务器" % (len(rows), len(data["servers"])), file=sys.stderr)


def cmd_connect(args):
    remote = []
    if "--" in args:
        i = args.index("--")
        args, remote = args[:i], args[i + 1:]
    data = CATALOG.get(force=True)
    tokens = [a.lower() for a in args]
    rows = [s for s in data["servers"] if _match(s, tokens)]
    if not rows:
        print("没有匹配“%s”的服务器。用 `wssh ls` 看全部。" % " ".join(args), file=sys.stderr)
        return 1
    if len(rows) > 1:
        _print_table(rows[:60])
        if len(rows) > 60:
            print("……共 %d 条，请加关键词缩小范围" % len(rows))
        try:
            pick = input("选择编号 (回车取消): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 1
        if not pick.isdigit() or not (1 <= int(pick) <= min(60, len(rows))):
            return 1
        s = rows[int(pick) - 1]
    else:
        s = rows[0]
    cfg = load_config()
    if s["env"] in [e.lower() for e in cfg.get("confirm_envs", [])] and not remote:
        try:
            if input("⚠ 即将连接 %s 环境 %s (%s)，确认? [y/N] " % (
                    s["env"].upper(), s["name"], s["ip"])).strip().lower() not in ("y", "yes"):
                return 1
        except (EOFError, KeyboardInterrupt):
            return 1
    argv, cred = build_ssh_argv(s, cfg, remote)
    env = dict(os.environ)
    if cred["has_password"]:
        write_askpass()
        env = askpass_env(cred["scope"])
    if sys.stdout.isatty():
        sys.stdout.write("\033]0;%s\007" % server_title(s))
    print("▶ %s [%s] %s %s" % (s["app"], s["env"].upper(), s["name"], s["ip"]), file=sys.stderr)
    remember_recent(s["key"])
    ssh = shutil.which("ssh") or "/usr/bin/ssh"
    os.execvpe(ssh, argv, env)


def cmd_askpass(args):
    prompt = " ".join(args)
    low = prompt.lower()
    scope = os.environ.get("WBR_HUB_SCOPE", "")
    if scope and ("password" in low or "密码" in prompt):
        pw = secret_store().get(scope)
        if pw is not None:
            sys.stdout.write(pw + "\n")
            return 0
    # 其它提示（如 OTP / passcode / yes-no），回到终端问用户本人
    try:
        if "yes/no" in low:
            with open("/dev/tty", "r+") as tty:
                tty.write(prompt)
                tty.flush()
                ans = tty.readline().strip()
        else:
            ans = getpass.getpass(prompt)
    except Exception:  # noqa
        return 1
    sys.stdout.write(ans + "\n")
    return 0


def cmd_init(args):
    ensure_dirs()
    cfg = load_config()
    if "--repo" in args:
        cfg["repos"] = [os.path.abspath(os.path.expanduser(args[args.index("--repo") + 1]))]
    if "--auto-pull" in args:
        cfg["auto_pull_minutes"] = int(args[args.index("--auto-pull") + 1])
    save_config(cfg)
    write_askpass()
    get_token()
    print("配置已写入 %s" % CONFIG_PATH)


def cmd_agent_plist(_args):
    import plistlib
    log = os.path.join(HOME, "Library", "Logs", "wbr-ssh-hub.log")
    pl = {
        "Label": APP_LABEL,
        "ProgramArguments": [sys.executable, SCRIPT_PATH, "serve"],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "WorkingDirectory": DATA_DIR,
        "EnvironmentVariables": {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "PYTHONUNBUFFERED": "1", "LANG": "en_US.UTF-8",
            "WBR_HUB_PORT": str(PORT), "WBR_HUB_HOME": DATA_DIR,
        },
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }
    sys.stdout.write(plistlib.dumps(pl).decode("utf-8"))


def cmd_ui(_args):
    url = "http://127.0.0.1:%d/" % PORT
    opener = "/usr/bin/open" if IS_MAC else shutil.which("xdg-open")
    if opener:
        subprocess.call([opener, url])
    else:
        print(url)


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    table = {"serve": cmd_serve, "ls": cmd_ls, "list": cmd_ls, "askpass": cmd_askpass,
             "init": cmd_init, "agent-plist": cmd_agent_plist, "ui": cmd_ui,
             "connect": cmd_connect, "version": lambda a: print(VERSION)}
    if cmd in table:
        return table[cmd](rest) or 0
    return cmd_connect(argv) or 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
