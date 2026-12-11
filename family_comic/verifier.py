import json
from typing import Set, Tuple

from . import config
from .artist import prop_lines, reference_images
from .gemini import generate_json
from .schemas import Panel, PanelReport, Script


def verify_panel(client, script: Script, pn: Panel, img, photo, hero_sheet, cast_sheets,
                 hero_hint: str, facts: dict) -> Tuple[bool, PanelReport, Set[str], Set[str]]:
    refs, notes = reference_images(script, pn, photo, hero_sheet, cast_sheets, hero_hint, start=2)
    props = prop_lines(script, pn) or ['- (none)']
    prompt = f"""You are a strict quality checker for a watercolor comic. Judge image 1 only.

Reference images:
image 1: the PANEL to judge
{chr(10).join(notes)}

The panel should show exactly these characters: {', '.join(pn.characters)}
Key objects that must match these descriptions exactly:
{chr(10).join(props)}
Scene description: {pn.scene}
Story facts (the panel must not contradict them): {json.dumps(facts)}

Check:
1. likeness_score (1-10): does {script.hero_name} in the panel look like the reference photo
   (face shape, glasses, facial hair, hair)? Use 10 if {script.hero_name} is not supposed to appear.
2. characters_seen: list the names of the characters you can see, using the names above.
   Use "unknown person" for anyone who matches no reference.
3. glitches: list concrete problems, each with a severity.
   "major" = a casual reader would notice it: duplicated prominent objects or props,
   extra or missing limbs, warped faces, any written text or letters, white margins,
   frame lines or borders around the art, a character wearing different clothes from their
   character sheet, a key object that does not match its description
   (wrong color, wrong parts), or anything that contradicts the story facts.
   "minor" = small background details most readers would never notice.
   Normal objects are NOT glitches (a pot has two handles, a kitchen has many utensils).
   Empty list if none.
4. matches_scene: true if the main action of the scene is shown.
5. fix_note: one short instruction an illustrator could follow to fix the biggest problem,
   or "" if nothing needs fixing."""

    rep = generate_json(client, config.VERIFIER_MODEL, [prompt, img] + refs, PanelReport, temperature=0)
    expected, seen = set(pn.characters), set(rep.characters_seen)
    missing, extra = expected - seen, seen - expected
    major = [g for g in rep.glitches if g.severity == 'major']
    passed = (rep.likeness_score >= config.LIKENESS_PASS and not missing and not extra
              and not major and rep.matches_scene)
    return passed, rep, missing, extra
