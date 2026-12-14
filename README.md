# Family Comic

Upload a photo, tell a memory, get a 4-page comic starring the person in the photo.

**Try it:** https://family-comic.web.app

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/sreeprasad/family-comic/blob/main/notebooks/family_comic_demo.ipynb)

**Sample:** [sample_comic.pdf](my_story.pdf)

## How it works

Two agents make the decisions, and tools do the work.

| Part | Kind | Job |
|---|---|---|
| Interviewer | agent | Picks the hero and asks about the memory until the story is complete |
| Director | agent | Runs the script, panels, checks, fixes and PDF |
| Writer | tool | Turns the memory into a 4-page script |
| Artist | tool | Draws the characters and panels from the photo |
| Verifier | tool | Checks each panel for likeness, the right people and glitches |
| Layout | tool | Puts the panels, captions and dialogue on pages and builds the PDF |

Code decides whether a panel passes, and redraws are limited in code. Only an adult can be the hero, and children are never drawn from their photo.

## Stack

Gemini, Google ADK, Cloud Run, Cloud Tasks, Firestore, Cloud Storage, Firebase Hosting, Cloud Build.

## Quick start

```bash
pip install git+https://github.com/sreeprasad/family-comic.git
export GOOGLE_API_KEY=...
```

Then follow the Colab notebook, or see `notebooks/family_comic_demo.ipynb`.

 
