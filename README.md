# ReStyleMotion – Setup Guide

## Architecture

```
Next.js (local :3000)  ←→  FastAPI (local :8000)  ←→  Hugging Face Spaces (gradio_client)
                                                      A. yisol/IDM-VTON        /tryon           upper-body try-on
                                                      B. levihsu/OOTDiffusion  /process_dc      lower-body / dress try-on
                                                      C. ChopperBlu/wan22-i2v  /generate_video  walking video
```



---

## One-click start (Windows)

Double-click **`start.bat`** in the project folder. It

1. sets up anything that is missing (Python environment, packages, `.env` from the example),
2. starts the backend (port 8000) and the frontend (port 3000) in the background,
3. waits until both answer, then opens http://localhost:3000,
4. reports whether the remote lip-sync GPU (Colab) is online, busy or not available. If the ngrok
   address has expired it tells you to put the new one in `restylemotion-api\.env` as
   `LATENTSYNC_API_URL`. With `LATENTSYNC_FALLBACK=true` the app still works without lip-sync.

Double-click **`stop.bat`** to stop both servers (only the ones `start.bat` started).

- `start.bat -Clean` deletes the frontend build cache first (use it when the page is unstyled).
- `start.bat -NoBrowser` does not open the browser.
- Server output is in the `logs` folder: `backend.err.log` and `frontend.log`.
- After changing `.env`, run `stop.bat` and then `start.bat` again.

The manual steps below do the same by hand.

## Quick Start

### 1. Configure the backend
```bash
cd restylemotion-api
copy .env.example .env
```
Edit `.env`:

| Variable | Required | Meaning |
|----------|----------|---------|
| `HF_TOKEN_TRYON` | yes | Hugging Face token of account 1, used for Spaces A and B |
| `HF_TOKEN_VIDEO` | yes | Hugging Face token of account 2, used for Space C |
| `IDM_SPACE` | no | default `yisol/IDM-VTON` |
| `OOTD_SPACE` | no | default `levihsu/OOTDiffusion` |
| `VIDEO_SPACE` | no | default `ChopperBlu/wan22-i2v` |
| `DEMO_MODE` | no | `true` = do not call any Space, use `demo_results/` |
| `KAGGLE_URL`, `KAGGLE_VIDEO_URL` | no | no longer used by the pipeline (old Kaggle relay) |

Without a token a Space is called anonymously, which has a much smaller free GPU quota.
Tokens are only read from `.env`; they are never logged.

### 2. Install backend dependencies
```bash
pip install -r requirements.txt
```

### 3. Run the backend
```bash
uvicorn main:app --reload --port 8000
```
Verify: http://localhost:8000/api/health and http://localhost:8000/api/health/spaces

### 4. Run the frontend
```bash
cd frontend
npm install
npm run dev
```
Open http://localhost:3000/studio

---

## Studio modes

**Advertisement** (default): try-on → scene → walking video → (optional voice-over).
- Scene: a preset photo, your own uploaded photo, or a typed description (typed scenes use a neutral
  gradient for the first frame; the text only goes into the prompt).
- Direction (toward camera / left to right / right to left), woman / man / person, 16:9 or 9:16, 2–5 s.
- The prompt is built automatically and can be edited; **Reset** restores the built prompt.
- Ad script: English or Urdu voice-over made with edge-tts and mixed in with ffmpeg.
  If it fails, the silent video is kept and a yellow notice is shown.

**Try-on video** (classic): try-on → background preset → AI motion video.

Scene photos live in `restylemotion-api/scene_presets/` – see the README there to drop in your own
16:9 photos (placeholders are drawn until you do).

### Saving GPU quota
- **Draft** uses 20 denoise steps (IDM-VTON), 15 steps (OOTDiffusion) and 3-second videos.
  **Final** uses 30 / 20 steps and your chosen duration.
- Results are cached in `space_cache/` by a hash of the inputs and parameters: the same request
  never calls a Space twice.
- Every Space call is written to `usage_log.jsonl`; today's count per Space is shown in the studio
  and on the admin dashboard.

### Errors
- ZeroGPU quota used up: *"The free GPU quota of this account is used up. It refills in H:MM:SS."*
  (never retried).
- Connection problems (timeout, SSL handshake, reset, "Could not fetch config"): the client is
  rebuilt and the call is retried once after 5 seconds.
- Anything else: a short message, with the first 200 characters of the real error.
- If the try-on fails the job fails. If only the video (or voice-over) fails, the job still finishes
  with the try-on and the first frame, plus a yellow notice.

