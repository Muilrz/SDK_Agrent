# SDK 查阅整理助手 Backend MVP

这是一个基于 FastAPI 的 SDK 材料整理助手 MVP。它支持上传 SDK 材料，自动提取文本内容，调用 OpenAI API 生成结构化分析，并导出 Markdown、HTML、Word 报告。

## 当前能力

- 上传 PDF、图片、ZIP、Markdown、HTML、TXT 和常见代码文件
- 自动识别文件类型
- ZIP 自动解压并递归分析内部文件
- PDF 文本提取
- 图片作为视觉输入交给模型分析
- 文件预处理：把不同类型资料统一转换成 Markdown 文档、表格 JSON 和 manifest
- 结构感知切块：生成 Markdown section、表格、代码符号三类 chunk
- RAG：基于 `chunks.jsonl` 生成 embedding 索引，按安装、认证、核心 API、开发路线、技术路线分别检索相关 chunk，并回填表格 JSON
- 项目问答：基于 RAG 索引回答用户问题，支持输入开发语言、硬件型号、运行环境等上下文
- 细化进度：项目元数据包含 `progress.stage/message/current/total`，前端显示当前阶段和数量进度
- 结构化生成：
  - SDK 概览
  - 安装步骤
  - 认证方式
  - 核心 API
  - 开发路线
  - 技术路线
  - 风险与注意事项
  - 待确认问题
- 导出 Markdown / HTML / Word
- 中文 Web 操作台

## 环境准备

```powershell
cd "C:\Users\Muil\Desktop\Project Agent\backend"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
```

编辑 `.env`：

```env
OPENAI_API_KEY=你的_API_Key
OPENAI_MODEL=gpt-5-nano
APP_STORAGE_DIR=storage
```

## 启动服务

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

启动成功后访问：

```text
http://127.0.0.1:8000/
```

接口文档：

```text
http://127.0.0.1:8000/docs
```

## 页面使用

1. 打开 `http://127.0.0.1:8000/`
2. 选择一个或多个 SDK 材料
3. 勾选或取消“上传后立即调用 AI 分析”
4. 点击“开始处理”
5. 分析完成后在右侧查看结果
6. 点击导出 Markdown、HTML 或 Word

如果只是测试上传和文本提取，不想消耗 API 额度，可以取消“上传后立即调用 AI 分析”。

## 任务进度

项目详情接口会返回：

```json
{
  "status": "analyzing",
  "progress": {
    "stage": "embedding",
    "message": "正在为 128 个 chunk 创建向量索引",
    "current": 64,
    "total": 128
  }
}
```

当前阶段包括：

- `uploaded`：项目已创建
- `preprocessing`：正在解压、过滤和预处理文件
- `chunking`：正在生成结构化 chunk
- `embedding`：正在创建 RAG 向量索引
- `retrieving`：正在检索报告生成上下文
- `generating_report`：正在生成结构化分析报告
- `completed`：完成
- `failed`：失败

## 主要接口

- `POST /api/projects/upload`：上传 SDK 材料并可选分析
- `GET /api/projects/{project_id}`：查看项目状态和分析结果
- `GET /api/projects/{project_id}/processed/manifest`：查看预处理产物索引
- `GET /api/projects/{project_id}/processed/chunks`：查看结构化切块 JSONL
- `GET /api/projects/{project_id}/processed/rag-index`：查看 RAG embedding 索引 JSONL
- `POST /api/projects/{project_id}/ask`：向指定 SDK 项目提问
- `POST /api/projects/{project_id}/analyze`：重新分析
- `GET /api/projects/{project_id}/export/markdown`：导出 Markdown
- `GET /api/projects/{project_id}/export/html`：导出 HTML
- `GET /api/projects/{project_id}/export/word`：导出 Word

## 预处理产物

上传处理后，每个项目会生成：

```text
storage/projects/{project_id}/processed/
  manifest.json
  documents/
    doc_0001.md
  tables/
    table_0001.json
  chunks/
    chunks.jsonl
  rag/
    index.jsonl
  extracted/
```

