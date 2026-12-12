from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, extra="ignore", str_strip_whitespace=True
    )

    aws_profile: str = ""
    aws_region: str = "us-east-1"
    bedrock_model_id: str = "qwen.qwen3-next-80b-a3b"
    knowledge_base_id: str = ""
    guardrail_id: str = ""
    guardrail_version: str = ""

    def missing_for_stage(self, stage: int) -> list[str]:
        required = {
            "AWS_REGION": self.aws_region,
            "BEDROCK_MODEL_ID": self.bedrock_model_id,
        }
        if stage >= 3:
            required["KNOWLEDGE_BASE_ID"] = self.knowledge_base_id
        if stage >= 4:
            required["GUARDRAIL_ID"] = self.guardrail_id
            required["GUARDRAIL_VERSION"] = self.guardrail_version
        return [name for name, value in required.items() if not value]


@lru_cache
def get_settings() -> Settings:
    return Settings()
