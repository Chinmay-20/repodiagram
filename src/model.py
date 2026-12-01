"""Model access through the Amazon Bedrock Converse API."""

from __future__ import annotations

from typing import Protocol


class Model(Protocol):
    def converse(self, system: str, messages: list[dict], tools: list[dict]) -> dict:
        """Return a Converse-shaped response with output.message, stopReason and usage."""


class BedrockModel:
    """One Bedrock model with tool use. Credentials come from the standard AWS chain, e.g. AWS_PROFILE."""

    def __init__(self, model_id: str, region: str | None = None, profile: str | None = None,
                 max_tokens: int = 8192, client=None):
        self.model_id = model_id
        self.max_tokens = max_tokens
        if client is None:
            try:
                import boto3
                from botocore.config import Config
            except ImportError:
                raise RuntimeError("boto3 is not installed; run: pip install boto3") from None
            session = boto3.Session(profile_name=profile, region_name=region)
            client = session.client("bedrock-runtime", config=Config(
                read_timeout=300, retries={"max_attempts": 5, "mode": "adaptive"}))
        self.client = client

    def converse(self, system: str, messages: list[dict], tools: list[dict]) -> dict:
        return self.client.converse(
            modelId=self.model_id,
            system=[{"text": system}],
            messages=messages,
            toolConfig={"tools": tools},
            inferenceConfig={"maxTokens": self.max_tokens},
        )
