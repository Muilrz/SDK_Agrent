from pathlib import Path

from openai import OpenAI

from app.config import settings
from app.schemas import AskRequest, AskResponse, AskSource
from app.services.rag_index import ensure_embedding_index, format_records_context, retrieve_by_query


QA_SYSTEM_PROMPT = """You are an SDK technical Q&A assistant.
Answer based only on the retrieved SDK context.
If the context does not contain enough evidence, say what is missing and suggest where to check.
Use Simplified Chinese for explanations. Keep API names, class names, parameters, code and commands unchanged.
Prefer practical, developer-facing answers with short code snippets when useful."""


def answer_project_question(project_id: str, processed_root: Path, request: AskRequest) -> AskResponse:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")
    if not request.question.strip():
        raise ValueError("question is required.")

    ensure_embedding_index(processed_root)
    rewritten_query = rewrite_query(request)
    records = retrieve_by_query(processed_root, rewritten_query, task="qa", limit=10)
    context = format_records_context(processed_root, records, max_chars=36_000)

    client = OpenAI(api_key=settings.openai_api_key)
    response = client.responses.create(
        model=settings.openai_model,
        input=[
            {"role": "system", "content": QA_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"项目 ID：{project_id}\n\n"
                    f"开发环境：\n{format_environment(request)}\n\n"
                    f"用户问题：{request.question}\n\n"
                    f"检索改写查询：{rewritten_query}\n\n"
                    f"RAG 上下文：\n{context}\n\n"
                    "请回答用户问题，并在答案末尾用“参考来源”列出用到的文件名和标题路径。"
                ),
            },
        ],
    )
    answer = getattr(response, "output_text", None) or collect_response_text(response)

    return AskResponse(
        answer=answer,
        rewritten_query=rewritten_query,
        sources=[
            AskSource(
                chunk_id=record.get("chunk_id", ""),
                chunk_type=record.get("chunk_type", ""),
                source_file=record.get("source_file", ""),
                heading_path=record.get("heading_path", []),
                table_refs=[item for item in record.get("table_refs", []) if item],
            )
            for record in records
        ],
    )


def rewrite_query(request: AskRequest) -> str:
    question = request.question.strip()
    environment = format_environment(request)
    expansions = []
    lower = question.lower()

    if any(word in lower for word in ["安装", "install", "依赖", "环境"]):
        expansions.append("installation setup dependency quickstart")
    if any(word in lower for word in ["初始化", "init", "配置", "config"]):
        expansions.append("initialize client configuration config")
    if any(word in lower for word in ["认证", "鉴权", "token", "key", "密钥"]):
        expansions.append("authentication authorization token api key secret")
    if any(word in lower for word in ["接口", "api", "参数", "返回", "调用"]):
        expansions.append("api method function class parameter return example")
    if any(word in lower for word in ["错误", "异常", "error", "exception", "码"]):
        expansions.append("error code exception troubleshooting")
    if any(word in lower for word in ["部署", "架构", "技术路线", "硬件", "性能"]):
        expansions.append("architecture deployment runtime hardware performance security")

    if not expansions:
        expansions.append("sdk usage api example integration")

    return "\n".join(
        [
            f"Question: {question}",
            f"Environment: {environment}",
            f"Expanded retrieval terms: {'; '.join(expansions)}",
        ]
    )


def format_environment(request: AskRequest) -> str:
    parts = []
    if request.language:
        parts.append(f"开发语言/框架：{request.language}")
    if request.hardware:
        parts.append(f"硬件型号：{request.hardware}")
    if request.runtime:
        parts.append(f"运行环境：{request.runtime}")
    if request.extra_context:
        parts.append(f"补充说明：{request.extra_context}")
    return "\n".join(parts) if parts else "未提供"


def collect_response_text(response) -> str:
    texts: list[str] = []
    for item in getattr(response, "output", []) or []:
        for content in getattr(item, "content", []) or []:
            text = getattr(content, "text", None)
            if text:
                texts.append(text)
    if not texts:
        raise RuntimeError("OpenAI response did not contain output text.")
    return "\n".join(texts)
