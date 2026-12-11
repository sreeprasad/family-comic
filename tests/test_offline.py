import io

import pytest
from google.adk.tools import FunctionTool
from PIL import Image, ImageDraw

from family_comic import ComicJob, Interview, config
from family_comic.artist import trim_border
from family_comic.schemas import (Character, Dialogue, Glitch, Page, Panel, PanelReport,
                                  PersonInPhoto, PhotoReport, Prop, Script)


def _png():
    buf = io.BytesIO()
    Image.new('RGB', (1376, 768), (140, 170, 200)).save(buf, 'PNG')
    return buf.getvalue()


def fake_script():
    def pn(n, chars, props=(), cap='A caption.'):
        return Panel(panel=n, shot='wide', characters=list(chars), props=list(props), scene='x',
                     caption=cap, dialogue=[Dialogue(speaker='Arun', line='Hello there!')])
    return Script(
        title='Test Comic', hero_name='Arun',
        supporting_characters=[Character(name='Amma', look='woman with glasses, navy jacket')],
        props=[Prop(name='pot', look='steel pot')],
        pages=[Page(page=1, beat='setup', panels=[pn(1, ['Arun'], ['pot']), pn(2, ['Arun']), pn(3, ['Arun'], cap='')]),
               Page(page=2, beat='problem', panels=[pn(1, ['Arun']), pn(2, ['Arun'])]),
               Page(page=3, beat='turn', panels=[pn(1, ['Arun', 'Amma']), pn(2, ['Arun', 'Amma'])]),
               Page(page=4, beat='end', panels=[pn(1, ['Arun', 'Amma'])])])


class _Resp:
    def __init__(self, parts=(), parsed=None):
        cand = type('C', (), {})()
        cand.content = type('X', (), {'parts': list(parts)})()
        cand.finish_reason = 'STOP'
        self.candidates, self.parsed = [cand], parsed


class _Part:
    def __init__(self, data):
        self.inline_data = type('D', (), {'data': data})()
        self.text = None


class FakeClient:
    def __init__(self, verifier_report=None):
        self.verifier_report = verifier_report
        self.models = self

    def generate_content(self, model, contents, config):
        if getattr(config, 'response_modalities', None):
            return _Resp(parts=[_Part(_png())])
        schema = config.response_schema
        if schema is Script:
            return _Resp(parsed=fake_script())
        if schema is PhotoReport:
            return _Resp(parsed=PhotoReport(usable=True, problem='', people=[
                PersonInPhoto(position='left', description='woman', age_group='adult'),
                PersonInPhoto(position='center', description='man with glasses', age_group='adult'),
                PersonInPhoto(position='right', description='girl', age_group='child')]))
        if schema is PanelReport:
            return _Resp(parsed=self.verifier_report or PanelReport(
                likeness_score=9, characters_seen=['Arun'], glitches=[], matches_scene=True, fix_note=''))
        raise AssertionError(f'unexpected schema {schema}')


def tools_by_name(obj):
    return {f.__name__: f for f in obj.tools()}


@pytest.fixture
def photo():
    return Image.new('RGB', (400, 300), 'white')


def test_tool_declarations(tmp_path, photo):
    job = ComicJob(FakeClient(), photo, {}, str(tmp_path))
    names = [FunctionTool(f)._get_declaration().name for f in job.tools()]
    assert names[0] == 'write_script' and names[-1] == 'build_comic_pdf'
    assert len([FunctionTool(f)._get_declaration() for f in Interview(FakeClient(), photo).tools()]) == 6


def test_full_pipeline(tmp_path, photo):
    job = ComicJob(FakeClient(), photo, {}, str(tmp_path), hero_hint='the man in the center',
                   on_trace=lambda *_: None)
    t = tools_by_name(job)
    assert t['write_script']()['title'] == 'Test Comic'
    assert t['make_character_sheets']()['sheets'] == ['Arun', 'Amma']
    ids = [p['panel_id'] for p in t['list_panels']()['panels']]
    assert t['build_comic_pdf']()['error'].startswith('panels not drawn')
    for pid in ids:
        assert t['draw_panel'](pid)['drawn']
        t['check_panel'](pid)
    assert 'error' in t['draw_panel']('p1.1')
    assert t['build_comic_pdf']()['pages'] == 4
    assert job.stats['image_calls'] == 2 + len(ids)


def test_redraw_budget(tmp_path, photo, monkeypatch):
    monkeypatch.setattr(config, 'MAX_REDRAWS_PER_RUN', 3)
    job = ComicJob(FakeClient(), photo, {}, str(tmp_path), on_trace=lambda *_: None)
    t = tools_by_name(job)
    t['write_script']()
    t['make_character_sheets']()
    t['draw_panel']('p1.1')
    t['draw_panel']('p1.2')
    assert t['redraw_panel']('p1.1', 'fix')['redrawn']
    assert t['redraw_panel']('p1.1', 'fix')['redrawn']
    assert 'limit for this panel' in t['redraw_panel']('p1.1', 'fix')['error']
    assert t['redraw_panel']('p1.2', 'fix')['redrawn']
    assert 'budget' in t['redraw_panel']('p1.2', 'fix')['error']


@pytest.mark.parametrize('severity,expected', [('major', False), ('minor', True)])
def test_only_major_glitches_fail(tmp_path, photo, severity, expected):
    report = PanelReport(likeness_score=9, characters_seen=['Arun'], matches_scene=True, fix_note='',
                         glitches=[Glitch(problem='something', severity=severity)])
    job = ComicJob(FakeClient(report), photo, {}, str(tmp_path), on_trace=lambda *_: None)
    t = tools_by_name(job)
    t['write_script']()
    t['make_character_sheets']()
    t['draw_panel']('p1.1')
    assert t['check_panel']('p1.1')['passed'] is expected


def test_trim_border():
    img = Image.new('RGB', (1000, 600), 'white')
    ImageDraw.Draw(img).rectangle([40, 40, 960, 560], fill=(150, 120, 90), outline='black', width=5)
    assert trim_border(img).getpixel((0, 0)) == (150, 120, 90)


def test_interviewer_rules(photo):
    iv = Interview(FakeClient(), photo, on_trace=lambda *_: None)
    t = tools_by_name(iv)
    assert len(t['look_at_photo']()['people']) == 3
    assert 'adult' in t['choose_hero'](3, 'Tara')['error']
    assert t['choose_hero'](2, 'Arun')['hero'] == 'Arun'
    assert 'error' in t['save_fact']('bogus', 'x')
    assert 'error' in t['finish_interview']()
    for field in ('when_where', 'what_happened', 'feelings', 'ending'):
        t['save_fact'](field, field)
    t['save_person']('Amma', 'mother', 'glasses, navy jacket')
    assert t['finish_interview']()['done'] and iv.done
    assert iv.facts()['hero'] == 'Arun' and 'Amma' in iv.facts()['people_looks']
    assert 'center' in iv.hero_hint
