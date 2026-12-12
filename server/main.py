import os

from fastapi import FastAPI

from family_comic import __version__

app = FastAPI()


@app.get('/health')
def health():
    return {'ok': True, 'version': __version__, 'gemini_key': bool(os.environ.get('GOOGLE_API_KEY'))}
