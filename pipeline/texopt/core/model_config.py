"""Model settings for the independently packaged optimizer and batch runner."""

import os


def resolve_model(variable: str, model: str | None = None) -> str:
    value = (model if model is not None else os.getenv(variable, "")).strip()
    if not value:
        raise ValueError(f"Set {variable} in .env/environment or pass an explicit model")
    return value


def openai_extra_body(model):
    thinking = os.getenv("KIMI_THINKING", "").strip()
    if model.lower().startswith("kimi") and thinking:
        if thinking not in {"enabled", "disabled"}:
            raise ValueError("KIMI_THINKING must be enabled or disabled")
        return {"thinking": {"type": thinking}}
    return {}
