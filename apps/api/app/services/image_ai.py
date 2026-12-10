from __future__ import annotations

import base64
import io
import json
import mimetypes
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pymupdf
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import (
    AI_IMAGE_PROVIDER,
    AI_IMAGE_TIMEOUT_SECONDS,
    GEMINI_API_KEY,
    GEMINI_VISION_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_VISION_MODEL,
    OPENAI_API_KEY,
    OPENAI_VISION_MODEL,
)

ALLOWED_IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".jfif",
    ".jpe",
    ".webp",
    ".gif",
    ".apng",
    ".bmp",
    ".dib",
    ".tif",
    ".tiff",
    ".ico",
    ".cur",
    ".icns",
    ".avif",
    ".avifs",
    ".jp2",
    ".j2k",
    ".jpc",
    ".jpf",
    ".jpx",
    ".tga",
    ".icb",
    ".vda",
    ".vst",
    ".ppm",
    ".pgm",
    ".pbm",
    ".pnm",
    ".pfm",
    ".psd",
    ".qoi",
    ".pcx",
    ".sgi",
    ".rgb",
    ".rgba",
    ".bw",
    ".xbm",
    ".xpm",
    ".ras",
    ".dds",
    ".svg",
}

MAX_AI_IMAGE_DIMENSION = 1600
EXTRACTION_PROMPT = (
    "You are a digital forensics evidence extractor. Read all visible text in this image carefully and accurately. "
    "Do not invent or guess unreadable characters. "
    "Return ONLY a single valid JSON object with these exact keys:\n"
    "{\n"
    '  "document_type": "short category e.g. payment receipt, chat screenshot, email, invoice, login log, webpage, photo, or note",\n'
    '  "summary": "1-2 sentence factual summary of the visible image content",\n'
    '  "important_text": "verbatim important text extracted from the image preserving line breaks",\n'
    '  "text_blocks": ["distinct lines or logical text blocks from the image"],\n'
    '  "key_fields": {"field_name": "extracted value"},\n'
    '  "identifiers": {\n'
    '    "emails": [],\n'
    '    "phones": [],\n'
    '    "ip_addresses": [],\n'
    '    "urls": [],\n'
    '    "transaction_ids": [],\n'
    '    "other_ids": []\n'
    "  },\n"
    '  "timestamps": ["exact date or timestamp strings visible in the image"]\n'
    "}"
)