当前预处理规则：

- ZIP：安全解压，按 README、docs、examples/samples、include、src 的优先级处理，跳过 `.git`、`node_modules`、`dist`、`build`、`.venv`、`__pycache__`、`third_party`、`vendor`、`external`、`deps` 等目录。
- Markdown：规范化换行，抽离 Markdown 表格，正文中用 `[TABLE_REF:table_xxxx]` 占位。
- HTML：清理脚本、样式、导航、页脚等区域，转换成 Markdown，表格转 JSON。
- 代码文件：提取 import/include、class/function/method 等符号，生成 Markdown 摘要。
- TXT/JSON/YAML 等文本：包装成 Markdown 代码块。
- PDF：如果配置了 `MINERU_COMMAND`，会调用 MinerU；未配置时使用 PyMuPDF 文本提取作为降级方案。

预处理预算可以在 `.env` 中配置：

```env
MAX_ZIP_FILES=300
MAX_ZIP_TOTAL_MB=200
MAX_PROCESSED_FILES=120
MAX_SINGLE_FILE_MB=5
MAX_CODE_FILES=60
MAX_TOTAL_CODE_CHARS=500000
```

这些限制用于避免大 SDK 压缩包里大量无关源码、第三方依赖或二进制文件拖慢处理。跳过原因会写入：

```text
processed/manifest.json -> skipped_files
```

处理统计会写入：

```text
processed/manifest.json -> preprocess_stats
```

表格 JSON 会记录：

- `table_id`
- `doc_id`
- `source_file`
- `headers`
- `rows`
- `normalized_rows`
- `heading_path`
- `context_before`
- `context_after`
- `anchor`

## 切块产物

第二阶段会生成：

```text
storage/projects/{project_id}/processed/chunks/chunks.jsonl
```

每行是一个 chunk JSON，主要字段：

- `chunk_id`
- `chunk_type`
- `doc_id`
- `source_file`
- `source_type`
- `heading_path`
- `text`
- `table_refs`
- `char_count`
- `priority`

当前 chunk 类型：

- `markdown_section`：来自 Markdown 正文的结构化 section chunk。
- `table`：来自表格 JSON 的结构化检索 chunk。
- `code_symbol`：来自代码文件摘要的符号 chunk。

## RAG 索引

当上传时勾选“上传后立即调用 AI 分析”，或者调用：

```text
POST /api/projects/{project_id}/analyze
```

系统会基于 `processed/chunks/chunks.jsonl` 创建：

```text
processed/rag/index.jsonl
```

默认 embedding 模型：

```env
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
```

分析时会分别检索：

- 安装步骤相关 chunk
- 认证方式相关 chunk
- 核心 API 相关 chunk
- 技术路线相关 chunk
- 开发路线相关 chunk

如果检索到的 chunk 包含 `table_refs`，系统会读取对应 `tables/table_xxxx.json`，并把表格 JSON 注入给模型。

## 项目问答

请求：

```text
POST /api/projects/{project_id}/ask
```

请求体：

```json
{
  "question": "这个 SDK 怎么初始化？",
  "language": "Python",
  "hardware": "RK3588",
  "runtime": "Ubuntu 22.04",
  "extra_context": "离线部署，需要交叉编译"
}
```

问答流程：

```text
问题 + 开发环境
  -> 简单 query rewriting
  -> embedding 检索
  -> 回填相关表格 JSON
  -> 调用模型回答
  -> 返回 answer + sources
```

如果项目还没有 RAG 索引，第一次提问会自动基于 `chunks.jsonl` 创建 embedding 索引。

## 下一步建议

1. 把同步分析改成后台任务，避免大文件上传时页面等待太久。
2. 增加真正的向量 RAG：使用 embeddings + pgvector 或 OpenAI Vector Store。
3. 增加项目列表和历史记录页面。
4. 增加结果编辑功能，让用户在导出前修订内容。
5. 增加 OCR 预处理，提高扫描版 PDF 和图片资料的解析效果。
