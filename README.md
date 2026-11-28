# welo小圈 轻量级 H5 即时通讯服务器配置与 PWA 离线推送避坑指南

![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/Python-3.10+-green.svg)
![Django](https://img.shields.io/badge/Django-Channels-092E20.svg)
![PWA](https://img.shields.io/badge/PWA-Web%20Push-orange.svg)
![Release](https://img.shields.io/badge/release-v1.1.0-brightgreen.svg)

> **Lightweight H5 Instant Messaging & PWA Offline Push Starter Kit**  
> A minimal, runnable open-source architecture based on Django Channels, Redis, Nginx WebSocket reverse proxy, Service Worker Web Push, and Brevo transactional email for account security.

这是一份面向独立开发者、站长与前端工程师的 **可运行开源骨架**：内置最小化 H5 一对一文字 IM（Django + Channels）、生产级 Nginx WebSocket 反代配置、Redis 编排、PWA 离线推送前端模板，以及 **绑定邮箱 / 忘记密码（Brevo 事务邮件）**。

项目旨在解决 H5 IM 部署中最常见的痛点：**WSS 长连接 60 秒断连、Nginx `Upgrade` 请求头丢失、移动端 PWA 离线通知唤醒、账号安全自助重置密码**。

🔗 **在线体验 Demo**：[WeloIM 网页版即时通讯演示](https://www.weloim.com/)

---

## 📂 仓库目录结构

```text
.
├── README.md                         # 部署指南与架构避坑说明
├── LICENSE                           # MIT 开源协议
├── docker-compose.yml                # Redis + Nginx 一键编排模板
├── nginx/im-websocket.conf           # WebSocket / WSS 反向代理核心配置
├── pwa-push-demo/sw-push-template.js # PWA 离线推送 Service Worker 监听骨架
├── chat/                             # 最小 IM 核心逻辑（注册登录 / 好友 / 单聊 / WS）
├── im_guide/                         # Django ASGI 项目配置
├── templates/ + static/              # 移动端浏览器自适应聊天演示页
└── .env.example                      # 环境变量配置模板
```

## 🚀 本地 3 分钟快速启动

### 1. 启动后端与演示前端

```bash
python -m venv .venv
# Windows 激活环境: .venv\Scripts\activate
source .venv/bin/activate

pip install -r requirements.txt

# 初始化环境变量（Windows 请用 copy .env.example .env）
cp .env.example .env

python manage.py migrate
python manage.py runserver 0.0.0.0:2083
```

打开浏览器访问 [http://127.0.0.1:2083/](http://127.0.0.1:2083/)（建议使用手机模拟器模式体验）：

1. 注册两个测试账号  
2. 搜索并互相添加好友、通过验证  
3. 进入聊天窗口，体验实时双向收发消息  

### 2. 启动可选基础设施（Redis + Nginx）

```bash
docker compose up -d
# 启动后可通过 Nginx 入口访问: http://127.0.0.1:8080/（自动反代至本机 :2083）
```

生产环境建议：在 `.env` 中设置 `USE_REDIS=1` 与 `REDIS_URL=redis://127.0.0.1:6379/0`，使用 Daphne 或 Uvicorn 托管 ASGI 进程，并将 SSL/TLS 证书终止配置在 Nginx 层。

## 🔐 v1.1.0 账号安全：绑定邮箱与忘记密码（Brevo）

关键词：账号安全、绑定邮箱、邮箱验证码、忘记密码、自助重置密码、Brevo 邮件 API、事务邮件。

### 用户能力

- **设置 → 账号与安全 → 绑定邮箱**：填邮箱 → 获取 6 位验证码 → 确认绑定（邮箱全站唯一，存小写）。
- **换绑**：已绑定用户须再输入登录密码，再向新邮箱发码确认。
- **登录页 → 忘记密码**：已绑邮箱可自助重置；未绑定只提示联系客服（默认 `@welo002`），**不会假发信**。
- 连续失败约 3 次出现加减法图形验证码；重置成功后踢掉该账号其它登录会话。

### 邮件服务接入（Brevo Transactional API）

在 `.env`（勿入库）配置：

```env
BREVO_API_KEY=xkeysib-xxxxxxxx   # 必须是 API Key（xkeysib-），不要用 SMTP 的 xsmtpsib-
BREVO_SENDER_EMAIL=noreply@your-domain.com   # 须在 Brevo 验证通过的发件地址
BREVO_SENDER_NAME=WeloIM Demo                # 可选
BREVO_SITE_URL=https://www.weloim.com        # 可选，邮件正文站点链接
ACCOUNT_SUPPORT_TG=@welo002                  # 可选，未绑邮箱时的人工协助
```

说明：

- 发信用 Brevo **HTTP API**，不是本机 SMTP。
- 未配齐 Key / 发件邮箱时，前台提示「邮件服务暂未开通」，不 silent fail。
- 验证码：6 位数字、约 10 分钟有效、发送冷却约 60 秒。
- 生产发件域须在 Brevo 完成域名/发件人验证，否则易进垃圾箱或拒发。

## 🛠️ 核心架构与部署避坑要点

### 1. 消息安全：严格遵循「先落库，再广播」

- **绝不信任客户端身份**：前端 WebSocket 帧携带的 `sender` 或 `user_id` 一律忽略，服务端仅通过认证后的 `scope["user"]` 绑定身份。
- **顺序不可逆**：服务端收到消息后必须执行 **写入数据库（Persist） → 触发频道广播（`group_send`）**，严禁先推后写，防止消息丢失或产生幻读。

### 2. Nginx 反向代理 WebSocket 防断连

完整配置见 [`nginx/im-websocket.conf`](nginx/im-websocket.conf)。部署时必须确保以下核心指令生效：

```nginx
proxy_http_version 1.1;
proxy_set_header Upgrade $http_upgrade;
proxy_set_header Connection $connection_upgrade;
proxy_read_timeout 3600s;  # 防止 Nginx 默认 60 秒无数据传输主动掐断长连接
proxy_buffering off;       # 关闭代理缓冲，确保实时消息帧零延迟下发
```

### 3. PWA 离线推送与系统级唤醒

完整监听代码见 [`pwa-push-demo/sw-push-template.js`](pwa-push-demo/sw-push-template.js)：

- **`push` 事件**：浏览器处于后台甚至关闭标签页时，由 Service Worker 唤醒系统通知栏。
- **`notificationclick` 事件**：用户点击通知后，优先检索并聚焦已打开的聊天窗口（`clients.matchAll`），不存在则调用 `clients.openWindow` 拉起页面。
- **iOS 端特殊避坑**：iOS 16.4+ 支持 Web Push，但前提是用户必须通过 Safari 的「分享 → 添加到主屏幕」安装 PWA 后才能触发权限弹窗。

### 4. Channel Layer 选型

- **单机开发**：默认启用内存级 `InMemoryChannelLayer`，零依赖即可跑通。
- **多进程 / 分布式部署**：必须切换为 `channels_redis`，否则不同 Worker 进程之间的用户无法互相推送消息。

## 📌 开源骨架 vs 商业完整版说明

本仓库定位为轻量级技术验证与部署参考骨架，刻意保持代码精简：

- **已包含**：基础账号体系、好友关系链、一对一文本聊天、WebSocket 断线重连基础、PWA 推送前端模板、绑定邮箱 / 忘记密码（Brevo）。
- **未包含**：群组聊天与权限管理、富媒体（语音/图片/短视频）分片传输、消息已读回执与漫游同步、完整多端互踢运营套件、后台风控与敏感词过滤。

如果您正在寻找开箱即用、支持高并发与全套运营能力的成熟产品，欢迎了解完整方案：

- 🌐 产品官网与在线体验：[WeloIM 轻量级 H5 即时通讯平台](https://www.weloim.com/)
- 🏢 独立部署与源码授权：[WeloIM 企业级私有化部署方案](https://www.weloim.com/solutions/private-deployment/)

## ❓ 常见问题与排错 (FAQ)

**Q：本地 WebSocket 正常，上线后浏览器报 `WebSocket connection failed` 或 Nginx `400 Bad Request`？**  
A：多半是反代没透传 `Upgrade` / `Connection`，或 HTTPS 站点仍用 `ws://`（应改为 `wss://`）。对照 [`nginx/im-websocket.conf`](nginx/im-websocket.conf)，确认 `proxy_http_version 1.1` 与 `$connection_upgrade` 已生效。

**Q：iOS Safari 收不到 PWA 推送？**  
A：iOS 16.4+ 才支持 Web Push，且用户必须先「分享 → 添加到主屏幕」安装 PWA 后，才会出现通知权限弹窗；普通标签页内无法稳定订阅。

**Q：绑定邮箱提示「邮件服务暂未开通」？**  
A：检查 `.env` 是否同时配置了以 `xkeysib-` 开头的 `BREVO_API_KEY` 与已验证的 `BREVO_SENDER_EMAIL`。SMTP 形态的 `xsmtpsib-` 密钥不能用于本模板的 HTTP API。

## 📄 License

本项目基于 [MIT License](LICENSE) 开源，您可以自由用于学习研究、二次开发或作为生产环境的服务器配置参考。

---

**企业级私有化部署**：[WeloIM 企业级私有化部署方案](https://www.weloim.com/solutions/private-deployment/) · **官网**：[WeloIM 轻量级 H5 即时通讯系统](https://www.weloim.com/)
