import json

from . import config
from .gemini import generate_json
from .schemas import Script


def writer_prompt(facts: dict) -> str:
    return f"""You are the Writer for a 4-page family comic. Turn these facts into a script.

Facts: {json.dumps(facts, indent=2)}

Rules:
- Exactly 4 pages with these beats: 1 setup, 2 problem, 3 turning point, 4 ending.
- 2 or 3 panels per page.
- 'scene' is an art direction for an illustrator: who is in frame, what they are doing,
  setting, lighting, and emotion. Never ask for any written text, signs or letters in the scene.
- Vary 'shot' across panels (close-up, medium, wide).
- 'caption' is at most 20 words; 'dialogue' has at most 2 lines per panel, each at most 12 words.
- List every non-hero character in supporting_characters with a fixed physical description
  (use 'people_looks' from the facts when given).
- Warm, gentle tone suitable for all ages. Stay true to the facts; don't invent major events.
- Never describe the hero's age, body, face, hair or clothes. Refer to the hero only by name.
- The illustrator will draw the hero from a reference photo.
- For each panel, 'characters' lists exactly who is visible, using the hero's name and the
  supporting character names. Only include people actually present at that moment in the
  story; someone who arrives later must not appear before they arrive.
- 'scene' must not mention anyone who is not in 'characters'.
- In 'props', list 1-4 key objects that appear in several panels (e.g. a bicycle, a pot,
  an umbrella). Give each a fixed description with its color and any detail the story
  depends on (e.g. "no training wheels").
- For each panel, 'props' lists which of those key props are visible (empty list if none)."""


def write_script(client, facts: dict) -> Script:
    return generate_json(client, config.TEXT_MODEL, writer_prompt(facts), Script)
