# Spark Pulse Client

One page for trying whatever a DGX Spark cluster run by [Spark Pulse](https://github.com/kharkevich-engineering-lab/spark-pulse)
is serving: chat, pictures or video. It asks Spark Pulse what is running and shows the form for that kind; with several
runs on different nodes it offers a button for each.

Deployed at `http://192.168.200.217:8090/` (the `claude-ops` VM). No sign-in: anyone on the network can use it and
delete what it keeps.

## What it does

- **Chat:** streamed answers, thinking folded away, tokens and speed under each answer, optional system prompt, picture and "thinking off".
- **Pictures:** `/v1/images/generations` and `/v1/images/edits`; size, steps, guidance, seed, several in a row.
- **Video:** `/v1/videos` jobs (create, poll, fetch) with a list that survives closing the tab, settings measured per model,
  and progress: the server's own percentage where it reports one (SGLang Diffusion), otherwise the step counter in the
  engine's log read through Spark Pulse (vLLM-Omni), with the stage in words.
- **Kept media:** finished clips and pictures are stored by the server (an engine forgets its clips when another model
  replaces it); at most 400 files or 10 GiB, oldest pruned.

## Files

| File | What it is |
|---|---|
| `index.html` | the whole page: markup, style and script, no build step |
| `server.py` | Python standard library only: serves the page, passes requests to the nodes and to Spark Pulse (read-only), stores kept media |
| `compose.yaml` | runs `server.py` in `python:3.13-alpine` on port 8090 with a volume for kept media |
| `deploy.sh` | copies the three files to the serving machine and restarts the container |

`server.py` passes through only `GET /pulse/deployments…` (to Spark Pulse's `/api/deployments…`) and
`/node/<host>/<port>/v1/…` for hosts listed in `NODES`. Settings are environment variables in `compose.yaml`:
`PULSE`, `NODES`, `PORT`, `KEEP`.

## Work on it

```bash
DEMO=1 python3 server.py        # the server's self-check
./deploy.sh                     # to claude-ops (or: ./deploy.sh <ssh-host>)
```

To run it locally: `KEEP=/tmp/kept python3 server.py`, then open `http://localhost:8090/`.

The video presets in `index.html` (`PRESETS`) are measurements from one GB10 node; a model without one gets empty fields.
