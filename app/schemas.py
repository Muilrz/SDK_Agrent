from typing import Any, Literal
from datetime import datetime, timezone

from pydantic import BaseModel, Field


class SourceChunk(BaseModel):
    source_file: str
    content_type: str
    text: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class UploadedFileInfo(BaseModel):
    file_name: str
    stored_path: str
    content_type: str
    size: int


class ProjectProgress(BaseModel):
    stage: str = "uploaded"
    message: str = "项目已创建。"
    current: int = 0
    total: int = 0


class ProjectMetadata(BaseModel):
    project_id: str
    status: Literal["uploaded", "extracting", "analyzing", "completed", "failed"]
    uploaded_files: list[UploadedFileInfo] = Field(default_factory=list)
    extracted_chunks: list[SourceChunk] = Field(default_factory=list)
    analysis: dict[str, Any] | None = None
    error: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    processed_manifest_path: str | None = None
    progress: ProjectProgress = Field(default_factory=ProjectProgress)


class ProjectSummary(BaseModel):
    project_id: str
    status: Literal["uploaded", "extracting", "analyzing", "completed", "failed"]
    sdk_name: str | None = None
    file_names: list[str] = Field(default_factory=list)
    file_count: int = 0
    chunk_count: int = 0
    created_at: str
    updated_at: str
    error: str | None = None


class AskRequest(BaseModel):
    question: str
    language: str | None = None
    hardware: str | None = None
    runtime: str | None = None
    extra_context: str | None = None


class AskSource(BaseModel):
    chunk_id: str
    chunk_type: str
    source_file: str
    heading_path: list[str] = Field(default_factory=list)
    table_refs: list[str] = Field(default_factory=list)


class AskResponse(BaseModel):
    answer: str
    rewritten_query: str
    sources: list[AskSource] = Field(default_factory=list)


SDK_ANALYSIS_JSON_SCHEMA: dict[str, Any] = {
    "name": "sdk_analysis",
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "sdk_name": {"type": "string"},
            "language_or_platform": {"type": "string"},
            "summary": {"type": "string"},
            "material_type": {"type": "string"},
            "installation": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "step": {"type": "integer"},
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "commands": {"type": "array", "items": {"type": "string"}},
                        "notes": {"type": "string"},
                    },
                    "required": ["step", "title", "description", "commands", "notes"],
                },
            },
            "authentication": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "required": {"type": "boolean"},
                    "methods": {"type": "array", "items": {"type": "string"}},
                    "notes": {"type": "string"},
                },
                "required": ["required", "methods", "notes"],
            },
            "core_apis": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "name": {"type": "string"},
                        "category": {"type": "string"},
                        "description": {"type": "string"},
                        "parameters": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "name": {"type": "string"},
                                    "type": {"type": "string"},
                                    "required": {"type": "boolean"},
                                    "description": {"type": "string"},
                                },
                                "required": ["name", "type", "required", "description"],
                            },
                        },
                        "returns": {"type": "string"},
                        "example": {"type": "string"},
                    },
                    "required": ["name", "category", "description", "parameters", "returns", "example"],
                },
            },
            "development_roadmap": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "phase": {"type": "string"},
                        "goal": {"type": "string"},
                        "tasks": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["phase", "goal", "tasks"],
                },
            },
            "technical_route": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "layer": {"type": "string"},
                        "recommendation": {"type": "string"},
                        "reasoning": {"type": "string"},
                        "implementation_steps": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["layer", "recommendation", "reasoning", "implementation_steps"],
                },
            },
            "risks_and_notes": {"type": "array", "items": {"type": "string"}},
            "open_questions": {"type": "array", "items": {"type": "string"}},
            "references": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "source_file": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["source_file", "reason"],
                },
            },
        },
        "required": [
            "sdk_name",
            "language_or_platform",
            "summary",
            "material_type",
            "installation",
            "authentication",
            "core_apis",
            "development_roadmap",
            "technical_route",
            "risks_and_notes",
            "open_questions",
            "references",
        ],
    },
    "strict": True,
}
