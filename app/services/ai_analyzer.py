import base64
import json
from pathlib import Path
from typing import Any

from openai import OpenAI

from app.config import settings
from app.schemas import SDK_ANALYSIS_JSON_SCHEMA, SourceChunk
from app.services.rag_index import build_rag_context
from app.services.retriever import build_retrieved_context


SYSTEM_PROMPT = """You are an SDK documentation analysis assistant.
Analyze uploaded SDK materials and produce a practical developer-facing summary.
Extract only information supported by the source material. If something is missing, put it in open_questions.
Prefer concrete installation commands, initialization steps, authentication requirements, API names, parameters, return values, and usage examples.
Also produce a technical route: recommended app architecture, integration layers, data flow, dependencies, deployment and security considerations for using this SDK.
Write the final structured data in Simplified Chinese, but keep code, commands, class names, methods, and API identifiers unchanged."""


def analyze_sdk_material(chunks: list[SourceChunk], processed_root: Path | None = None) -> dict[str, Any]:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")

    client = OpenAI(api_key=settings.openai_api_key)
    text_context = build_rag_context(processed_root) if processed_root else ""
    if not text_context:
        text_context = build_retrieved_context(chunks)
    image_inputs = _build_image_inputs(chunks)

    content: list[dict[str, Any]] = [
        {
            "type": "input_text",
            "text": (
                "请分析以下 SDK 材料，提取安装步骤、认证方式、核心 API、技术路线、开发路线、风险和待确认问题。\n"
                "上下文来自 RAG 检索结果；如果包含 RELATED_TABLE_JSON，请优先使用表格 JSON 中的参数、返回值和错误码信息。\n\n"
                f"{text_context}"
            ),
        }
    ]
    content.extend(image_inputs)

    response = client.responses.create(
        model=settings.openai_model,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": SDK_ANALYSIS_JSON_SCHEMA["name"],
                "schema": SDK_ANALYSIS_JSON_SCHEMA["schema"],
                "strict": SDK_ANALYSIS_JSON_SCHEMA["strict"],
            }
        },
    )

    output_text = getattr(response, "output_text", None)
    if not output_text:
        output_text = _collect_response_text(response)
    return json.loads(output_text)


def _build_image_inputs(chunks: list[SourceChunk]) -> list[dict[str, Any]]:
    image_inputs: list[dict[str, Any]] = []
    for chunk in chunks:
        image_path = chunk.metadata.get("image_path")
        if not image_path:
            continue
        path = Path(image_path)
        if not path.exists():
            continue
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        image_inputs.append(
            {
                "type": "input_image",
                "image_url": f"data:{chunk.content_type};base64,{encoded}",
            }
        )
    return image_inputs[:8]


def _collect_response_text(response: Any) -> str:
    texts: list[str] = []
    for item in getattr(response, "output", []) or []:
        for content in getattr(item, "content", []) or []:
            text = getattr(content, "text", None)
            if text:
                texts.append(text)
    if not texts:
        raise RuntimeError("OpenAI response did not contain output text.")
    return "\n".join(texts)