class ImageValidationError(Exception):
    """Raised when an uploaded image fails type or binary integrity validation."""

    def __init__(self, status_code: int, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


class ImageAIExtractionError(Exception):
    """Raised when the configured AI vision provider fails to extract structured JSON."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ImageAIExtractionResult:
    provider: str
    model: str
    payload: dict[str, Any]


def validate_image_bytes(filename: str, data: bytes) -> tuple[str, str, str]:
    """Validate that uploaded bytes match an allowlisted image extension and decode cleanly."""
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ImageValidationError(
            415,
            "EVIDENCE_UNSUPPORTED_IMAGE_TYPE",
            "This image file type is not supported.",
            {"filename": filename, "supported_image_extensions": sorted(ALLOWED_IMAGE_EXTENSIONS)},
        )

    if extension == ".svg":
        head = data[:4096].decode("utf-8", errors="ignore").lower()
        if "<svg" not in head:
            raise ImageValidationError(
                415,
                "EVIDENCE_SIGNATURE_MISMATCH",
                "The file content does not match its .svg image extension.",
                {"filename": filename},
            )
        try:
            doc = pymupdf.open(stream=data, filetype="svg")
            if doc.page_count < 1:
                raise ValueError("Empty SVG")
            doc[0].get_pixmap(dpi=72)
            doc.close()
        except Exception as exc:
            raise ImageValidationError(
                415,
                "EVIDENCE_SIGNATURE_MISMATCH",
                "The uploaded SVG could not be parsed as an image.",
                {"filename": filename},
            ) from exc
        return extension, "image/svg+xml", "SVG"

    try:
        with Image.open(io.BytesIO(data)) as verified:
            verified.verify()
        with Image.open(io.BytesIO(data)) as opened:
            image_format = (opened.format or extension.lstrip(".")).upper()
            opened.load()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise ImageValidationError(
            415,
            "EVIDENCE_SIGNATURE_MISMATCH",
            f"The file content is not a valid {extension} image.",
            {"filename": filename},
        ) from exc

    mime = Image.MIME.get(image_format) or mimetypes.guess_type(filename)[0] or f"image/{extension.lstrip('.')}"
    return extension, mime, image_format


def prepare_image_for_ai(filename: str, data: bytes) -> tuple[bytes, dict[str, Any]]:
    """Convert any validated image into a normalized PNG suitable for AI vision models."""
    extension = Path(filename).suffix.lower()
    if extension == ".svg":
        doc = pymupdf.open(stream=data, filetype="svg")
        try:
            page = doc[0]
            rect = page.rect
            scale = min(1.5, MAX_AI_IMAGE_DIMENSION / max(rect.width or 1, rect.height or 1))
            pix = page.get_pixmap(matrix=pymupdf.Matrix(max(scale, 1.0), max(scale, 1.0)), alpha=False)
            return pix.tobytes("png"), {
                "image_format": "SVG",
                "width": int(pix.width),
                "height": int(pix.height),
            }
        finally:
            doc.close()

    with Image.open(io.BytesIO(data)) as source:
        image_format = (source.format or extension.lstrip(".")).upper()
        transposed = ImageOps.exif_transpose(source)
        orig_width, orig_height = transposed.size
        if transposed.mode in {"RGBA", "LA"} or (transposed.mode == "P" and "transparency" in transposed.info):
            rgba = transposed.convert("RGBA")
            background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            rgb = Image.alpha_composite(background, rgba).convert("RGB")
        else:
            rgb = transposed.convert("RGB")

        if max(rgb.size) > MAX_AI_IMAGE_DIMENSION:
            rgb.thumbnail((MAX_AI_IMAGE_DIMENSION, MAX_AI_IMAGE_DIMENSION), Image.Resampling.LANCZOS)

        out = io.BytesIO()
        rgb.save(out, format="PNG")
        return out.getvalue(), {
            "image_format": image_format,
            "width": orig_width,
            "height": orig_height,
        }


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ImageAIExtractionError("AI_INVALID_JSON", "The AI model returned a response that was not valid JSON.")


def _as_str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        text = str(item).strip()
        if text and text not in result:
            result.append(text)
    return result


def _normalize_extracted_payload(raw: dict[str, Any]) -> dict[str, Any]:
    raw_identifiers = raw.get("identifiers") if isinstance(raw.get("identifiers"), dict) else {}
    identifiers = {
        "emails": _as_str_list(raw_identifiers.get("emails")),
        "phones": _as_str_list(raw_identifiers.get("phones")),
        "ip_addresses": _as_str_list(raw_identifiers.get("ip_addresses")),
        "urls": _as_str_list(raw_identifiers.get("urls")),
        "transaction_ids": _as_str_list(raw_identifiers.get("transaction_ids")),
        "other_ids": _as_str_list(raw_identifiers.get("other_ids")),
    }
    key_fields: dict[str, Any] = {}
    if isinstance(raw.get("key_fields"), dict):
        for key, value in raw["key_fields"].items():
            clean_key = str(key).strip()
            if clean_key and value is not None and str(value).strip():
                key_fields[clean_key] = value

    text_blocks = _as_str_list(raw.get("text_blocks"))
    important_text = str(raw.get("important_text") or "").strip()
    if not important_text:
        if text_blocks:
            important_text = "\n".join(text_blocks)
        elif key_fields:
            important_text = "\n".join(f"{k}: {v}" for k, v in key_fields.items())

    return {
        "document_type": str(raw.get("document_type") or "image_document").strip(),
        "summary": str(raw.get("summary") or "").strip(),
        "important_text": important_text,
        "text_blocks": text_blocks,
        "key_fields": key_fields,
        "identifiers": identifiers,
        "timestamps": _as_str_list(raw.get("timestamps")),
    }


def _resolve_ollama_model() -> str:
    if OLLAMA_VISION_MODEL:
        return OLLAMA_VISION_MODEL
    try:
        resp = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5.0)
        resp.raise_for_status()
        models = resp.json().get("models") or []
    except Exception as exc:
        raise ImageAIExtractionError(
            "AI_PROVIDER_UNAVAILABLE",
            "Local Ollama vision service is unavailable. Ensure Ollama is running or configure a vision API key.",
        ) from exc

    if not models:
        raise ImageAIExtractionError("AI_MODEL_MISSING", "No Ollama models are installed for image extraction.")

    preferred_tokens = ("qwen", "vision", "llava", "minicpm", "gemma3", "pixtral")
    for token in preferred_tokens:
        for entry in models:
            name = str(entry.get("name") or "")
            if token in name.lower():
                return name
    return str(models[0].get("name"))


def _extract_with_ollama(b64_png: str) -> ImageAIExtractionResult:
    model = _resolve_ollama_model()
    try:
        resp = httpx.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": model,
                "stream": False,
                "think": False,
                "format": "json",
                "options": {"temperature": 0, "num_predict": 1400},
                "messages": [{"role": "user", "content": EXTRACTION_PROMPT, "images": [b64_png]}],
            },
            timeout=AI_IMAGE_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        content = (resp.json().get("message") or {}).get("content", "")
    except httpx.TimeoutException as exc:
        raise ImageAIExtractionError("AI_TIMEOUT", "AI image text extraction timed out. Retry processing the image.") from exc
    except Exception as exc:
        raise ImageAIExtractionError("AI_PROVIDER_ERROR", "Ollama failed to process the image.") from exc

    parsed = _normalize_extracted_payload(_parse_json_object(content))
    return ImageAIExtractionResult(provider="ollama", model=model, payload=parsed)


def _extract_with_openai(b64_png: str) -> ImageAIExtractionResult:
    if not OPENAI_API_KEY:
        raise ImageAIExtractionError("AI_PROVIDER_UNCONFIGURED", "OPENAI_API_KEY is not configured.")
    try:
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
            json={
                "model": OPENAI_VISION_MODEL,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": EXTRACTION_PROMPT},
                            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_png}"}},
                        ],
                    }
                ],
            },
            timeout=AI_IMAGE_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
    except httpx.TimeoutException as exc:
        raise ImageAIExtractionError("AI_TIMEOUT", "OpenAI vision extraction timed out.") from exc
    except Exception as exc:
        raise ImageAIExtractionError("AI_PROVIDER_ERROR", "OpenAI vision extraction failed.") from exc

    parsed = _normalize_extracted_payload(_parse_json_object(content))
    return ImageAIExtractionResult(provider="openai", model=OPENAI_VISION_MODEL, payload=parsed)


def _extract_with_gemini(b64_png: str) -> ImageAIExtractionResult:
    if not GEMINI_API_KEY:
        raise ImageAIExtractionError("AI_PROVIDER_UNCONFIGURED", "GEMINI_API_KEY is not configured.")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_VISION_MODEL}:generateContent?key={GEMINI_API_KEY}"
    try:
        resp = httpx.post(
            url,
            json={
                "contents": [
                    {
                        "parts": [
                            {"text": EXTRACTION_PROMPT},
                            {"inline_data": {"mime_type": "image/png", "data": b64_png}},
                        ]
                    }
                ],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
            },
            timeout=AI_IMAGE_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        candidates = resp.json().get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        content = "".join(str(part.get("text") or "") for part in parts)
    except httpx.TimeoutException as exc:
        raise ImageAIExtractionError("AI_TIMEOUT", "Gemini vision extraction timed out.") from exc
    except Exception as exc:
        raise ImageAIExtractionError("AI_PROVIDER_ERROR", "Gemini vision extraction failed.") from exc

    parsed = _normalize_extracted_payload(_parse_json_object(content))
    return ImageAIExtractionResult(provider="gemini", model=GEMINI_VISION_MODEL, payload=parsed)


def extract_image_text_with_ai(png_bytes: bytes) -> ImageAIExtractionResult:
    """Send normalized PNG image bytes to the configured AI vision provider and return structured JSON."""
    b64_png = base64.b64encode(png_bytes).decode("ascii")
    provider = AI_IMAGE_PROVIDER
    if provider == "openai":
        return _extract_with_openai(b64_png)
    if provider == "gemini":
        return _extract_with_gemini(b64_png)
    if provider == "ollama":
        return _extract_with_ollama(b64_png)

    if OPENAI_API_KEY:
        try:
            return _extract_with_openai(b64_png)
        except ImageAIExtractionError:
            pass
    if GEMINI_API_KEY:
        try:
            return _extract_with_gemini(b64_png)
        except ImageAIExtractionError:
            pass
    return _extract_with_ollama(b64_png)


def build_extracted_json_document(
    *,
    original_filename: str,
    file_extension: str,
    detected_mime_type: str,
    byte_size: int,
    sha256: str,
    image_meta: dict[str, Any],
    ai_result: ImageAIExtractionResult,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build both the full downloadable JSON document and the evidence-chunk payload."""
    chunk_payload = dict(ai_result.payload)
    full_document = {
        "schema_version": "cybertrace-image-json-v1",
        "source_image": {
            "filename": original_filename,
            "file_extension": file_extension,
            "detected_mime_type": detected_mime_type,
            "byte_size": byte_size,
            "sha256": sha256,
            "image_format": image_meta.get("image_format"),
            "width": image_meta.get("width"),
            "height": image_meta.get("height"),
        },
        "ai_extraction": {
            "provider": ai_result.provider,
            "model": ai_result.model,
            "extracted_at": datetime.now(timezone.utc).isoformat(),
        },
        **chunk_payload,
    }
    return full_document, chunk_payload