---

## DEMO_MODE (presentation safety net)

Set `DEMO_MODE=true` in `.env` to skip the Spaces entirely. The backend uses a pre-saved image from
`demo_results/` (e.g. `upper_1.png`) and `demo_results/aivideo_1.mp4` for the video.

To test the full pipeline in demo mode against a running backend:
```bash
python scripts/test_pipeline.py
```

---

## Manual testing checklist

Work through the steps in order. Steps 1–5 use **no GPU quota**. Steps 6–8 call the real Spaces, so
run them only a few times (always in **Draft** first).

### 1. Start both servers
Terminal 1:
```bash
cd restylemotion-api
..\.venv\Scripts\python -m uvicorn main:app --port 8000 uvicorn main:app --reload
```
Expected: `Application startup complete.` and `Uvicorn running on http://127.0.0.1:8000`.

Terminal 2:
```bash
cd frontend
npm run dev
```
Expected: `Ready in …`. Restart the backend every time you change `.env`.

### 2. Backend health (no GPU)
Open these in the browser:

| URL | What you should see |
|-----|---------------------|
| http://localhost:8000/api/health | `"status": "running"`, the three Space names, `hf_token_tryon_set: true`, `hf_token_video_set: true` |
| http://localhost:8000/api/health/spaces | all three Spaces `"ok": true`, reason `ok` (takes ~10–60 s the first time; then cached for 60 s) |
| http://localhost:8000/api/scenes | six scenes: road, campus_path, park, city_street, mall_entrance, studio |
| http://localhost:8000/scenes/road.jpg | the road picture |
| http://localhost:8000/api/usage/today | today's Space calls (0 at first) |

If a token shows `false` or a reason says `anonymous quota`, fix `.env` and restart the backend.
If a Space says `failed`, read its `reason` (e.g. the Space is sleeping/building – open it on
huggingface.co once and try again).

### 3. Studio page without generating (no GPU)
Open http://localhost:3000/studio and check:
- [ ] The page is styled (if it is blank/unstyled: stop `npm run dev`, delete `frontend\.next`, start again).
- [ ] **Advertisement** and **Try-on video** tabs switch the left panel.
- [ ] Scene thumbnails load; clicking one changes the **Video prompt** to start with that scene's sentence.
- [ ] Changing direction (toward camera / left to right / right to left) or Woman/Man/Person updates the prompt.
- [ ] **Describe** tab: typing a scene puts your text at the start of the prompt.
- [ ] Edit the prompt by hand → **Reset** becomes active → clicking it restores the built prompt.
- [ ] **Draft** fixes the duration at 3 s (slider disabled); **Final** lets you pick 2–5 s.
- [ ] "Space calls today" is shown under the Generate button.
- [ ] Clicking Generate without photos shows "Please upload both a person photo and a garment photo."

### 4. Admin dashboard (no GPU)
Log in as `admin@restylemotion.com` / `admin123` and open http://localhost:3000/admin:
- [ ] The **Hugging Face Spaces** card shows the three Spaces with ● OK and today's call count.
- [ ] **Check** re-runs the check.

### 5. Full pipeline in demo mode (no GPU)
Put `DEMO_MODE=true` in `restylemotion-api\.env`, restart the backend, then in the studio:
1. Upload any person photo and garment photo, keep **Advertisement**, pick a scene, click **Generate advertisement**.
2. Expected: the steps tick off (Dressing the person → Placing the person in the scene → Creating the
   walking video → Done) within a few seconds, and the try-on / first frame appear.
   The video only appears if `demo_results\aivideo_1.mp4` exists; otherwise a yellow notice says so.
3. `/api/usage/today` must still show **0** calls.

Set `DEMO_MODE=false` and restart the backend before the next step.

### 6. One real advertisement run (uses GPU – Draft)
1. Upload a **full-body, front-facing** person photo (head and feet visible) and a garment photo.
2. Category **Upper body**, garment description e.g. `a white linen shirt`, scene **Road**,
   direction **Toward camera**, **Woman/Man**, **16:9**, **Draft**.
3. Click **Generate advertisement** and watch:
   - [ ] "Removing the backgrounds…", then the Space queue text ("Waiting in the Space queue: position …",
     "The Space is processing on GPU…").
   - [ ] Try-on finishes (≤ 5 min), then the scene step, then the walking video (≤ 10 min).
   - [ ] Result: the video plays, **Download** saves `advertisement.mp4`, the try-on and first frame are shown.
   - [ ] "Space calls today" went up by 2 (IDM-VTON 1, wan22-i2v 1).
