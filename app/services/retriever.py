from collections import Counter
import re

from app.schemas import SourceChunk


SECTION_QUERIES = {
    "installation": "install setup quickstart dependency package npm pip maven gradle cocoapods import init configure 安装 依赖 快速开始 初始化 配置",
    "authentication": "auth authentication token api key secret credential oauth signature sign bearer 认证 鉴权 密钥 令牌 签名",
    "core_apis": "api method class function endpoint parameter return request response example sdk interface 核心 接口 参数 返回 示例",
    "development_roadmap": "guide tutorial quickstart sample demo workflow integration 开发 接入 流程 示例 路线",
    "technical_route": "architecture platform runtime framework dependency storage network security deploy 技术 架构 平台 运行时 框架 部署 安全",
}


def build_retrieved_context(chunks: list[SourceChunk], max_chars: int = 90_000) -> str:
    text_chunks = [chunk for chunk in chunks if chunk.text.strip()]
    if not text_chunks:
        return "没有可直接提取的文本，请优先从图片内容判断。"

    selected: list[SourceChunk] = []
    seen: set[tuple[str, int | str]] = set()

    for section, query in SECTION_QUERIES.items():
        for chunk in _top_chunks(text_chunks, query, limit=4):
            key = (chunk.source_file, chunk.metadata.get("chunk_id", chunk.metadata.get("chunk_index", chunk.text[:80])))
            if key in seen:
                continue
            seen.add(key)
            chunk.metadata["retrieval_reason"] = section
            selected.append(chunk)

    if not selected:
        selected = text_chunks[:8]

    parts: list[str] = []
    total = 0
    for chunk in selected:
        block = (
            f"\n\n--- SOURCE: {chunk.source_file} | TYPE: {chunk.content_type} "
            f"| META: {chunk.metadata} ---\n{chunk.text.strip()}"
        )
        if total + len(block) > max_chars:
            break
        parts.append(block)
        total += len(block)
    return "\n".join(parts)


def _top_chunks(chunks: list[SourceChunk], query: str, limit: int) -> list[SourceChunk]:
    query_terms = _terms(query)
    scored: list[tuple[int, int, SourceChunk]] = []
    for index, chunk in enumerate(chunks):
        terms = Counter(_terms(f"{chunk.source_file}\n{chunk.text}"))
        score = sum(terms.get(term, 0) for term in query_terms)
        if score:
            scored.append((score, -index, chunk))
    scored.sort(reverse=True)
    return [chunk for _, _, chunk in scored[:limit]]


def _terms(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9_.:/-]+|[\u4e00-\u9fff]{2,}", text.lower())
