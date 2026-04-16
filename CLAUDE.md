# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 概览

这个仓库是一个前后端分离的应用：
- `src/` 里的 Vite/React 前端主要承担页面壳和入口。
- `python_app/` 里的 Python FastAPI 后端实现核心业务逻辑：登录认证、积分扣费、AI 统计助手流程、历史记录存储和管理后台。

系统的重点在后端。大部分产品逻辑都在 `python_app/main.py`，其余模块负责数据库访问、模型路由、认证和 SQLAdmin 管理后台。

## 常用命令

前端：
- `npm install` — 安装 Node 依赖
- `npm run build` — 执行类型检查并构建 Vite 前端
- `npm run lint` — 使用 `tsc --noEmit` 做 TypeScript 检查
- `npm run preview` — 预览构建后的前端

Python 后端：
- `cd python_app && python3 -m pip install -r requirements.txt` — 安装后端依赖
- `cd python_app && python3 main.py` — 启动 FastAPI 服务，监听 3000 端口

本地一键运行：
- `npm run dev` — 先构建前端，再安装 Python 依赖，最后启动 `python_app/main.py`

## 架构

### 入口与页面
- `index.html` 是 Vite 的前端入口页，挂载 `src/main.tsx`。
- `python_app/static/home.html` 是后端直接返回的落地页，入口指向 `/app`。
- `src/main.tsx` 是 React 应用入口。
- `src/App.tsx` 目前只是一个占位/说明页，不是主业务界面。
- `vite.config.ts` 会把 `GEMINI_API_KEY` 注入到客户端构建里，并把 `@` 映射到仓库根目录。

### 后端核心
- `python_app/main.py` 定义 FastAPI 应用、请求模型、中间件、API 路由、AI 工作流提示词，以及静态文件服务。
- `python_app/llm_service.py` 封装 Grok/OpenAI/Gemini 三种提供方，并把 `model_id` 映射到具体模型名和积分成本。
- `python_app/auth.py` 负责密码哈希和 JWT 的创建/校验。
- `python_app/database.py` 负责初始化 SQLite 表结构，并提供 FastAPI 的数据库依赖。
- `python_app/admin.py` 配置 SQLAdmin 的用户、积分、日志、历史、公告和重置码视图。
- `python_app/.env` / `.env` 用来提供 `GROK_API_KEY`、`OPENAI_API_KEY`、`GEMINI_API_KEY`、`SECRET_KEY`、`ADMIN_USERNAME`、`ADMIN_PASSWORD`、`ADMIN_SECRET_KEY`、SMTP 等运行时配置，`llm_service.py` 会直接读取这些环境变量。

### 数据与持久化
- SQLite 数据库存放在仓库根目录的 `app.db`。
- 数据库里保存用户、积分余额、API 使用日志、生成历史、试用领取记录、系统公告和密码重置验证码。
- 静态资源由 `python_app/static/` 提供，`/`、`/app` 和 `/static/*` 都由后端处理。

### 产品流程
- 认证采用 token 方式，对应 `/api/auth/register` 和 `/api/auth/login`。
- 所有 AI 接口都受积分控制，模型选择会校验 `AVAILABLE_MODELS`。
- AI 功能主要分为聊天、选题生成、统计方法匹配、代码生成、报告格式化和上下文追问。
- 后端还提供公开公告接口，以及位于 `/admin/` 的 SQLAdmin 后台。

### 仓库里主要应关注的内容
- 优先看 `index.html`、`python_app/static/home.html` 和 `python_app/` 下的代码。
- 其余顶层文件如果只是临时实验产物或一次性脚本，一般不属于核心维护范围。