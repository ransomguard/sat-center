#!/bin/bash

if [ ! -d /venv/bin ]; then
	python -m venv /venv
fi
BIN="/venv/bin"

if ! id rg > /dev/null 2>&1; then
	useradd rg
fi
usermod -o -u "${PUID}" rg
groupmod -o -g "${PGID}" rg
chown -R rg:rg /app /venv



cd /app

command="$BIN/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
if [ "$ENV" == "development" ]; then
	command+=" --reload"
fi

su rg -c "$BIN/pip install -Ur /app/requirements.txt"
su rg -c "$command"
