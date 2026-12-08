"""Konfigurace poskytovatelů, modelů a souběhu bez závislosti na orchestrátoru."""

import tomllib
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, model_validator

from kg_pipeline.schema import ApprovedRelation, ConfidencePercent, EntityType, StrictModel, Text
from kg_pipeline.entity_types import ENTITY_TYPES
from kg_pipeline.extraction.prompts import PROMPT_VERSION


Provider = Literal["ollama", "openrouter"]


class ModelConfig(StrictModel):
    provider: Provider = "ollama"
    model: Annotated[str, Field(max_length=300, pattern=r"^[A-Za-z0-9~][A-Za-z0-9_.:/~@+-]*$")]
    temperature: Annotated[float, Field(ge=0, le=2)] = 0.0
    seed: int = 42
    num_ctx: Annotated[int, Field(ge=4096, le=131072)] = 16384
    num_predict: Annotated[int, Field(ge=128, le=16384)] = 4096
    think: bool | None = None
    prompt_text: Annotated[str, Field(max_length=30000)] | None = None
    additional_instructions: Annotated[str, Field(max_length=10000)] = ""
    prompt_id: str = "default"
    prompt_name: str = "Výchozí prompt"
    prompt_version: str = PROMPT_VERSION
    prompt_created_at: str | None = None
    entity_types: list[EntityType] = Field(default_factory=lambda: list(ENTITY_TYPES))

    def inference_options(self) -> dict:
        return self.model_dump(include={"temperature", "seed", "num_ctx", "num_predict"})

    @model_validator(mode="after")
    def local_model(self) -> Self:
        if self.provider == 'ollama' and "cloud" in self.model.lower():
            raise ValueError("Tato pipeline povoluje pouze lokální Ollama modely.")
        if self.provider == 'openrouter' and ('/' not in self.model or self.model.startswith('/')):
            raise ValueError('OpenRouter potřebuje přesné ID modelu ve tvaru poskytovatel/model.')
        return self


class StageModels(StrictModel):
    entities: ModelConfig
    events: ModelConfig
    review: ModelConfig
    identity: ModelConfig


class PipelineConfig(StrictModel):
    base_url: Text = "http://127.0.0.1:11434"
    timeout_seconds: Annotated[int, Field(ge=1, le=3600)] = 300
    max_attempts: Annotated[int, Field(ge=1, le=3)] = 2
    retry_base_delay_seconds: Annotated[float, Field(gt=0, le=60)] = 1.0
    retry_max_delay_seconds: Annotated[float, Field(gt=0, le=300)] = 30.0
    max_document_chars: Annotated[int, Field(ge=1)] = 8000
    max_identity_context_chars: Annotated[int, Field(ge=1)] = 18000
    acceptance: Literal["model_review", "manual", "confidence_threshold"] = "model_review"
    confidence_threshold_percent: ConfidencePercent = 90
    identity_confidence_threshold_percent: ConfidencePercent | None = None
    max_concurrent_documents: Annotated[int, Field(ge=1, le=128)] = 8
    max_concurrent_llm_requests: Annotated[int, Field(ge=1, le=128)] = 8
    model_limits: dict[str, Annotated[int, Field(ge=1, le=128)]] = Field(default_factory=dict)
    provider_limits: dict[Provider, Annotated[int, Field(ge=1, le=128)]] = Field(default_factory=lambda: {'ollama': 1, 'openrouter': 8})
    continue_on_document_error: bool = False
    custom_registry: list[ApprovedRelation] = Field(default_factory=list)
    models: StageModels

    @model_validator(mode="after")
    def local_endpoint(self) -> Self:
        if self.retry_max_delay_seconds < self.retry_base_delay_seconds:
            raise ValueError('retry_max_delay_seconds musí být alespoň retry_base_delay_seconds.')
        parsed = urlsplit(self.base_url)
        if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
                or parsed.username is not None or parsed.password is not None
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
            raise ValueError("Ollama endpoint musí být lokální HTTP adresa bez přihlašovacích údajů.")
        return self


def load_config(path: Path) -> PipelineConfig:
    return PipelineConfig.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
