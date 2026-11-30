重启前建议检查这几项，任何一项不通过都不要重启。

### 1. 文件本身
```bash
cd /app/webAS/config/wbr-watchlist-rest/dev
diff bootstrap.properties.bak bootstrap.properties     # 确认只改了预期的行
grep -E "^\s*[^#].*=" bootstrap.properties | cut -d= -f1 | sort | uniq -d   # 有输出说明有重复 key
grep -nE "\s+$" bootstrap.properties                    # 行尾空格会被当成密码的一部分
```
三条检查都应该没有异常：diff 里只有你改的行，后两条命令没有任何输出。

### 2. 文件路径存在，并且 app 用户读得到
```bash
for f in /app/webAS/config/ssl/wwl.api.dev.td.com.jks \
         /webAS/config/ssl/webbroker.delta.td.com.jks \
         /webAS/config/ssl/cacerts; do
  ls -lL "$f" && test -r "$f" && echo "OK $f"
done
```
用 `twbrsrvid`（也就是运行服务的那个用户）执行，三个文件都应该打印出 `OK`。如果 wwl 的 jks 是用别的用户生成的，要先 `chown`/`chmod`。

### 3. 密码和 alias 都对得上（用 bootstrap 里原样的值）
```bash
# app TLS：store 密码和 alias
keytool -list -keystore /app/webAS/config/ssl/wwl.api.dev.td.com.jks \
  -storepass '<wwl密码>' -alias wwl.api.dev.td.com

# 验证 key 密码：能导出就说明 key 密码正确
keytool -importkeystore -srckeystore /app/webAS/config/ssl/wwl.api.dev.td.com.jks \
  -srcstorepass '<wwl密码>' -srcalias wwl.api.dev.td.com -srckeypass '<wwl key密码>' \
  -destkeystore /tmp/chk.p12 -deststoretype PKCS12 -deststorepass tmp12345 && rm /tmp/chk.p12

# config mTLS：webbroker 的 jks 和 truststore
keytool -list -keystore /webAS/config/ssl/webbroker.delta.td.com.jks -storepass '<webbroker密码>' | head -5
keytool -list -keystore /webAS/config/ssl/cacerts -storepass changeit | head -3
```
每条命令都应该成功，不能出现 `password was incorrect` 或 `Alias does not exist`。

### 4. config server 还能用 webbroker 证书访问
如果上一步的 curl 已经返回 200，这一项就已经确认过了。

### 5. 准备好回滚
```bash
cp bootstrap.properties bootstrap.properties.new   # 新版本留一份
# 出问题时：cp bootstrap.properties.bak bootstrap.properties 然后重启
```

---

**重启以后按顺序检查：**
1. 看启动日志：`Fetching config from server at` 之后不能有 SSL 报错，`Tomcat started on port 8443` 要正常出现。
2. 8443 应该返回 wwl 证书：
   ```bash
   openssl s_client -connect localhost:8443 </dev/null 2>/dev/null | openssl x509 -noout -subject
   ```
3. 通过 nginx 走 443 访问一次接口，应该返回正常数据，不能是 502。
4. 请开发者重新跑一次 watchlist 的调用，确认之前那个 `SSLPeerUnverifiedException` 不再出现。