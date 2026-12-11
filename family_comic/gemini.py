import io
import os
from typing import Optional, Tuple

from google import genai
from google.genai import types
from PIL import Image


def make_client(api_key: Optional[str] = None) -> genai.Client:
    key = api_key or os.environ.get('GOOGLE_API_KEY') or os.environ.get('GEMINI_API_KEY')
    if not key:
        raise ValueError('No Gemini API key: pass api_key or set GOOGLE_API_KEY.')
    os.environ['GOOGLE_API_KEY'] = key
    os.environ.setdefault('GOOGLE_GENAI_USE_VERTEXAI', 'FALSE')
    return genai.Client(api_key=key)


def generate_image(client, model: str, prompt: str, refs: list) -> Tuple[Optional[Image.Image], str]:
    resp = client.models.generate_content(
        model=model, contents=[prompt] + list(refs),
        config=types.GenerateContentConfig(response_modalities=['TEXT', 'IMAGE']))
    for part in resp.candidates[0].content.parts:
        if part.inline_data:
            return Image.open(io.BytesIO(part.inline_data.data)).convert('RGB'), ''
    return None, str(resp.candidates[0].finish_reason)


def generate_json(client, model: str, contents, schema, temperature: Optional[float] = None):
    cfg = dict(response_mime_type='application/json', response_schema=schema)
    if temperature is not None:
        cfg['temperature'] = temperature
    resp = client.models.generate_content(
        model=model, contents=contents, config=types.GenerateContentConfig(**cfg))
    return resp.parsed
