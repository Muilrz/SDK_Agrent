from html import escape
from pathlib import Path
from typing import Any

from docx import Document


def render_markdown(analysis: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# {analysis.get('sdk_name') or 'SDK 分析报告'}")
    lines.append("")
    lines.append(f"**语言/平台：** {analysis.get('language_or_platform', '')}")
    lines.append("")
    lines.append(f"**资料类型：** {analysis.get('material_type', '')}")
    lines.append("")
    lines.append("## 概览")
    lines.append("")
    lines.append(analysis.get("summary", ""))
    lines.append("")

    auth = analysis.get("authentication") or {}
    lines.append("## 认证方式")
    lines.append("")
    lines.append(f"- 是否需要认证：{'是' if auth.get('required') else '否'}")
    for method in auth.get("methods", []):
        lines.append(f"- {method}")
    if auth.get("notes"):
        lines.append(f"- 说明：{auth['notes']}")
    lines.append("")

    lines.append("## 安装步骤")
    lines.append("")
    for item in analysis.get("installation", []):
        lines.append(f"### {item.get('step')}. {item.get('title')}")
        lines.append("")
        lines.append(item.get("description", ""))
        commands = item.get("commands", [])
        if commands:
            lines.append("")
            lines.append("```bash")
            lines.extend(commands)
            lines.append("```")
        if item.get("notes"):
            lines.append("")
            lines.append(f"> {item['notes']}")
        lines.append("")

    lines.append("## 核心 API")
    lines.append("")
    for api in analysis.get("core_apis", []):
        lines.append(f"### {api.get('name')}")
        lines.append("")
        lines.append(f"- 分类：{api.get('category', '')}")
        lines.append(f"- 说明：{api.get('description', '')}")
        lines.append(f"- 返回：{api.get('returns', '')}")
        params = api.get("parameters", [])
        if params:
            lines.append("")
            lines.append("| 参数 | 类型 | 必填 | 说明 |")
            lines.append("| --- | --- | --- | --- |")
            for param in params:
                required = "是" if param.get("required") else "否"
                lines.append(
                    f"| {param.get('name', '')} | {param.get('type', '')} | {required} | {param.get('description', '')} |"
                )
        if api.get("example"):
            lines.append("")
            lines.append("```")
            lines.append(api["example"])
            lines.append("```")
        lines.append("")

    lines.append("## 技术路线")
    lines.append("")
    for route in analysis.get("technical_route", []):
        lines.append(f"### {route.get('layer')}")
        lines.append("")
        lines.append(f"- 建议：{route.get('recommendation', '')}")
        lines.append(f"- 理由：{route.get('reasoning', '')}")
        for step in route.get("implementation_steps", []):
            lines.append(f"- {step}")
        lines.append("")

    lines.append("## 开发路线")
    lines.append("")
    for phase in analysis.get("development_roadmap", []):
        lines.append(f"### {phase.get('phase')}")
        lines.append("")
        lines.append(phase.get("goal", ""))
        for task in phase.get("tasks", []):
            lines.append(f"- {task}")
        lines.append("")

    _append_list(lines, "## 风险与注意事项", analysis.get("risks_and_notes", []))
    _append_list(lines, "## 待确认问题", analysis.get("open_questions", []))

    refs = analysis.get("references", [])
    if refs:
        lines.append("## 参考来源")
        lines.append("")
        for ref in refs:
            lines.append(f"- `{ref.get('source_file', '')}`：{ref.get('reason', '')}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def render_html(analysis: dict[str, Any]) -> str:
    markdown = render_markdown(analysis)
    body = []
    in_code = False
    for line in markdown.splitlines():
        if line.startswith("```"):
            body.append("</code></pre>" if in_code else "<pre><code>")
            in_code = not in_code
        elif in_code:
            body.append(escape(line))
        elif line.startswith("# "):
            body.append(f"<h1>{escape(line[2:])}</h1>")
        elif line.startswith("## "):
            body.append(f"<h2>{escape(line[3:])}</h2>")
        elif line.startswith("### "):
            body.append(f"<h3>{escape(line[4:])}</h3>")
        elif line.startswith("- "):
            body.append(f"<p>• {escape(line[2:])}</p>")
        elif line.startswith("> "):
            body.append(f"<blockquote>{escape(line[2:])}</blockquote>")
        elif line.strip():
            body.append(f"<p>{escape(line)}</p>")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>{escape(analysis.get('sdk_name') or 'SDK 分析报告')}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 960px; margin: 40px auto; line-height: 1.65; color: #1f2937; }}
    h1, h2, h3 {{ color: #111827; }}
    pre {{ background: #111827; color: #f9fafb; padding: 16px; overflow-x: auto; border-radius: 6px; }}
    blockquote {{ border-left: 4px solid #94a3b8; margin-left: 0; padding-left: 12px; color: #475569; }}
  </style>
</head>
<body>
{chr(10).join(body)}
</body>
</html>
"""


def save_word(analysis: dict[str, Any], path: Path) -> None:
    document = Document()
    document.add_heading(analysis.get("sdk_name") or "SDK 分析报告", 0)
    document.add_paragraph(f"语言/平台：{analysis.get('language_or_platform', '')}")
    document.add_paragraph(f"资料类型：{analysis.get('material_type', '')}")

    document.add_heading("概览", level=1)
    document.add_paragraph(analysis.get("summary", ""))

    auth = analysis.get("authentication") or {}
    document.add_heading("认证方式", level=1)
    document.add_paragraph(f"是否需要认证：{'是' if auth.get('required') else '否'}")
    for method in auth.get("methods", []):
        document.add_paragraph(method, style="List Bullet")
    if auth.get("notes"):
        document.add_paragraph(auth["notes"])

    document.add_heading("安装步骤", level=1)
    for item in analysis.get("installation", []):
        document.add_heading(f"{item.get('step')}. {item.get('title')}", level=2)
        document.add_paragraph(item.get("description", ""))
        for command in item.get("commands", []):
            document.add_paragraph(command, style="Intense Quote")
        if item.get("notes"):
            document.add_paragraph(item["notes"])

    document.add_heading("核心 API", level=1)
    for api in analysis.get("core_apis", []):
        document.add_heading(api.get("name", ""), level=2)
        document.add_paragraph(api.get("description", ""))
        params = api.get("parameters", [])
        if params:
            table = document.add_table(rows=1, cols=4)
            headers = table.rows[0].cells
            headers[0].text = "参数"
            headers[1].text = "类型"
            headers[2].text = "必填"
            headers[3].text = "说明"
            for param in params:
                cells = table.add_row().cells
                cells[0].text = param.get("name", "")
                cells[1].text = param.get("type", "")
                cells[2].text = "是" if param.get("required") else "否"
                cells[3].text = param.get("description", "")
        if api.get("example"):
            document.add_paragraph(api["example"], style="Intense Quote")

    document.add_heading("技术路线", level=1)
    for route in analysis.get("technical_route", []):
        document.add_heading(route.get("layer", ""), level=2)
        document.add_paragraph(f"建议：{route.get('recommendation', '')}")
        document.add_paragraph(f"理由：{route.get('reasoning', '')}")
        for step in route.get("implementation_steps", []):
            document.add_paragraph(step, style="List Bullet")

    document.add_heading("开发路线", level=1)
    for phase in analysis.get("development_roadmap", []):
        document.add_heading(phase.get("phase", ""), level=2)
        document.add_paragraph(phase.get("goal", ""))
        for task in phase.get("tasks", []):
            document.add_paragraph(task, style="List Bullet")

    for heading, key in [("风险与注意事项", "risks_and_notes"), ("待确认问题", "open_questions")]:
        values = analysis.get(key, [])
        if values:
            document.add_heading(heading, level=1)
            for value in values:
                document.add_paragraph(value, style="List Bullet")

    document.save(path)


def _append_list(lines: list[str], heading: str, values: list[str]) -> None:
    if not values:
        return
    lines.append(heading)
    lines.append("")
    for value in values:
        lines.append(f"- {value}")
    lines.append("")
