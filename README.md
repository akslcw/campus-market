# Campus Market · 校园二手交易平台

[![CI](https://github.com/akslcw/campus-market/actions/workflows/ci.yml/badge.svg)](https://github.com/akslcw/campus-market/actions/workflows/ci.yml)

全栈校园二手交易平台，包含用户端 Web、管理后台、Spring Boot 3 API 服务，以及基于 DeepSeek 的商品内容审核与文案优化能力，支持 Docker Compose 多阶段构建一键部署。

## 架构概览

```text
Browser
  ├── /        ──► Nginx ──► campus-market-web (Vue 3 + Element Plus)
  ├── /admin   ──► Nginx ──► campus-market-admin (Vue 3 + PureAdmin)
  └── /api     ──► Nginx ──► campus-market-server (Spring Boot 3 + Sa-Token)
                                  ├── MySQL 8 (业务数据)
                                  ├── Local Volume (图片上传)
                                  └── DeepSeek API (内容审核 / 文案优化，可降级)
```

## 核心功能

- **用户端（`campus-market-web`）**：商品浏览、分类筛选、关键词搜索、商品发布与多图上传、个人在售/已售管理、AI 辅助优化商品描述。
- **管理端（`campus-market-admin`）**：基于 Sa-Token JWT 的角色鉴权、商品人工审核、分类管理、用户状态管理。
- **服务端（`campus-market-server`）**：Spring Boot 3.5 + MyBatis-Plus + SpringDoc OpenAPI；接入 DeepSeek 内容合规检查与文案优化，未配置 Key 或上游超时时优雅降级。

## 目录结构

```text
campus-market/
├─ campus-market-server/   # Spring Boot 3 后端 + SQL 初始化 + Docker 配置
├─ campus-market-web/      # Vue 3 + Vite 用户端
├─ campus-market-admin/    # Vue 3 + Vite 管理端
├─ compose.yml             # MySQL + Backend + Multi-stage Nginx 编排
├─ .env.example            # 环境变量模板
└─ .github/workflows/      # 后端单测、前端构建与测试 CI
```

## 快速启动

### 1. 配置环境变量

```bash
cp .env.example .env
```

按需填写 `.env`：

| 变量 | 说明 |
| --- | --- |
| `MYSQL_ROOT_PASSWORD` | MySQL root 密码 |
| `JWT_SECRET_KEY` | Sa-Token JWT 签名密钥（建议使用长随机字符串） |
| `ADMIN_USERNAME` | 启动时自动初始化的管理员用户名（默认 `admin`） |
| `ADMIN_INITIAL_PASSWORD` | 管理员初始密码（首次启动生效；留空则跳过初始化） |
| `DEEPSEEK_API_KEY` | DeepSeek API Key（可选，留空时仅关闭 AI 审核与优化能力） |
| `HTTP_PORT` | Nginx 对外端口（默认 `80`） |

### 2. 启动服务

Nginx 镜像采用多阶段 Docker 构建，会在构建期自动编译 `campus-market-web` 与 `campus-market-admin`，无需预先在宿主机构建前端产物：

```bash
docker compose up -d --build
```

### 3. 访问入口

假设 `HTTP_PORT=80`：

- 用户端：`http://localhost/`
- 管理端：`http://localhost/admin`
- OpenAPI 文档：`http://localhost/swagger-ui.html` / `http://localhost/v3/api-docs`

## 本地开发与测试

```bash
# 后端单元测试
cd campus-market-server
./mvnw test -Dtest='!MarketApplicationTests'

# 用户端构建
cd campus-market-web
npm ci && npm run build

# 管理端测试与构建
cd campus-market-admin
pnpm install --frozen-lockfile && pnpm test && pnpm run build
```

## 技术栈

- **Backend**：Java 17 · Spring Boot 3.5 · MyBatis-Plus · Sa-Token JWT · SpringDoc OpenAPI
- **Frontend**：Vue 3 · TypeScript · Vite · Pinia · Element Plus
- **Infrastructure**：MySQL 8 · Nginx · Docker Compose · GitHub Actions
