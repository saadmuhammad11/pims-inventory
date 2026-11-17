"""AI auto-fill. Selects the configured providers; see app.ai.base."""

from functools import lru_cache

from app.ai.base import OcrEngine, VisionExtractor
from app.ai.chat import ChatModel, OpenAICompatibleChat
from app.ai.providers import OllamaVision, OpenAICompatibleOcr, OpenAICompatibleVision
from app.core.config import get_settings

# AI_VLM_PROVIDER / AI_OCR_PROVIDER values -> implementation. Register new ones here.
VISION_PROVIDERS = {
    "openai_compatible": OpenAICompatibleVision,
    "ollama": OllamaVision,
}
OCR_PROVIDERS = {
    "openai_compatible": OpenAICompatibleOcr,
}


@lru_cache
def get_vision_extractor() -> VisionExtractor | None:
    """None when AI auto-fill is not configured."""
    settings = get_settings()
    if not settings.ai_enabled:
        return None
    return VISION_PROVIDERS[settings.ai_vlm_provider](
        settings.ai_vlm_base_url,
        settings.ai_vlm_model,
        settings.ai_vlm_api_key,
        json_mode=settings.ai_vlm_json_mode,
    )


@lru_cache
def get_ocr_engine() -> OcrEngine | None:
    """None when no OCR model is configured; the vision model then works alone."""
    settings = get_settings()
    if settings.ai_ocr_provider == "none" or not (
        settings.ai_ocr_base_url and settings.ai_ocr_model
    ):
        return None
    return OCR_PROVIDERS[settings.ai_ocr_provider](
        settings.ai_ocr_base_url,
        settings.ai_ocr_model,
        settings.ai_ocr_api_key,
        prompt=settings.ai_ocr_prompt,
    )


@lru_cache
def get_chat_model() -> ChatModel | None:
    """The assistant's model; None when no local chat model is configured."""
    endpoint = get_settings().chat_endpoint
    if endpoint is None:
        return None
    base_url, model, api_key = endpoint
    return OpenAICompatibleChat(base_url, model, api_key)
