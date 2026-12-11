# Spark Pulse Client

A one-page web client for a GPU cluster run by [Spark Pulse](https://github.com/kharkevich-engineering-lab/spark-pulse).
It asks Spark Pulse what is running, shows the right form for it (chat, pictures, video,
speech, transcription, music or decisions), and lets you start another
model from a list of what the cluster can actually run, without opening the Spark Pulse console.

It was built for a pair of NVIDIA DGX Spark (GB10) machines, but nothing in it is specific to that hardware: it talks to
Spark Pulse's REST API and to the OpenAI-compatible API of whatever engine a run starts.

- One HTML file and one Python file. No build step, no dependencies beyond the Python standard library, no web fonts,
  no calls to the internet: it works on an isolated network.
- Runs as a single small container next to Spark Pulse, or as `python3 server.py` anywhere that can reach the cluster.

## What it does

### Follows what is running

The strip under the title shows every run Spark Pulse reports, one plate per run, with a lamp:

| Lamp | Meaning |
|---|---|
| green | the run is serving |
| pulsing amber | it is pulling its image, starting, or waiting for readiness |
| red | it failed |

Each plate names the run, what it serves and the nodes it occupies. Pick one, and the first tab becomes the form for
its kind: **Chat**, **Pictures**, **Video**, **Speech**, **Transcription**, **Music** or **Decision**.

**Stop** on a plate stops that run. The first click only arms it, and names any clip still being made on it, which
would be lost; the second click stops it. With runs on different nodes at the same time (say, a chat model on one
node and a picture model on the other) there is a plate for each, and you switch between them. The strip is read again
every ten seconds, so a model started or stopped elsewhere shows up by itself.

### Chat

- Streamed answers through `/v1/chat/completions`.
- A model's thinking (`reasoning_content`) is folded under **Thinking**, apart from the answer.
- Under each answer: tokens, total time, time to the first token, tokens per second, prompt size.
- System prompt, maximum tokens, **Thinking off** (sends `chat_template_kwargs: {enable_thinking: false}`), and a
  picture attached to the message for models that read images.
- **Stop** ends an answer in the middle; **Clear** starts a new conversation. Enter sends, Shift+Enter makes a new line.

### Pictures

- Text to picture through `/v1/images/generations`; editing a picture you upload through `/v1/images/edits`.
- Size, steps, guidance and seed; empty fields are left to the server, except the seed, which is new for every picture
  (both engines tested here repeat the same picture when no seed is sent).
- Several pictures in a row, each with its own time and seed shown under it.

### Video

- Text to video and picture to video through the OpenAI-style asynchronous API: `POST /v1/videos` creates a job, the
  page polls `GET /v1/videos/{id}`, then fetches `/v1/videos/{id}/content`.
- **Jobs survive closing the tab.** They are listed in the browser; open the page again and finished clips are there.
- **Measured settings per model.** For models it knows, the form is filled with settings that were measured on a GB10
  and says how long a clip took (see the table below). Every field can be changed.
- **Progress.** A clip takes from a minute to half an hour, so the page shows how far it is:
  - the percentage the server reports, where it reports one (SGLang Diffusion does);
  - otherwise the step counter from the engine's own log, read through Spark Pulse (vLLM-Omni reports 0 in its API but
    logs every step); this works while one clip is being made at a time, which is how these engines work anyway;
  - otherwise a bar that follows the expected time, and says so.
- **Stage in words:** preparing, step 12 of 40, assembling the clip (the part after the last step, which took about two
  minutes on the larger models and does not move any percentage), waiting for its turn.

Measured settings shipped with the page:

| Model | Settings it fills in | Measured |
|---|---|---|
| LTX-2.5 | 1280x704, 5 seconds | about 70 s with sound; 10 s of video in about 160 s |
| Wan 2.2 TI2V-5B | 1280x704, 3 seconds, 20 steps | about 3 minutes (6 to 7 at the full 50 steps) |
| Wan 2.2 T2V/I2V-A14B on SGLang Diffusion | 832x480, 81 frames at 16 per second, 40 steps | about 29 minutes |
| Wan 2.2 T2V-A14B on vLLM-Omni | 832x480, 5 seconds, 40 steps | about 51 minutes (vLLM-Omni makes 24 frames a second) |

### Speech

- `POST /v1/audio/speech` with `response_format: wav`; the WAV comes back whole and plays in the page.
- **Voice:** the list comes from the server's `GET /v1/audio/voices` (Qwen3-TTS CustomVoice names its speakers).
  **How to say it** goes as `instructions`; **Language** as the language's English name, as Qwen3-TTS reads it.
- **Copy a voice:** give a recording of 3 to 10 seconds and the words said in it; they go as `ref_audio` (a data URL)
  and `ref_text`. A model that only copies voices (Qwen3-TTS Base) is recognised by its name, its voice list is turned
  off and the request carries `task_type: Base`.

