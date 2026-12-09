from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / "v1.yml"


def read_system_prompt(path: Path) -> str:
    settings = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    prompt = settings.get("system_prompt") if isinstance(settings, dict) else None
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError(f"Expected a nonempty system_prompt in {path}.")
    return prompt


SYSTEM_PROMPT = read_system_prompt(PROMPT_FILE)


class LinkSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    llm_incident_columns: list[str] = Field(min_length=1)
    capability_batch_size: int = Field(gt=0)
    definitions: dict[str, str]
    capability_field_definitions: dict[str, str] = Field(default_factory=dict)


class CapabilityDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    index: int = Field(alias="Index", ge=1, description="Excel Index from the current batch.")
    match_rationale: str = Field(
        description="Brief English reason linking incident evidence to this capability."
    )


class BatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    decisions: list[CapabilityDecision] = Field(
        description="Only matches with confidence above 80%. Return an empty list if none qualify."
    )
