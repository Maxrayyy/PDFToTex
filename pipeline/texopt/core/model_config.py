"""Model settings for the independently packaged optimizer and batch runner."""

import os


def resolve_model(variable: str, model: str | None = None) -> str:
    value = (model if model is not None else os.getenv(variable, "")).strip()
    if not value:
        raise ValueError(f"Set {variable} in .env/environment or pass an explicit model")
    return value


def openai_extra_body(model, messages=None):
    if not model.lower().startswith("kimi"):
        return {}
    extra = {}
    thinking = os.getenv("KIMI_THINKING", "").strip()
    if thinking:
        if thinking not in {"enabled", "disabled"}:
            raise ValueError("KIMI_THINKING must be enabled or disabled")
        extra["thinking"] = {"type": thinking}
    temperature = os.getenv("KIMI_TEMPERATURE", "").strip()
    if temperature:
        value = float(temperature)
        if not 0 <= value <= 2:
            raise ValueError("KIMI_TEMPERATURE must be between 0 and 2")
        extra["temperature"] = value
    instruction = os.getenv("KIMI_OUTPUT_INSTRUCTION", "").strip()
    if instruction and messages:
        updated = [dict(message) for message in messages]
        if updated[0].get("role") == "system" and isinstance(updated[0].get("content"), str):
            updated[0]["content"] += "\n" + instruction
        else:
            updated.insert(0, {"role": "system", "content": instruction})
        extra["messages"] = updated
    return extra
