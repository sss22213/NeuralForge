#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
docker compose up --build -d --wait --wait-timeout 90 web
if ! docker compose up -d scanner; then
  echo "ClamAV 啟動失敗，檔案將等待掃描。請在網站查看服務狀態。" >&2
fi
docker compose ps web --format '{{range .Publishers}}{{if eq .TargetPort 8090}}NeuralForge  http://{{.URL}}:{{.PublishedPort}}  {{end}}{{end}}'
