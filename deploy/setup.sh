#!/usr/bin/env bash
# Первичная установка на VPS (Ubuntu/Debian). Запуск от root:
#   bash setup.sh https://github.com/GramLtd/AiGirl.git
set -euo pipefail
REPO="${1:?Укажи адрес репозитория}"
DIR=/opt/aigirl

apt-get update
apt-get install -y git python3 python3-venv ffmpeg

id aigirl &>/dev/null || useradd --system --create-home --shell /bin/bash aigirl

if [ ! -d "$DIR/.git" ]; then
  git clone "$REPO" "$DIR"
fi
chown -R aigirl:aigirl "$DIR"

sudo -u aigirl python3 -m venv "$DIR/venv"
sudo -u aigirl "$DIR/venv/bin/pip" install -r "$DIR/requirements.txt"

if [ ! -f "$DIR/.env" ]; then
  cp "$DIR/.env.example" "$DIR/.env"
  chown aigirl:aigirl "$DIR/.env"; chmod 600 "$DIR/.env"
  echo ">>> Заполни $DIR/.env (nano $DIR/.env), потом: systemctl restart aigirl"
fi

cp "$DIR/deploy/aigirl.service" /etc/systemd/system/aigirl.service
systemctl daemon-reload
systemctl enable --now aigirl
echo ">>> Готово. Логи: journalctl -u aigirl -f"
