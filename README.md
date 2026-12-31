# ReStyleMotion: AI-Powered Character Re-Styling and Animation System

ReStyleMotion is a web application that turns a photo of a person, a photo of a garment and one English sentence into a short video advertisement. It dresses the person in the garment, plans five connected scenes from the sentence, animates each scene, and joins the clips into one video with an optional English or Urdu voice-over.

**Final Year Project**, BSc Software Engineering, COMSATS University Islamabad, Abbottabad Campus

![ReStyleMotion home page](screenshots/light/01-home.png)

## Contents

- [Problem and objectives](#problem-and-objectives)
- [Features](#features)
- [What we built and what we reused](#what-we-built-and-what-we-reused)
- [Architecture](#architecture)
- [How it works](#how-it-works)
- [Technology stack](#technology-stack)
- [Installation](#installation)
- [Usage](#usage)
- [API overview](#api-overview)
- [Testing and results](#testing-and-results)
- [Limitations](#limitations)
- [Future work](#future-work)
- [Project structure](#project-structure)
- [Team](#team)
- [References and acknowledgements](#references-and-acknowledgements)

## Problem and objectives

Making a fashion advertisement normally needs a model, a camera and an editor, which small sellers and content creators often cannot afford. Existing AI tools usually cover one step only: virtual try-on, video generation or voice. Users have to move files between several tools and write detailed prompts themselves.

The project aims to:

1. Combine try-on, scene creation, animation, voice and editing in one web application.
2. Let a user describe an advertisement in one plain sentence, without prompt-writing skills.
3. Keep the person and clothing as consistent as possible across several clips.
4. Run on an ordinary laptop by using remote GPUs for the heavy models.
5. Handle slow or unavailable AI services without losing finished work.

## Features

| Feature | Description |
|---|---|
| Virtual try-on | IDM-VTON for upper-body garments; OOTDiffusion for lower-body garments and dresses |
| Studio | One try-on followed by one 2–5 second video |
| Ad Studio | One sentence becomes five planned scenes and one joined advertisement |
| Backgrounds | Built-in presets, uploaded photos, one photo per clip, or an image generated from text |
| Moving background | The person is animated on a plain screen and the original photo moves behind them, so the photo is not repainted by the video model |
| Clip checks | Each clip is checked for length, movement, colour drift and background steadiness; an unsteady clip can be remade automatically |
| Voice and music | English or Urdu voice-over, with optional background music |
| Lip-sync | Optional; only clips in which the voice is heard are sent to a remote LatentSync server |
| Job control | Live progress, resume after a failure, and regeneration of a single clip |
| Accounts | Sign-up with an emailed code, password reset, profile, saved results and an admin panel |

| Dashboard | Studio |
|---|---|
| ![User dashboard](screenshots/light/06-dashboard.png) | ![Try-on studio](screenshots/light/07-studio.png) |

## What we built and what we reused

**We did not train any of the AI models.** They are pre-trained models made by other research groups, which we use for inference.

Our own work is the system around them:

- **Prompt engine:** rule-based code that reads the sentence, plans five scenes and writes a checked prompt for each.
- **Job pipeline:** background jobs with progress, caching, retries, resume and single-clip regeneration.
- **Scene composition and moving background:** placing the person in a scene and keeping the real photo unchanged.
- **Automatic clip checks** based on motion, colour and sharpness.
- **Selective lip-sync** with a fallback to the original clip when the server is unavailable.
- **The full web application**, both frontend and backend.

## Architecture

```mermaid
flowchart TB
    U[Browser] --> F["Next.js frontend<br/>port 3000"]
    F -->|verification codes| G[Gmail SMTP]
    U -->|REST| B["FastAPI backend<br/>port 8000"]
    B --> P[Prompt engine]
    B --> L["Local processing<br/>rembg, OpenCV, FFmpeg"]
    B --> S[("JSON files and<br/>job folders")]
    B --> H["Hugging Face Spaces<br/>IDM-VTON, OOTDiffusion,<br/>Wan 2.2, FLUX.1-schnell"]
    B --> T[Microsoft Edge TTS]
    B -->|ngrok| C["LatentSync 1.5<br/>Google Colab GPU"]
```

The backend sits between the browser and the AI services, so the service tokens never reach the browser. More design diagrams, including use case, sequence, activity and deployment diagrams, are in [report_diagrams/](report_diagrams/). The detailed version of this one is [Figure 3-1](report_diagrams/Figure_3-1_System_Architecture.png).

## How it works

An advertisement in Ad Studio goes through these stages:

1. **Understand:** the prompt engine finds the actions, their order and the place in the sentence.
2. **Plan:** it writes five scenes, each with its own action and framing.
3. **Dress:** the garment is placed on the person, unless a finished try-on image was supplied.
4. **Compose:** the person is cut out and placed in the background to make the starting frames.
5. **Animate:** Wan 2.2 turns each starting frame into a 3-second (Draft) or 5-second (Final) clip.
6. **Check:** each clip is tested, and an unsteady one can be made again.
7. **Lip-sync (optional):** clips with speech are sent to LatentSync.
8. **Assemble:** FFmpeg brings the clips to the same size and 24 fps, joins them with crossfades and mixes in voice and music.

Five 5-second clips with 0.5-second crossfades give a video of about 23 seconds.

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | Next.js 14, React 18, TypeScript, Tailwind CSS, Framer Motion, Nodemailer |
| Backend | Python 3.12, FastAPI, Uvicorn, Gradio Client, HTTPX |
| Image and video | rembg (U²-Net), OpenCV, Pillow, NumPy, FFmpeg |
| AI models | IDM-VTON, OOTDiffusion, Wan 2.2 image-to-video, FLUX.1-schnell, LatentSync 1.5 |
| Speech | edge-tts (Microsoft Edge online voices) |
| Storage | JSON files and folders |
| Testing | pytest |

## Installation

### Requirements

- Python 3.12 and Node.js (developed with Node 22)
- A [Hugging Face](https://huggingface.co/settings/tokens) account and access token
- A Gmail account with an [App Password](https://support.google.com/accounts/answer/185833), for sign-up and password-reset emails
- Optional: a LatentSync API running on a GPU, for lip-sync. The server notebook is not part of this repository.

The start script is for Windows. The commands below use PowerShell; on Linux or macOS, activate the environment with `source .venv/bin/activate` and use `cp` instead of `Copy-Item`.

### 1. Clone and configure

```powershell
git clone https://github.com/UmarMustafa91230/restylemotion.git
cd restylemotion
Copy-Item restylemotion-api/.env.example restylemotion-api/.env
```

Edit `restylemotion-api/.env`:

| Variable | Needed | Purpose |
|---|---|---|
| `HF_TOKEN_TRYON` | Yes | Token used for the try-on models |
| `HF_TOKEN_VIDEO_1` | Yes | Token used for Wan 2.2 |
| `HF_TOKEN_VIDEO_2` to `_5` | No | Further authorised accounts, so clips can run in parallel. Leave blank if unused |
| `LATENTSYNC_ENABLED` | No | Set to `false` if you have no lip-sync server |
| `LATENTSYNC_API_URL`, `LATENTSYNC_API_KEY` | For lip-sync | Address and key of the lip-sync server |
| `DEMO_MODE` | No | `true` runs the application without calling the Hugging Face models |

Replace or clear every placeholder value, because placeholder tokens are treated as real ones. All options are explained in [.env.example](restylemotion-api/.env.example).

Create `frontend/.env.local`:

```ini
NEXT_PUBLIC_API_URL=http://localhost:8000
GMAIL_USER=your-address@gmail.com
GMAIL_PASS=your-app-password
```

Never commit either file.

### 2. Start the application

**Windows:** run `start.bat`. On first use it creates the Python environment and installs all packages. It then starts both servers and opens the browser. Use `stop.bat` to stop them.

**Manually**, in two terminals opened in the project folder:

```powershell
# Terminal 1: backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r restylemotion-api/requirements.txt
cd restylemotion-api
uvicorn main:app --port 8000
```

```powershell
# Terminal 2: frontend
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>. To check the configuration, open <http://localhost:8000/api/health>.

## Usage

1. Sign up with a real email address and enter the code you receive.
2. Open **Ad Studio** and choose a saved try-on, a try-on image, or a person photo and a garment photo.
3. Write one sentence, for example: *"A man is walking on the road while watching his phone."*
4. Choose a background and, if you want, add a voice-over script.
5. Select **Preview the 5 scenes** to see the plan without using GPU time, or **Generate advertisement**.

For the best results, use a well-lit, front-facing photo of one person, visible from head to shoes. Describe the garment's real colour: a wrong description can change the clothing in the video. Start with **Draft**, which is faster and uses less GPU quota.

More example prompts and scripts are in [TEST_DATA.md](test_data/TEST_DATA.md).

## API overview

FastAPI provides interactive documentation at <http://localhost:8000/docs> while the backend is running. The main endpoints are:

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/generate` | Start a Studio job |
| GET | `/api/jobs/{job_id}` | Status of a Studio job |
| POST | `/api/ads/plan` | Preview five scenes without generating video |
| POST | `/api/ads/generate` | Start an advertisement |
| GET | `/api/ads/{job_id}/status` | Progress of an advertisement |
| POST | `/api/ads/{job_id}/clips/{n}/regenerate` | Remake one clip and rebuild the video |
| POST | `/api/ads/{job_id}/resume` | Continue a failed or interrupted job |
| GET | `/api/ads/{job_id}/download` | Download the finished video |
| GET | `/api/results` | A user's saved Studio results |
| GET | `/api/health/spaces` | Availability of the AI models |

## Testing and results

The backend has 231 automated tests covering the prompt engine, model clients, job pipeline, clip checks, lip-sync client and accounts. The AI services are replaced with fakes, so the tests need no GPU or tokens. They check the system's logic, not the visual quality of generated media.

```powershell
pip install pytest
cd restylemotion-api
python -m pytest tests -v
```

### Results from real use

These figures come from the application's own logs, October to December 2026:

| Measurement | Result |
|---|---|
| Advertisements started in Ad Studio | 13: 11 completed, 2 failed |
| Time to complete an advertisement, without lip-sync | 5.9 minutes on average (4.6–7.3) |
| One IDM-VTON try-on | 47 seconds on average (10 successful calls) |
| One Wan 2.2 clip | 82 seconds on average (94 successful calls) |

The averages count successful calls only. The free services were not always available: 16 IDM-VTON calls and 43 Wan 2.2 calls failed in the same period.

### What has not been fully tested

- **OOTDiffusion** (lower-body garments and dresses) is implemented and covered by automated tests, but has not been run against the live model.
- **Lip-sync** has completed one full five-clip run, started from a script rather than from the website.
- **Visual quality** has not been measured with a standard metric or a user study.

## Limitations

- **Consistency:** the video model accepts one input image, so the face or clothing can change slightly between clips.
- **External services:** generation depends on free, shared GPUs with daily limits. Lip-sync also needs a separate GPU session to be running.
- **Input:** each photo should show one person, and complex actions may not be followed accurately.
- **Scale:** data is stored in local files, which suits one computer and a few users.
- **Admin panel:** the Jobs Monitor page shows sample data and is not connected to real jobs.

### Security

This is a local prototype and **must not be hosted publicly in its current form**:

- The admin account uses a fixed demo password that is visible in the source code.
- The user-management and password-change endpoints do not check who is calling them.
- Users are identified by a request header rather than a signed session.
- Passwords are stored as unsalted SHA-256 hashes.

## Future work

- Add signed sessions, server-side role checks and salted password hashing (bcrypt or Argon2).
- Move storage to a database such as PostgreSQL, and connect the Jobs Monitor to real jobs.
- Use dedicated GPU hosting, including a permanent lip-sync server.
- Improve identity consistency with a model that accepts reference images.
- Evaluate output with image, video and lip-sync metrics and a user study.

## Project structure

```text
restylemotion/
├── frontend/                 Next.js application
│   ├── app/                  Pages and email-code routes
│   ├── components/           Shared interface components
│   ├── context/              Login and theme state
│   └── lib/                  API client and email helpers
├── restylemotion-api/        FastAPI backend
│   ├── routes/               API endpoints
│   ├── prompt_engine/        Sentence understanding and scene planning
│   ├── scene_presets/        Built-in backgrounds
│   ├── tests/                Automated tests
│   ├── hf_spaces.py          Hugging Face model clients
│   ├── wan_providers.py      Wan 2.2 provider management
│   ├── ad_jobs.py            Advertisement pipeline
│   ├── moving_bg.py          Moving background
│   ├── ad_media.py           Clip checks and video assembly
│   ├── tts.py                Voice-over
│   └── latentsync_client.py  Lip-sync client
├── report_diagrams/          Design diagrams
├── screenshots/              Interface screenshots
├── scripts/                  Start, stop and evaluation scripts
└── test_data/                Example prompts and expected results
```

`kaggle_client.py`, `kaggle_tryon.py` and `ai_video.py` belong to an earlier version and are not used by the current pipeline.

## Team

This is a three-student project supervised by **Hifza Ali**. The table shows the division of work **planned in the project proposal**. The design changed during development, so it is not a record of who wrote each file.

| Member | Planned responsibilities |
|---|---|
| **Umar Mustafa** | User authentication; media upload and storage; AI pipeline orchestration and task queue; database and API management |
| **Khizar Ali** | Prompt understanding and scene classification; outfit matching and style transfer; image segmentation and compositing |
| **Mashood Azam** | Dashboard and project management; background generation; animation synthesis; video rendering and post-processing |

The code was added to Git after development, so the commit history does not show the development timeline or individual contributions.

## References and acknowledgements

We thank the authors of the models and tools this project depends on. Each has its own licence and terms of use.

| Model | Source |
|---|---|
| IDM-VTON | [Paper](https://arxiv.org/abs/2403.05139) · [Space](https://huggingface.co/spaces/yisol/IDM-VTON) |
| OOTDiffusion | [Paper](https://arxiv.org/abs/2403.01779) · [Space](https://huggingface.co/spaces/levihsu/OOTDiffusion) |
| Wan | [Paper](https://arxiv.org/abs/2503.20314) · [Model](https://huggingface.co/Wan-AI/Wan2.2-I2V-A14B) · [Space](https://huggingface.co/spaces/ChopperBlu/wan22-i2v) |
| FLUX.1-schnell | [Model](https://huggingface.co/black-forest-labs/FLUX.1-schnell) |
| LatentSync | [Paper](https://arxiv.org/abs/2412.09262) · [Code](https://github.com/bytedance/LatentSync) |
| U²-Net | [Paper](https://arxiv.org/abs/2005.09007) |

We also use [rembg](https://github.com/danielgatis/rembg), [edge-tts](https://github.com/rany2/edge-tts), [FFmpeg](https://ffmpeg.org/), [FastAPI](https://fastapi.tiangolo.com/) and [Next.js](https://nextjs.org/).