### Transcription

- A file, or a recording made in the page (`MediaRecorder`). Browsers allow the microphone only on HTTPS or on
  localhost, so on a plain `http://` address the **Record** button is off and a file is the way.
- `POST /v1/audio/transcriptions` (multipart: `model`, `file`, `language`).
- **Who said what** (shown for Nemotron 3.5 Transcribe): the recording goes to `/v1/chat/completions` as an
  `audio_url` with the model card's prompt for speaker tags, and `<spk:N>` tags come back as lines
  "Speaker 1: …", "Speaker 2: …".
- The text is kept as a `.txt` beside the other results.

### Music

- **MiniMax Music 3 on vLLM-Omni:** one long request to `/v1/audio/speech`: the lyrics as `input`, the description as
  `instructions`, the length as `max_new_tokens` at 25 a second. An empty lyrics field asks for an instrumental.
- **ACE-Step 1.5 on its own engine:** a song is a job. `POST /release_task` (description, lyrics or
  `[Instrumental]`, language sung, length, 8 steps, WAV), then `POST /query_result` every 3 seconds until it is done,
  then the file it names. The first song also loads its models, about 80 seconds more.
- Neither reports progress, so the bar follows the expected time.

### Decision

A System 1 model answers small typed questions about one state with probabilities, without generating text.

- One request to `POST /v1/systemone` with Jev's body: `state` (text, or JSON when the field starts with `{` or `[`)
  and `questions`, each `choice` (options, separated by commas), `yes / no` (`noul`: the probability that a claim is
  true) or `score` (levels written low to high).
- Each answer is drawn as bars with the percentage; the most likely option is marked. The time of the whole request is
  shown, since asking several questions at once is the point of these models.
- **Laya:** a checkpoint can be chosen (`english`, `multilingual`, `typed-decisions`, or by language). Write a yes / no
  question as a claim ("The review is positive."); asked as a question it answers no to everything. Its server applies
  its authors' calibration.
- **Clef-Flash on SGLang:** calibrated as it is; no checkpoint to choose.
- The questions and answers are kept as text with the other results.

### Kept results

An engine keeps its clips only while it runs; replace the model and they are gone. So the server keeps every finished
clip, picture, recording and transcript in a folder of its own (a Docker volume in the container setup), with what made it: model, settings,
prompt, time taken. They are listed under **Kept results**, playable after the model that made them is long
gone, with **Save** and **Delete** (two clicks). The oldest are removed past a limit you set (400 files or 10 GiB by
default).

### Models tab: start another model

