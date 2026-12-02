#!/usr/bin/env bash
# Обновление: подтянуть код с GitHub и перезапустить бота
set -euo pipefail
cd /opt/aigirl
sudo -u aigirl git pull --ff-only
sudo -u aigirl venv/bin/pip install -q -r requirements.txt
systemctl restart aigirl
echo "Обновлено ✅"
