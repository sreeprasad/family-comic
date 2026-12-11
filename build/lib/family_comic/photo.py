from PIL import Image

from . import config
from .gemini import generate_json
from .schemas import PhotoReport

PHOTO_PROMPT = """Look at this photo and list every clearly visible person.
For each person give:
- position: where they are in the photo (left, center, right, front, back...)
- description: a short description of VISIBLE features only — glasses, facial hair,
  hair, clothing colors. Do not guess names, identity, ethnicity, or personal details.
- age_group: "child" (under 18) or "adult".
Set usable=false (and explain in problem) if no face is clear enough to draw a
recognizable cartoon of that person."""


def describe_photo(client, photo: Image.Image) -> PhotoReport:
    return generate_json(client, config.TEXT_MODEL, [PHOTO_PROMPT, photo], PhotoReport, temperature=0)
