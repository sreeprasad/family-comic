from typing import Callable, Optional

from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from PIL import Image

from . import config
from .photo import describe_photo

STORY_FIELDS = {
    'when_where': 'when and where it happened',
    'what_happened': 'what happened, in a few sentences',
    'feelings': 'how the hero (and others) felt along the way',
    'ending': 'how it ended',
}

INTERVIEWER_INSTRUCTION = """You are a warm, curious interviewer for a family-comic app.
Your goal: collect one happy family memory so it can become a 4-page comic, in about
5-8 short questions. Be friendly and brief. Ask ONE question at a time.

How to work:
1. Start by calling look_at_photo.
   - If the photo is not usable, explain why and ask for a clearer photo. Stop there.
   - If there is one adult, ask their name and call choose_hero.
   - If there are several people, list them briefly by position and description
     (never guess names) and ask which one is the hero and what their name is.
     Then call choose_hero. Only adults can be the hero.
2. Ask what memory with the hero they want to turn into a comic.
3. Ask follow-up questions only for what is still missing (use check_story).
   Save each answer right away with save_fact.
4. For every other person in the memory, ask their name, relation to the hero, and how they
   look (hair, usual clothes, rough age), then call save_person. If they are in the photo,
   you may offer the photo description, but children are always described in words only.
5. Keep the story gentle and suitable for all ages. If the user shares something sad or
   private, be kind and steer toward a happy memory instead.
6. When check_story says ready, give a 2-3 sentence recap, call finish_interview, and tell
   the user their comic is being made."""

Trace = Callable[[str, str], None]


class Interview:
    def __init__(self, client, photo: Image.Image, on_trace: Optional[Trace] = None):
        self.client, self.photo = client, photo
        self.on_trace = on_trace or (lambda icon, msg: print(f'{icon} {msg}'))
        self.photo_report = None
        self.hero = None
        self.hero_hint = ''
        self.people = []
        self.story = {}
        self.done = False
        self._sessions = InMemorySessionService()
        self._runner = Runner(agent=self.agent(), app_name=config.APP_NAME, session_service=self._sessions)
        self._session = None

    def tools(self) -> list:
        iv = self

        def look_at_photo() -> dict:
            """Lists the people in the uploaded photo (position, visible features, child or adult). Call this first."""
            if iv.photo_report is None:
                iv.photo_report = describe_photo(iv.client, iv.photo)
            rep = iv.photo_report
            iv.on_trace('📷', f'Photo: {len(rep.people)} people'
                              + ('' if rep.usable else f' — NOT usable: {rep.problem}'))
            return {'usable': rep.usable, 'problem': rep.problem,
                    'people': [{'number': i, 'position': p.position, 'description': p.description,
                                'age_group': p.age_group} for i, p in enumerate(rep.people, 1)]}

        def choose_hero(person_number: int, hero_name: str) -> dict:
            """Records which person in the photo is the hero, and their name."""
            people = iv.photo_report.people if iv.photo_report else []
            if not 1 <= person_number <= len(people):
                return {'error': f'person_number must be between 1 and {len(people)}'}
            p = people[person_number - 1]
            if p.age_group != 'adult':
                return {'error': 'The hero must be an adult. Children are never drawn from their photo. '
                                 'Ask the user to choose an adult, or to upload a photo of an adult.'}
            iv.hero, iv.hero_hint = hero_name, f'the person {p.position}: {p.description}'
            iv.on_trace('🦸', f'Hero: {hero_name} = person {person_number} ({p.position})')
            return {'hero': hero_name, 'drawn_from': p.description}

        def save_person(name: str, relation_to_hero: str, looks: str) -> dict:
            """Saves another person in the memory: name, relation to the hero, and how they look."""
            iv.people = [x for x in iv.people if x['name'] != name]
            iv.people.append({'name': name, 'relation': relation_to_hero, 'looks': looks})
            iv.on_trace('👥', f'Person: {name} ({relation_to_hero}) — {looks}')
            return {'saved': name}

        def save_fact(field: str, value: str) -> dict:
            """Saves one part of the memory. field is one of: when_where, what_happened, feelings, ending."""
            if field not in STORY_FIELDS:
                return {'error': f'field must be one of {list(STORY_FIELDS)}'}
            iv.story[field] = value
            iv.on_trace('📝', f'{field}: {value}')
            return {'saved': field}

        def check_story() -> dict:
            """Says what is still missing before the comic can be made."""
            return iv.missing()

        def finish_interview() -> dict:
            """Call only when check_story says ready. Hands the memory to the Director."""
            status = iv.missing()
            if not status['ready']:
                return {'error': 'not ready yet', **status}
            iv.done = True
            iv.on_trace('✅', 'Interview complete — handing the memory to the Director')
            return {'done': True}

        return [look_at_photo, choose_hero, save_person, save_fact, check_story, finish_interview]

    def agent(self) -> Agent:
        return Agent(model=config.AGENT_MODEL, name='interviewer',
                     description='Interviews the user about one family memory and collects the story facts.',
                     instruction=INTERVIEWER_INSTRUCTION, tools=self.tools())

    def missing(self) -> dict:
        missing = [f'{k} ({v})' for k, v in STORY_FIELDS.items() if not self.story.get(k)]
        if not self.hero:
            missing.insert(0, 'hero (who in the photo, and their name)')
        return {'ready': not missing, 'missing': missing}

    def facts(self) -> dict:
        return {
            'hero': self.hero,
            'who_else': '; '.join(f"{p['name']} ({p['relation']})" for p in self.people) or 'nobody else',
            'people_looks': '; '.join(f"{p['name']}: {p['looks']}" for p in self.people),
            **{k: self.story.get(k, '') for k in STORY_FIELDS},
        }

    async def send(self, message: str) -> str:
        if self._session is None:
            self._session = await self._sessions.create_session(app_name=config.APP_NAME, user_id='user')
        content = types.Content(role='user', parts=[types.Part(text=message)])
        reply = ''
        async for event in self._runner.run_async(user_id='user', session_id=self._session.id,
                                                  new_message=content):
            if event.is_final_response() and event.content and event.content.parts:
                reply = ''.join(p.text or '' for p in event.content.parts)
        return reply
