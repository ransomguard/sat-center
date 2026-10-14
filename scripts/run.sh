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
chown -R rg:rg /venv



cd /app

# 프록시(Caddy) 뒤에서 X-Forwarded-For를 신뢰해 실제 클라이언트 IP를 사용/로깅.
# 이 컨테이너는 proxy 네트워크로만 접근 가능(호스트 포트 미개방)하므로 '*' 신뢰가 안전.
# 필요 시 '*' 대신 프록시 서브넷(예: 172.18.0.0/16)으로 좁힐 수 있음.
command="$BIN/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=*"
if [ "$ENV" == "development" ]; then
	command+=" --reload"
fi

su rg -c "$BIN/pip install -Ur /app/requirements.txt"
su rg -c "$command"
