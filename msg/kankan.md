这张 wwl 证书可以直接用，config mTLS 和 app TLS 用它一张就够了，不需要分成两张证书。

检查结果：

| 项目 | 结果 | 判断 |
|---|---|---|
| EKU | Client Auth + Server Auth | ✅ 两种用途都能用 |
| Issuer | TDIssuing01CA_Dev | ✅ 和 quotes 同一条链，config server 应该信任 |
| SAN | wwl.api.dev.td.com | ✅ 主机名匹配 |
| 有效期 | 2026-11-19 ~ 2029-11-18 | ✅ |
| pem 里的证书数 | 4 张 | ✅ 应该是叶子 + Issuing + Policy + Root 的完整链，所以不用从 quotes 的 jks 导证书链 |

### 1. 先确认私钥和证书是一对、链的顺序正确
```bash
cd /app/webAS/config/ssl
# 两个 hash 必须完全一样
openssl x509 -in wwl.api.dev.td.com.crt.pem -noout -pubkey | openssl sha256
openssl pkey -in wwl.api.dev.td.com.key.pem -pubout | openssl sha256
# 查看链的顺序：第一张应该是 wwl，后面依次是 Issuing → Policy → Root
openssl crl2pkcs7 -nocrl -certfile wwl.api.dev.td.com.crt.pem | openssl pkcs7 -print_certs -noout
```

### 2. 转成 jks
```bash
openssl pkcs12 -export -in wwl.api.dev.td.com.crt.pem -inkey wwl.api.dev.td.com.key.pem \
  -name wwl.api.dev.td.com -out /tmp/wwl.p12          # 会提示设置密码

keytool -importkeystore -srckeystore /tmp/wwl.p12 -srcstoretype PKCS12 \
  -destkeystore wwl.api.dev.td.com.jks -deststoretype JKS
rm /tmp/wwl.p12

keytool -list -v -keystore wwl.api.dev.td.com.jks | grep -E "Alias|Entry type|Certificate chain length|Owner"
```
确认 `Entry type: PrivateKeyEntry`，并且 `Certificate chain length: 4`。

### 3. 修改 bootstrap.properties（先备份）
```properties
server.ssl.key-store=file:/app/webAS/config/ssl/wwl.api.dev.td.com.jks
server.ssl.key-store-password=<新密码>
server.ssl.key-alias=wwl.api.dev.td.com
server.ssl.key-password=<新密码>
server.ssl.key-store-type=jks
```
`spring.cloud.config.tls.*` 这几行不用动，它们会跟着引用新的 jks。

另外有一点要核对：bootstrap 里写的路径是 `/webAS/config/ssl`，nginx 里写的是 `/app/webAS/config/ssl`。用 `ls -l /webAS` 看一下前者是不是指向后者的软链接，最后两处统一用一个真实存在的路径。

### 4. 重启前后各验证一次
```bash
# 重启前：用新证书测试 config server 是否接受（返回 200 就可以）
curl -v --cert-type P12 --cert /tmp/wwl.p12:'<密码>' \
  https://webbroker.config.dev.td.com:19988/<app名>/dev
# 重启后：8443 应该返回 wwl 证书
openssl s_client -connect localhost:8443 -servername wwl.api.dev.td.com </dev/null 2>/dev/null \
  | openssl x509 -noout -subject -ext subjectAltName
```
注意：第 2 步已经把 `/tmp/wwl.p12` 删掉了。想在重启前先跑上面的 curl 测试，就先别删，测完再删。

如果 curl 返回 401 或 403，说明 config server 有客户端 CN 白名单，需要找 config server 团队把 `wwl.api.dev.td.com` 加进去。

另外，这张证书的 SAN 里只有 dev 的域名。将来上 sys 或更高的环境，需要另外申请证书，可以像 quotes 那样把多个环境的域名一起写进 SAN。