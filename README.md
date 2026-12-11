# Family Comic

Upload a photo, tell a memory, get a 4 page comic starring the person in the photo.

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/sreeprasad/family-comic/blob/main/notebooks/family_comic_demo.ipynb)

## How it works

Two agents make the decisions and tools do the work.

| Part | Kind | Job |
|---|---|---|
| Interviewer | agent |picks the hero, asks about the memory until the story is complete |
| Director | agent | Runs script, panels, checks, fixes, PDF |
| Writer | tool | Turns the memory into a 4 page story |
| Artist | tool | Draws characters from the photo |
| Verifier | tool | Reports likeness and whether it matches the scene |
| Layout | tool | Puts the photo. Only an adult can be the hero.


## Quick start

```bash
pip install git+https://github.com/sreeprasad/family-comic.git
export GOOGLE_API_KEY=...
```