4. With a half-body photo you should instead get the red error "Please upload a full-body photo…".

Repeat later with **Lower body** or **Full dress** to check OOTDiffusion.

### 7. Cache check (no extra GPU)
Click **Generate advertisement** again with exactly the same photos and settings.
- [ ] It finishes in seconds with "Using a cached result (no GPU quota used)".
- [ ] "Space calls today" does not change.

Changing anything (photos, description, scene, prompt, Draft/Final) makes a new Space call.

### 8. Voice-over (uses GPU only for the video)
Type an **Ad script** (English or Urdu) and generate (a cached video is fine).
- [ ] A "Adding the voice-over" step appears and the result video has sound.
- [ ] With no internet for edge-tts you get a yellow notice and a silent video instead of an error.

### 9. Error messages (when they happen)
| Situation | What the studio shows |
|-----------|-----------------------|
| GPU quota used up | "The free GPU quota of this account is used up. It refills in H:MM:SS." (red for try-on, yellow for video) |
| Space unreachable twice | "Could not reach the … Space." with the first 200 characters of the error |
| Video step failed | yellow notice; the try-on and first frame are still shown |

### 10. My Results
Logged in as a normal user, open http://localhost:3000/result: each finished run is saved with its
try-on, first frame and video.

---

## Tests

The tests use fake gradio clients only and never contact the real Spaces:
```bash
cd restylemotion-api
..\.venv\Scripts\python -m pytest tests -v
```

---

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | /api/generate | Submit a job (`mode=classic|ad`, `quality=draft|final`, …), returns `{job_id}` |
| GET  | /api/jobs/{job_id} | Poll job status (`stage`, `stage_detail` = Space queue status, `notices`) |
| GET  | /api/health | Config check (Space names, tokens set, demo mode) |
| GET  | /api/health/spaces | Loads each Space client and checks its api_name (no GPU), cached 60 s |
| GET  | /api/usage/today | Space calls today, per Space |
| GET  | /api/scenes | Advertisement scene presets |
| GET  | /api/ad/prompt | Built prompt for scene / direction / subject |
| GET  | /outputs/{file} | Serve result files |

---

## Ad Studio – five-scene advertisements from one sentence

Open http://localhost:3000/ads (logged in). Pick a character (one of **My try-ons**, an uploaded
try-on image, or person + garment photos, which runs the existing try-on first), write one sentence
such as *"A man is walking on the road while watching his phone."*, choose a background
(**Automatic** preset, a **Preset**, or **Upload** your own), then **Preview the 5 scenes** (free)
or **Generate advertisement**.

```
sentence ─► action understanding ─► scene planner ─► 3-layer prompt builder ─► simplifier/validator
              (prompt_engine/)                        shared │ action │ technical  + negative prompt
                                                                   │
reference frame (try-on composed into the background) ─► WanProviderManager ─► 5 clips (clip-level retries)
                                                                   │
                       per-clip checks ─► normalise + crossfade ─► voice-over / music ─► final MP4
```

### Prompt Enhancement Engine (`restylemotion-api/prompt_engine/`)
| Module | Responsibility |
|--------|----------------|
| `action_understanding.py` | main action, ≤1 supporting action, optional follow-up action, objects, location, camera wish; rejects outfit changes; pluggable classifier (`ACTION_MODEL_PATH` → fine-tuned DistilBERT *classifier*, labels only) |
| `scene_planner.py` | five beats (Opening → Development → Detail → Turn → Closing) built only from the described actions |
| `prompt_builder.py` | Layer 1 shared preservation · Layer 2 clip action · Layer 3 technical; negative prompt separately |
| `simplifier.py` | dedupe, contradiction check, 5-second feasibility, appearance and background guards, ≤110 words, story check |
| `background.py` | uploaded background kept as-is (ambient motion only from what the image shows); otherwise one preset for all clips |
| `continuity.py` | shared context: reference frame, character description, seeds, settings, anchor/chain mode |
| `lexicon.py` | every phrase that can reach the video model |

### Clean picture (no ghosting)
- The framing is fixed. Camera moves made the video model invent new surroundings and blend old and new
  (doubled, transparent buildings). Variety comes from framing instead: every clip is cropped (wide, full body,
  knee-up, waist-up) from one reference picture made at twice the size. Prompts never contain the words
  "camera" or "tripod", because the model then paints them into the scene.