A table of Spark Pulse's recipes that can run on this cluster, filtered by kind and searchable. A click on a column's
title sorts by it (again for the other way, a third time for Spark Pulse's order). **Disk size** is what a run downloads
(the model's weight files, plus a draft model or vision projector the recipe names), as Spark Pulse reads it off the
Hugging Face file list; a Spark Pulse that does not report it shows "—". Each row also says where it would run:

- **Whole cluster** for a recipe that needs two or more nodes.
- **A node to choose** for a one-node recipe, offering only the nodes that hold its weights.
- **Greyed out with the reason** when it cannot start: its weights are on no node, or (for a recipe that takes the
  whole cluster) missing on one of them. Spark Pulse versions before node-held models (2.9 and older) also refuse
  weights that are not on the node Spark Pulse itself runs on; this client assumes a newer one.

Where the weights are is asked of Spark Pulse (`/api/models/{id}/presence`), not guessed.

**Start** stops what holds the chosen nodes first. Since each node serves one model on its port, the first click only
changes the button to *Stop (that run) and start*; the second does it. The page then waits for the stop, starts the
recipe, shows its progress, and switches to it when it is serving.

### Cluster tab

What the cluster's machines are doing, as Spark Pulse's agents report it (`/api/memory`, the same reading its own node
page shows), one column per node:

- charts over the last 5 minutes, 15 minutes or hour: GPU busy (%), memory used (on a GB10 the CPU and GPU share one
  memory, so this is the one figure that counts), GPU power and GPU temperature, the same scale on every node;
- hover a chart for the value at that moment;
- disk used and free, load average, and a table of the processes using a GPU with the run each belongs to.

Spark Pulse keeps no history of these figures, so this client's server reads them every 5 seconds and keeps the last
hour in memory; the charts are full as soon as the tab is opened, and start again after the server restarts. A node
that cannot be read leaves a gap, not a zero.

### Settings tab

Spark Pulse's address (also where telemetry is read), the nodes whose model API the page may reach, the port models are started on, and the limits on
kept media. Saved on the server and used at once, without a restart, for everyone who opens the page. **Back to
defaults** returns to the values in `.env`.

## Install

You need Docker with Compose, or Python 3.10 or newer, on a machine that can reach Spark Pulse and the nodes.

```bash
git clone https://github.com/xphileby/spark-pulse-client.git
cd spark-pulse-client
cp .env.example .env        # then set PULSE and NODES to your cluster
docker compose up -d        # the page is on http://<this machine>:8090/
```

Without Docker:

```bash
cp .env.example .env
set -a; . ./.env; set +a
KEEP=./kept python3 server.py
```

To put it on another machine over SSH: `./deploy.sh <ssh-host>`. It runs the server's self-check, copies the files
(with your `.env`) to `~/spark-pulse-client` there, and restarts the container. Kept media lives in a Docker volume and
is not touched.

### Settings

| Variable | Default | What it is |
|---|---|---|
| `PULSE` | `http://127.0.0.1:8100` | Spark Pulse's address |
| `NODES` | `127.0.0.1` | addresses of the nodes whose model API the page may reach, comma-separated |
| `MODEL_PORT` | `8000` | the port a model is started on from the Models tab |
| `KEEP_FILES` | `400` | kept media: the oldest go past this many files |
| `KEEP_GB` | `10` | ... or past this many GiB |
| `PORT` | `8090` | the page's own port, read at start only |
| `KEEP` | `/data` | where kept media and saved settings are stored |

The first five can be changed on the Settings tab; what is saved there wins over `.env` until **Back to defaults**.

## Security

There is no sign-in. Anyone who can open the page can chat with the models, start and stop runs on the cluster, delete
kept media and change the settings. Spark Pulse itself has no sign-in either unless you turned its authentication on.
Keep it on a network you trust, or put it behind a reverse proxy that asks for a password.

What the server lets through is deliberately narrow:

- to Spark Pulse: reading runs, recipes, nodes, run logs and where a model's weights are; starting a recipe; stopping
  one run. Nothing else in its API (settings, downloads, deleting models) is reachable through the page;
- to the nodes: only `/v1/...` on the nodes listed in the settings, plus ACE-Step's two job calls, `/release_task`
  and `/query_result`;
- kept media names are checked against a strict pattern, so a request cannot reach outside the folder.

## Compatibility

| Needs | Tested with |
|---|---|
| Spark Pulse with `serves` on recipes and runs | Spark Pulse 2.8 with the image and video kinds; speech, transcription, music and decision need its `next` branch |
| Chat: an OpenAI-compatible `/v1/chat/completions` with streaming | vLLM, TensorFold |
| Pictures: `/v1/images/generations` and `/v1/images/edits` | SGLang Diffusion 1.0.0, vLLM-Omni 0.34.0 |
| Video: `/v1/videos` jobs | SGLang Diffusion 1.0.0, vLLM-Omni 0.34.0 |
| Speech: `/v1/audio/speech`, `/v1/audio/voices` | vLLM-Omni 0.34.0 (Qwen3-TTS, VoxCPM2) |
| Transcription: `/v1/audio/transcriptions`; speaker tags through `/v1/chat/completions` | vLLM (Whisper, Qwen3-ASR, Nemotron 3.5 Transcribe) |
| Music: `/v1/audio/speech` on vLLM-Omni; jobs on ACE-Step's API server | vLLM-Omni 0.34.0 (MiniMax Music 3), ACE-Step 1.5 |
| Decision: `/v1/systemone` (Jev's body) | SGLang 1.0.0 (Clef-Flash), Laya 0.6.0 |
| Browser | current Chrome and Edge; the page uses no framework |

## How it is built

| File | What it is |
|---|---|
| `index.html` | the whole page: markup, style and script, no build step |
| `server.py` | serves the page, passes requests through to Spark Pulse and the nodes (so the browser needs no CORS), keeps media, stores settings; Python standard library only |
| `compose.yaml` | runs `server.py` in `python:3.13-alpine` with a volume for kept media |
| `.env.example` | the settings to copy to `.env` |
| `deploy.sh` | copies the files to a machine over SSH and restarts the container |
| `DESIGN.md` | how the page looks and why |

Replies are streamed through as they arrive, so a chat answer appears word by word and a clip of hundreds of megabytes
is never held whole in the server's memory on the way to the browser.

`DEMO=1 python3 server.py` runs the server's self-check: what it passes through and what it refuses, the settings
validation, and the pruning of kept media.

## Design

The page is meant to look like the front panel of a bench instrument rather than a website: brass and dark green taken
from the machine itself, a condensed DIN-style face for names and figures, and colour and motion spent in one place only,
the strip of running models. The rules are written down in [DESIGN.md](DESIGN.md); a change to the look starts there.
It follows the system's light or dark setting.

## Licence

MIT, the same as Spark Pulse: see [LICENSE](LICENSE). Not affiliated with NVIDIA; NVIDIA and DGX are trademarks of
NVIDIA Corporation.
