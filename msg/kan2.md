403 表示 TLS 握手已经成功了，config server 信任这张证书的 CA。是服务端的授权规则拒绝了这次请求，最常见的原因是 config server 有一份客户端证书 CN 白名单，里面没有 `wwl.api.dev.td.com`。

### 先排除是 URL 写错
用 watchlist 现在正在用的 webbroker 证书，请求同一个 URL：
```bash
keytool -importkeystore -srckeystore /webAS/config/ssl/webbroker.delta.td.com.jks \
  -destkeystore /tmp/wb.p12 -deststoretype PKCS12
curl -sv --cert-type P12 --cert /tmp/wb.p12:'<密码>' \
  https://webbroker.config.dev.td.com:19988/<app名>/dev -o /dev/null 2>&1 | grep -E "HTTP/|subject"
rm /tmp/wb.p12
```
- **webbroker 证书返回 200**：URL 没问题，就是白名单的原因，看下面的方案。
- **webbroker 证书也返回 403**：问题出在 URL，比如 app 名、profile 或 label 写错了，或者 config server 还要求额外的认证（例如 basic auth）。你可以从 watchlist 的启动日志里找 `Fetching config from server at` 那一行，照着它实际请求的路径再测。

### 如果确认是白名单
**长期方案**：找 config server 团队，把 `CN=wwl.api.dev.td.com` 加进白名单。加好之后再按上一条回复的做法，让一个 jks 同时承担两种用途。

**现在先解决开发者的问题**：先把两种用途拆开。config mTLS 继续用 webbroker 证书，app TLS 换成 wwl 证书：
```properties
# app TLS → wwl
server.ssl.key-store=file:/app/webAS/config/ssl/wwl.api.dev.td.com.jks
server.ssl.key-store-password=<wwl密码>
server.ssl.key-alias=wwl.api.dev.td.com
server.ssl.key-password=<wwl密码>
server.ssl.key-store-type=jks

# config mTLS → 继续用 webbroker，不要再引用 ${server.ssl.*}
spring.cloud.config.tls.enabled=true
spring.cloud.config.tls.key-store=file:/webAS/config/ssl/webbroker.delta.td.com.jks
spring.cloud.config.tls.key-store-type=jks
spring.cloud.config.tls.key-store-password=<webbroker密码>
spring.cloud.config.tls.key-password=<webbroker密码>
spring.cloud.config.tls.trust-store=file:/webAS/config/ssl/cacerts
spring.cloud.config.tls.trust-store-type=jks
spring.cloud.config.tls.trust-store-password=changeit
```
这样改完，8443 端口提供的是 wwl 证书，开发者那边主机名不匹配的错误就消失了，config server 那边也不受影响。白名单加好以后，再把 `spring.cloud.config.tls.*` 改回引用 `${server.ssl.*}` 就可以了。