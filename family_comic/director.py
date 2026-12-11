import datetime
import os
from typing import Callable, Dict, List, Optional, Tuple

from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from PIL import Image

from . import artist, config, layout
from .schemas import Panel, Script
from .verifier import verify_panel
from .writer import write_script

DIRECTOR_INSTRUCTION = """You are the Director of a 4-page watercolor family comic.
Goal: turn the user's memory into a finished comic where every panel passes the quality
check, while spending as few image generations as possible.

How to work:
1. Call write_script, then make_character_sheets.
2. Call draw_panel for every panel, then check_panel for every panel.
3. For each panel that fails, choose the cheapest fix that can work:
   - If the ONLY major problems are borders, frames or white margins, call trim_border
     (free), then check_panel again.
   - Otherwise call redraw_panel with a short, specific fix_instruction based on the
     suggested_fix (name the wrong object, the missing person, the face detail), then
     check_panel again.
   - If a tool returns an error about limits, call accept_panel with a short reason.
4. Never redraw a panel that passed. Minor glitches alone are acceptable.
5. When every panel has passed or been accepted, call build_comic_pdf.
6. Finish with a short summary: the story title, which panels you fixed, how, and why."""

Trace = Callable[[str, str], None]


class ComicJob:
    def __init__(self, client, photo: Image.Image, facts: dict, out_dir: str,
                 hero_hint: str = '', on_trace: Optional[Trace] = None):
        self.client, self.photo, self.facts, self.hero_hint = client, photo, facts, hero_hint
        self.run_dir = os.path.join(out_dir, datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
        for sub in ('cast', 'panels', 'pages', 'attempts'):
            os.makedirs(os.path.join(self.run_dir, sub), exist_ok=True)
        self.on_trace = on_trace or (lambda icon, msg: print(f'{icon} {msg}'))
        self.trace: List[Tuple[str, str]] = []
        self.script: Optional[Script] = None
        self.hero_sheet: Optional[Image.Image] = None
        self.cast_sheets: Dict[str, Image.Image] = {}
        self.panels: Dict[Tuple[int, int], Image.Image] = {}
        self.redraws: Dict[Tuple[int, int], int] = {}
        self._checked = set()
        self.stats = dict(verified=0, passed_first_time=0, redraws=0, trims=0,
                          gave_up=0, image_calls=0)
        self.pdf_path: Optional[str] = None
        self.summary = ''

    def log(self, icon: str, msg: str):
        self.trace.append((icon, msg))
        self.on_trace(icon, msg)

    def _path(self, *parts):
        return os.path.join(self.run_dir, *parts)

    def _find(self, panel_id: str) -> Tuple[int, Panel]:
        page, num = (int(x) for x in panel_id.lower().lstrip('p').split('.'))
        pn = next(x for p in self.script.pages if p.page == page for x in p.panels if x.panel == num)
        return page, pn

    def tools(self) -> list:
        job = self

        def write_script_tool() -> dict:
            """Writes the 4-page comic script from the user's memory facts. Call this first."""
            job.script = write_script(job.client, job.facts)
            with open(job._path('script.json'), 'w') as f:
                f.write(job.script.model_dump_json(indent=2))
            n = sum(len(p.panels) for p in job.script.pages)
            job.log('✏️', f'Writer: "{job.script.title}" — {n} panels, '
                          f'cast: {[c.name for c in job.script.supporting_characters]}')
            return {'title': job.script.title, 'hero': job.script.hero_name,
                    'supporting_characters': [c.name for c in job.script.supporting_characters],
                    'panels': list_panels()['panels']}

        def make_character_sheets() -> dict:
            """Draws reference sheets: the hero from the photo, everyone else from their description. Call before drawing panels."""
            img, err = artist.make_hero_sheet(job.client, job.photo, job.hero_hint)
            if img is None:
                return {'error': f'hero sheet failed ({err})'}
            job.hero_sheet = img
            img.save(job._path('cast', 'hero.png'))
            job.stats['image_calls'] += 1
            job.log('🧑‍🎨', f'Artist: character sheet for {job.script.hero_name} (from photo)')
            for c in job.script.supporting_characters:
                img, err = artist.make_cast_sheet(job.client, c, job.hero_sheet)
                if img is None:
                    return {'error': f'sheet for {c.name} failed ({err})'}
                job.cast_sheets[c.name] = img
                img.save(job._path('cast', f'{c.name.lower()}.png'))
                job.stats['image_calls'] += 1
                job.log('🧑‍🎨', f'Artist: character sheet for {c.name} (from description)')
            return {'sheets': [job.script.hero_name] + list(job.cast_sheets)}

        def list_panels() -> dict:
            """Lists every panel with the characters that should appear in it."""
            return {'panels': [{'panel_id': f'p{p.page}.{pn.panel}', 'characters': pn.characters,
                                'redraws_used': job.redraws.get((p.page, pn.panel), 0)}
                               for p in sorted(job.script.pages, key=lambda p: p.page)
                               for pn in sorted(p.panels, key=lambda x: x.panel)]}

        def draw_panel(panel_id: str) -> dict:
            """Costs one image generation: draws a panel for the first time."""
            page, pn = job._find(panel_id)
            if (page, pn.panel) in job.panels:
                return {'panel_id': panel_id, 'error': 'already drawn; use redraw_panel to change it'}
            prompt, refs = artist.panel_prompt(job.script, pn, job.photo, job.hero_sheet,
                                               job.cast_sheets, job.hero_hint)
            img, err = artist.draw_panel(job.client, prompt, refs)
            if img is None:
                return {'panel_id': panel_id, 'error': f'no image returned ({err})'}
            job.panels[(page, pn.panel)] = img
            img.save(job._path('panels', f'{panel_id}.png'))
            job.stats['image_calls'] += 1
            job.log('🎨', f'Artist drew {panel_id} [{", ".join(pn.characters)}]')
            return {'panel_id': panel_id, 'drawn': True}

        def check_panel(panel_id: str) -> dict:
            """Runs the independent quality check on one panel and returns pass/fail, problems and a suggested fix."""
            page, pn = job._find(panel_id)
            if (page, pn.panel) not in job.panels:
                return {'panel_id': panel_id, 'error': 'not drawn yet'}
            passed, rep, missing, extra = verify_panel(
                job.client, job.script, pn, job.panels[(page, pn.panel)], job.photo,
                job.hero_sheet, job.cast_sheets, job.hero_hint, job.facts)
            job.stats['verified'] += 1
            if panel_id not in job._checked:
                job._checked.add(panel_id)
                job.stats['passed_first_time'] += int(passed)
            major = [g.problem for g in rep.glitches if g.severity == 'major']
            minor = [g.problem for g in rep.glitches if g.severity == 'minor']
            job.log('🔍', f'Verifier {panel_id}: {"PASS" if passed else "FAIL"} '
                          f'(likeness {rep.likeness_score}/10)'
                          + (f' — {major[0]}' if major else '')
                          + (f' — missing {sorted(missing)}' if missing else ''))
            return {'panel_id': panel_id, 'passed': passed, 'likeness_score': rep.likeness_score,
                    'missing_characters': sorted(missing), 'extra_characters': sorted(extra),
                    'major_glitches': major, 'minor_glitches': minor,
                    'matches_scene': rep.matches_scene, 'suggested_fix': rep.fix_note}

        def trim_border(panel_id: str) -> dict:
            """Free fix: crops white margins and frame lines. Use when borders are the only major problem."""
            page, pn = job._find(panel_id)
            img = artist.trim_border(job.panels[(page, pn.panel)])
            job.panels[(page, pn.panel)] = img
            img.save(job._path('attempts', f'{panel_id}_trimmed.png'))
            job.stats['trims'] += 1
            job.log('✂️', f'Trimmed border on {panel_id}')
            return {'panel_id': panel_id, 'trimmed': True}

        def redraw_panel(panel_id: str, fix_instruction: str) -> dict:
            """Costs one image generation: redraws a panel with a fix instruction. Limited to 2 per panel and 6 per comic."""
            page, pn = job._find(panel_id)
            key = (page, pn.panel)
            if job.redraws.get(key, 0) >= config.MAX_REDRAWS_PER_PANEL:
                return {'panel_id': panel_id, 'error': 'redraw limit for this panel reached; accept it or trim'}
            if job.stats['redraws'] >= config.MAX_REDRAWS_PER_RUN:
                return {'panel_id': panel_id, 'error': 'redraw budget for this comic is used up'}
            prompt, refs = artist.panel_prompt(job.script, pn, job.photo, job.hero_sheet,
                                               job.cast_sheets, job.hero_hint, fix_instruction)
            img, err = artist.draw_panel(job.client, prompt, refs)
            if img is None:
                return {'panel_id': panel_id, 'error': f'no image returned ({err})'}
            job.redraws[key] = job.redraws.get(key, 0) + 1
            job.stats['redraws'] += 1
            job.stats['image_calls'] += 1
            job.panels[key] = img
            img.save(job._path('attempts', f'{panel_id}_redraw{job.redraws[key]}.png'))
            job.log('🎨', f'Artist redrew {panel_id} (redraw {job.redraws[key]}/'
                          f'{config.MAX_REDRAWS_PER_PANEL}): "{fix_instruction}"')
            return {'panel_id': panel_id, 'redrawn': True, 'redraws_used': job.redraws[key]}

        def accept_panel(panel_id: str, reason: str) -> dict:
            """Accepts a panel that still has problems when no more fixes are possible."""
            job.stats['gave_up'] += 1
            job.log('🤝', f'Accepted {panel_id} as-is: {reason}')
            return {'panel_id': panel_id, 'accepted': True}

        def build_comic_pdf() -> dict:
            """Lays out all panels with captions and dialogue and saves the 4-page PDF."""
            missing = [f'p{p.page}.{pn.panel}' for p in job.script.pages for pn in p.panels
                       if (p.page, pn.panel) not in job.panels]
            if missing:
                return {'error': f'panels not drawn yet: {missing}'}
            job.pdf_path = job._path('comic.pdf')
            pages = layout.build_pdf(job.script, job.panels, job.pdf_path)
            for i, pg in enumerate(pages, 1):
                pg.save(job._path('pages', f'page_{i}.png'))
            job.log('📄', f'PDF built: {job.pdf_path}')
            return {'pdf_path': job.pdf_path, 'pages': len(pages)}

        write_script_tool.__name__ = 'write_script'
        return [write_script_tool, make_character_sheets, list_panels, draw_panel, check_panel,
                trim_border, redraw_panel, accept_panel, build_comic_pdf]

    def agent(self) -> Agent:
        return Agent(model=config.AGENT_MODEL, name='director',
                     description='Produces a comic end to end: script, sheets, panels, quality fixes, PDF.',
                     instruction=DIRECTOR_INSTRUCTION, tools=self.tools())

    async def run(self) -> Optional[str]:
        sessions = InMemorySessionService()
        runner = Runner(agent=self.agent(), app_name=config.APP_NAME, session_service=sessions)
        session = await sessions.create_session(app_name=config.APP_NAME, user_id='user')
        msg = types.Content(role='user', parts=[types.Part(text="Make the comic from the user's memory.")])
        async for event in runner.run_async(user_id='user', session_id=session.id, new_message=msg):
            for call in event.get_function_calls():
                if call.name in ('trim_border', 'redraw_panel', 'accept_panel'):
                    args = ', '.join(f'{k}={v!r}' for k, v in (call.args or {}).items())
                    self.log('🎬', f'Director → {call.name}({args})')
            if event.is_final_response() and event.content and event.content.parts:
                self.summary = ''.join(p.text or '' for p in event.content.parts)
        self.log('📊', f'Stats: {self.stats}')
        return self.pdf_path


async def make_comic(client, photo: Image.Image, facts: dict, out_dir: str,
                     hero_hint: str = '', on_trace: Optional[Trace] = None) -> ComicJob:
    job = ComicJob(client, photo, facts, out_dir, hero_hint, on_trace)
    await job.run()
    return job
