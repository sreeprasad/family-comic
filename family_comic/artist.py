from typing import Dict, List, Tuple

from PIL import Image, ImageOps

from . import config
from .gemini import generate_image
from .schemas import Character, Panel, Script

HERO_SHEET_PROMPT = f"""Create a character reference sheet of the person in the attached photo,
drawn as a hero in a {config.STYLE} style.

Show: one full-body front view, one three-quarter view, and one close-up of the face,
side by side on a plain white background.

The person must be clearly recognizable: keep their face shape, eyes, nose, skin tone,
hairstyle, hair color, facial hair, glasses (if any) and approximate age exactly as in the photo.
Simple everyday clothes in muted colors.

No text, no labels, no captions, no borders."""


def make_hero_sheet(client, photo: Image.Image, hero_hint: str = ''):
    prompt = HERO_SHEET_PROMPT
    if hero_hint:
        prompt += f'\nIf the photo shows several people, draw only {hero_hint}.'
    return generate_image(client, config.IMAGE_MODEL, prompt, [photo])


def make_cast_sheet(client, character: Character, style_ref: Image.Image):
    prompt = f"""Create a character reference sheet for {character.name}: {character.look}

Show one full-body front view, one three-quarter view, and one close-up of the face,
side by side on a plain white background.

Use the attached image ONLY as a reference for the art style ({config.STYLE}).
Do NOT copy the person in it — {character.name} is a different person.

No text, no labels, no borders."""
    return generate_image(client, config.IMAGE_MODEL, prompt, [style_ref])


def reference_images(script: Script, pn: Panel, photo, hero_sheet, cast_sheets: Dict[str, Image.Image],
                     hero_hint: str, start: int = 1) -> Tuple[list, List[str]]:
    refs, notes = [], []
    if script.hero_name in pn.characters:
        refs += [photo, hero_sheet]
        notes += [f'image {start}: photo of {script.hero_name}'
                  + (f' ({hero_hint} if several people appear)' if hero_hint else ''),
                  f"image {start + 1}: {script.hero_name}'s character sheet"]
    for name in pn.characters:
        if name in cast_sheets:
            refs.append(cast_sheets[name])
            notes.append(f"image {start + len(refs) - 1}: {name}'s character sheet")
    return refs, notes


def prop_lines(script: Script, pn: Panel) -> List[str]:
    look = {p.name: p.look for p in script.props}
    return [f'- {n}: {look[n]}' for n in pn.props if n in look]


def panel_prompt(script: Script, pn: Panel, photo, hero_sheet, cast_sheets, hero_hint: str,
                 fix_instruction: str = '') -> Tuple[str, list]:
    refs, notes = reference_images(script, pn, photo, hero_sheet, cast_sheets, hero_hint)
    props = prop_lines(script, pn)
    prompt = f"""Draw one comic panel in a {config.STYLE} style.

Shot: {pn.shot}
Scene: {pn.scene}

ONLY these characters appear: {', '.join(pn.characters)}. No other people.
Each must look exactly like their reference, wearing the SAME clothes as on their character sheet:
{chr(10).join(notes)}
"""
    if props:
        prompt += f"\nThese objects must look exactly like this:\n{chr(10).join(props)}\n"
    if fix_instruction:
        prompt += f"\nIMPORTANT FIX from the quality check: {fix_instruction}\n"
    prompt += """
Full-bleed illustration that fills the entire image edge to edge.
No white margins, no frame lines, no text, no letters, no speech bubbles."""
    return prompt, refs


def draw_panel(client, prompt: str, refs: list):
    return generate_image(client, config.IMAGE_MODEL, prompt, refs)


def trim_border(img: Image.Image) -> Image.Image:
    img = img.convert('RGB')
    mask = ImageOps.invert(img.convert('L')).point(lambda v: 255 if v > 20 else 0)
    l, t, r, b = mask.getbbox() or (0, 0, img.width, img.height)
    inset = int(0.02 * min(img.width, img.height))
    return img.crop((l + inset, t + inset, r - inset, b - inset))