- `background_steadiness()` in `ad_media.py` checks that the background stays still and sharp. A bad clip is made
  once more with another seed and the better take is kept (`AD_QUALITY_RETRIES`, default 1, uses GPU quota).
- The person is cut out with rembg (U2-Net), so white clothes and white logos survive.
- 16 fps clips are converted to 24 fps with motion interpolation, scaled with Lanczos, and encoded at CRF 16.

### Moving background (`restylemotion-api/moving_bg.py`)
Choice on the Ads page (default: moving). The video model animates only the person on a plain green or blue
screen (the colour the person does not wear). The screen is then removed and the photo is put behind with a
slow camera movement: falling back while the person walks, or moving closer / sideways while they talk. The
photo itself is never repainted. Clips in which the person sits keep the still background.
A clip in which the person partly fades into the screen is noticed (`person_solid`) and made once more.

### E-mail checks
Login, signup and forgot-password accept only a valid address (`frontend/lib/email.ts`, repeated in
`restylemotion-api/emails.py`). Signup also asks DNS whether the domain can receive mail, refuses registered
addresses, and then sends the code.

### Consistency – what is and is not guaranteed
The configured Space (`ChopperBlu/wan22-i2v`) accepts **one** input image, `prompt`, `negative_prompt`,
`seed`, `steps`, `duration_seconds` and guidance. It has no extra reference images or last-frame input.
ReStyleMotion therefore uses the same reference frame for every clip (**anchor**, default) or the previous
clip's last frame (**chain**, smoother cuts, drift can accumulate). It also uses the same shared
preservation text and negative prompt, a fixed per-job seed and steps, and one provider per job.
**Consistency is encouraged, not guaranteed.** Each clip is checked automatically (playable, length,
movement, and colour similarity of the scene and of the character's box from the reference frame) and
flagged "Check this clip" when it drifts. This is a colour/motion heuristic, not face recognition.
Regenerate any flagged clip individually.

The outfit description is written into every prompt, so it must match the reference image. In
testing, a wrong description ("white shirt" for a black T-shirt) made Wan change the shirt colour.

### Providers (`wan_providers.py`)
Default: one provider from `VIDEO_SPACE` + `HF_TOKEN_VIDEO`. Add more with `WAN_PROVIDERS=primary,backup` and
`WAN_<NAME>_SPACE` / `WAN_<NAME>_TOKEN_ENV` (see `.env.example`). Connection errors, timeouts and Space
errors move a clip to the next provider. A **quota error never moves work to another account** unless
`WAN_FAILOVER_ON_QUOTA=true` (only for separately authorised, e.g. paid, endpoints). If AI video is
unavailable and the user allows it, a **static zoom fallback** is used and labelled "not AI" everywhere.
Status: http://localhost:8000/api/ads/providers (no secrets, no GPU).

### Jobs and files
Each job lives in `restylemotion-api/ad_jobs/{user_id}/{job_id}/` (`job.json`, `inputs/`, `clips/`,
`assembly/`, final MP4). This folder is not under the public `/outputs` mount: media is served only through
signed, expiring URLs, and download needs the owner's `X-User-Id`. Older clip takes are kept. If the
server restarts mid-job, the job is marked *needs attention* and **Resume** continues it. Nothing
restarts automatically, so no GPU quota is spent without the user asking.

### API
| Method | Path | Description |
|--------|------|-------------|
| POST | /api/ads/plan | five scene prompts for a sentence (no generation) |
| POST | /api/ads/generate | create a job → `{job_id, duplicate}` (identical active request returns the same job; max 2 active per user) |
| GET | /api/ads/history | the user's advertisements |
| GET | /api/ads/providers | Wan provider status |
| GET | /api/ads/{id} | details incl. analysis, scene prompts, issues |
| GET | /api/ads/{id}/status | status, stages, clip statuses, real progress |
| POST | /api/ads/{id}/clips/{n}/regenerate | regenerate one clip, then re-assemble |
| POST | /api/ads/{id}/resume | continue failed / interrupted work |
| POST | /api/ads/{id}/assemble | retry the final assembly |
| GET | /api/ads/{id}/download | final MP4 (owner only) |
| GET | /api/ads/{id}/media/{file}?exp&sig | signed media link (supports Range) |

### Tests
`tests/test_prompt_engine.py` (engine) and `tests/test_ad_jobs.py` (API end to end with a fake Wan provider
that writes real MP4s; no Space is called).
