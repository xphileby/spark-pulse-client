#!/bin/bash
# deploy.sh <ssh-host> : copy the files to the machine that serves the page and restart it there.
# The page is one container; its kept clips and pictures live in a Docker volume and are not touched.
set -e
HOST=${1:?usage: ./deploy.sh <ssh-host>}; DIR=spark-pulse-client
cd "$(dirname "$0")"
DEMO=1 python3 server.py >/dev/null            # the server's self-check, before anything is copied
[ -f .env ] || { echo "no .env: copy .env.example to .env and set your addresses"; exit 1; }
ssh "$HOST" "mkdir -p ~/$DIR"
scp -q server.py index.html compose.yaml .env "$HOST:$DIR/"
ssh "$HOST" "cd ~/$DIR && docker compose up -d --force-recreate 2>&1 | tail -1 && sleep 3 && curl -s -o /dev/null -w 'page: %{http_code}\n' http://127.0.0.1:8090/"
