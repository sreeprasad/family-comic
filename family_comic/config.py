import os


def _env(name, default, cast=str):
    return cast(os.environ.get(name, default))


TEXT_MODEL = _env('TEXT_MODEL', 'gemini-3.8-flash')
IMAGE_MODEL = _env('IMAGE_MODEL', 'gemini-3.1-flash-image')
VERIFIER_MODEL = _env('VERIFIER_MODEL', 'gemini-3.8-flash')
AGENT_MODEL = _env('AGENT_MODEL', 'gemini-3.8-flash')

STYLE = "soft watercolor children's-storybook"

MAX_REDRAWS_PER_PANEL = _env('MAX_REDRAWS_PER_PANEL', 2, int)
MAX_REDRAWS_PER_RUN = _env('MAX_REDRAWS_PER_RUN', 6, int)
LIKENESS_PASS = _env('LIKENESS_PASS', 7, int)

APP_NAME = 'family_comic'
FONT_DIR = _env('FONT_DIR', os.path.join(os.path.expanduser('~'), '.cache', 'family_comic', 'fonts'))
