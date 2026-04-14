# AI Knowledge Assistant

根据策划书实现的后端 API 项目，使用 FastAPI + PostgreSQL + Redis + Chroma，支持私有知识库问答（RAG）、文档异步处理、会话管理、语音接口和评测统计。

## 技术栈

- FastAPI
- SQLAlchemy + PostgreSQL
- Redis + RQ
- Chroma 向量数据库
- OpenAI 兼容接口（阿里百炼）

## 快速开始

1. 复制环境变量模板：

```fish
cp .env.example .env
```

2. 按需填写 `.env` 中的 API Key 配置。

3. 启动服务：

```fish
docker compose up --build
```

4. 访问：

- Swagger: `http://localhost:8000/docs`
- 健康检查: `http://localhost:8000/health`

5. 打开前端页面（静态页面）：

```fish
python3 -m http.server 5173 --directory frontend
```

然后访问 `http://localhost:5173`

## 服务说明

- `backend`: FastAPI API 服务
- `worker`: RQ 异步任务消费者（文档处理）
- `postgres`: 业务数据存储
- `redis`: 限流 + 异步队列
- `chroma`: 向量检索数据库

## 当前已实现能力

- 用户注册/登录（JWT）
- API Key 创建、查询、撤销
- 双鉴权模式（Bearer Token / X-API-Key）
- Redis 滑动窗口限流
- 知识库 CRUD + Chroma Collection 隔离
- 文档上传（PDF/MD/TXT）+ 异步解析、切块、向量化入库
- 会话管理、多轮问答、SSE 流式响应、引用来源
- 历史消息超过阈值时自动摘要压缩
- 语音 STT/TTS 接口
- 点赞/踩、来源回溯、知识库统计接口

## 目录结构

项目目录基本遵循策划书中的约定，核心代码位于 `backend/`，演示前端位于 `frontend/`。
