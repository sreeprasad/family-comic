from typing import List

from pydantic import BaseModel


class Dialogue(BaseModel):
    speaker: str
    line: str


class Panel(BaseModel):
    panel: int
    shot: str
    characters: List[str]
    props: List[str]
    scene: str
    caption: str
    dialogue: List[Dialogue]


class Page(BaseModel):
    page: int
    beat: str
    panels: List[Panel]


class Character(BaseModel):
    name: str
    look: str


class Prop(BaseModel):
    name: str
    look: str


class Script(BaseModel):
    title: str
    hero_name: str
    supporting_characters: List[Character]
    props: List[Prop]
    pages: List[Page]


class Glitch(BaseModel):
    problem: str
    severity: str


class PanelReport(BaseModel):
    likeness_score: int
    characters_seen: List[str]
    glitches: List[Glitch]
    matches_scene: bool
    fix_note: str


class PersonInPhoto(BaseModel):
    position: str
    description: str
    age_group: str


class PhotoReport(BaseModel):
    usable: bool
    problem: str
    people: List[PersonInPhoto]
