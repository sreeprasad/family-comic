import asyncio
import datetime
import glob
import io
import itertools
import json
import os
import uuid

import google.auth
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from google.auth.transport import requests as auth_requests
from google.cloud import firestore, storage, tasks_v2
from PIL import Image, ImageOps
from pydantic import BaseModel

from family_comic import Interview, __version__, make_client, make_comic

PROJECT = os.environ.get('PROJECT', 'family-comic')
REGION = os.environ.get('REGION', 'us-west1')
BUCKET = os.environ.get('BUCKET', 'family-comic-media')
QUEUE = os.environ.get('QUEUE', 'comic-jobs')
RUNNER_SA = os.environ.get('RUNNER_SA', 'comic-runner@family-comic.iam.gserviceaccount.com')
SERVICE_URL = os.environ.get('SERVICE_URL', '')
TASK_TOKEN = os.environ.get('TASK_TOKEN', '')
MAX_PHOTO_BYTES = 10 * 1024 * 1024

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_methods=['*'], allow_headers=['*'])

gemini = make_client(os.environ.get('GOOGLE_API_KEY'))
db = firestore.Client(project=PROJECT)
bucket = storage.Client(project=PROJECT).bucket(BUCKET)
tasks = tasks_v2.CloudTasksClient()
creds, _ = google.auth.default(scopes=['https://www.googleapis.com/auth/cloud-platform'])
interviews = {}


class Message(BaseModel):
    message: str


class TaskBody(BaseModel):
    comic_id: str


def load_photo(data: bytes) -> Image.Image:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert('RGB')
    img.thumbnail((1280, 1280))
    return img


def signed_url(name: str, filename: str = '') -> str:
    if not creds.valid:
        creds.refresh(auth_requests.Request())
    return bucket.blob(name).generate_signed_url(
        version='v4', expiration=datetime.timedelta(days=7), method='GET',
        service_account_email=RUNNER_SA, access_token=creds.token,
        response_disposition=f'attachment; filename="{filename}"' if filename else None)


def start_comic(interview_id: str, iv: Interview) -> str:
    comic_id = uuid.uuid4().hex[:12]
    db.collection('comics').document(comic_id).set({
        'status': 'queued', 'created': firestore.SERVER_TIMESTAMP,
        'interview_id': interview_id, 'photo': f'uploads/{interview_id}.jpg',
        'facts': iv.facts(), 'hero_hint': iv.hero_hint})
    task = {
        'http_request': {
            'http_method': tasks_v2.HttpMethod.POST,
            'url': f'{SERVICE_URL}/tasks/make-comic',
            'headers': {'Content-Type': 'application/json', 'X-Task-Token': TASK_TOKEN},
            'body': json.dumps({'comic_id': comic_id}).encode(),
        },
        'dispatch_deadline': {'seconds': 1800},
    }
    tasks.create_task(parent=tasks.queue_path(PROJECT, REGION, QUEUE), task=task)
    interviews.pop(interview_id, None)
    return comic_id


def run_job(comic_id: str, doc: dict, ref) -> None:
    photo = Image.open(io.BytesIO(bucket.blob(doc['photo']).download_as_bytes())).convert('RGB')
    trace = ref.collection('trace')
    counter = itertools.count()

    def on_trace(icon: str, msg: str) -> None:
        print(f'{comic_id} {icon} {msg}')
        trace.add({'n': next(counter), 'icon': icon, 'msg': msg})

    job = asyncio.run(make_comic(gemini, photo, doc['facts'], f'/tmp/comics/{comic_id}',
                                 hero_hint=doc['hero_hint'], on_trace=on_trace))
    pages = sorted(glob.glob(f'{job.run_dir}/pages/*.png'))
    pdfs = glob.glob(f'{job.run_dir}/**/*.pdf', recursive=True)
    if not pages or not pdfs:
        raise RuntimeError('the comic was not finished')
    names = []
    for i, path in enumerate(pages, 1):
        name = f'comics/{comic_id}/page_{i}.png'
        bucket.blob(name).upload_from_filename(path, content_type='image/png')
        names.append(name)
    pdf = f'comics/{comic_id}/comic.pdf'
    bucket.blob(pdf).upload_from_filename(pdfs[0], content_type='application/pdf')
    ref.update({'status': 'done', 'finished': firestore.SERVER_TIMESTAMP,
                'title': job.script.title if job.script else '', 'pages': names, 'pdf': pdf,
                'stats': job.stats, 'summary': job.summary})


@app.get('/health')
def health():
    return {'ok': True, 'version': __version__, 'gemini_key': bool(os.environ.get('GOOGLE_API_KEY'))}


@app.post('/interviews')
async def start_interview(photo: UploadFile = File(...)):
    data = await photo.read()
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, 'photo is larger than 10 MB')
    try:
        img = load_photo(data)
    except Exception:
        raise HTTPException(400, 'that file is not an image')
    interview_id = uuid.uuid4().hex[:12]
    buf = io.BytesIO()
    img.save(buf, 'JPEG', quality=90)
    bucket.blob(f'uploads/{interview_id}.jpg').upload_from_string(buf.getvalue(), content_type='image/jpeg')
    iv = Interview(gemini, img)
    interviews[interview_id] = iv
    reply = await iv.send('Hi! I uploaded a photo and want to make a comic.')
    return {'interview_id': interview_id, 'reply': reply, 'done': iv.done}


@app.post('/interviews/{interview_id}/messages')
async def send_message(interview_id: str, body: Message):
    iv = interviews.get(interview_id)
    if iv is None:
        raise HTTPException(404, 'interview not found or expired; please start again')
    reply = await iv.send(body.message[:2000])
    out = {'reply': reply, 'done': iv.done}
    if iv.done:
        out['comic_id'] = start_comic(interview_id, iv)
    return out


@app.post('/tasks/make-comic')
async def make_comic_task(body: TaskBody, x_task_token: str = Header('')):
    if not TASK_TOKEN or x_task_token != TASK_TOKEN:
        raise HTTPException(403, 'forbidden')
    ref = db.collection('comics').document(body.comic_id)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(404, 'comic not found')
    doc = snap.to_dict()
    if doc['status'] != 'queued':
        return {'skipped': doc['status']}
    ref.update({'status': 'running', 'started': firestore.SERVER_TIMESTAMP})
    try:
        await asyncio.to_thread(run_job, body.comic_id, doc, ref)
    except Exception as e:
        ref.update({'status': 'failed', 'error': str(e)[:500]})
        return {'status': 'failed'}
    return {'status': 'done'}


@app.get('/comics/{comic_id}')
def get_comic(comic_id: str):
    ref = db.collection('comics').document(comic_id)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(404, 'comic not found')
    doc = snap.to_dict()
    out = {k: doc.get(k) for k in ('status', 'title', 'error', 'stats')}
    out['trace'] = [f"{t.get('icon')} {t.get('msg')}" for t in ref.collection('trace').order_by('n').stream()]
    if doc['status'] == 'done':
        out['pages'] = [signed_url(p) for p in doc['pages']]
        out['pdf'] = signed_url(doc['pdf'], f'{comic_id}.pdf')
    return out
