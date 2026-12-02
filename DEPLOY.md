# Установка на VPS через GitHub

Нужен VPS на Ubuntu 22.04/24.04 (хватит 1 ГБ RAM) и аккаунт GitHub.

## 1. Залить проект в GitHub (на своём компьютере)
Создай на github.com **приватный** репозиторий `ai-girlfriend-bot` (без README), затем в папке проекта:
```bash
git init
git add .
git commit -m "AI girlfriend bot"
git branch -M main
git remote add origin git@github.com:GramLtd/AiGirl.git
git push -u origin main
```
`.env` с ключами в GitHub **не попадёт** — он в `.gitignore`.

## 2. Дать серверу доступ к приватному репо
На сервере (`ssh root@IP_СЕРВЕРА`):
```bash
ssh-keygen -t ed25519 -f ~/.ssh/github -N ""
cat ~/.ssh/github.pub
printf "Host github.com\n  IdentityFile ~/.ssh/github\n" >> ~/.ssh/config
```
Скопируй выведенный ключ → GitHub → репозиторий → **Settings → Deploy keys → Add deploy key** (галочку записи не ставь).

## 3. Установить бота
```bash
apt-get install -y git
git clone git@github.com:GramLtd/AiGirl.git /tmp/bot
bash /tmp/bot/deploy/setup.sh git@github.com:GramLtd/AiGirl.git
```
Скрипт ставит Python и ffmpeg, создаёт пользователя `aigirl`, кладёт бота в `/opt/aigirl` и запускает как службу (сам поднимется после перезагрузки или падения).

Чтобы `aigirl` мог делать `git pull`, отдай ему тот же ключ:
```bash
mkdir -p /home/aigirl/.ssh && cp ~/.ssh/github ~/.ssh/config /home/aigirl/.ssh/
ssh-keyscan github.com >> /home/aigirl/.ssh/known_hosts
chown -R aigirl:aigirl /home/aigirl/.ssh && chmod 600 /home/aigirl/.ssh/*
```

## 4. Вписать ключи
```bash
nano /opt/aigirl/.env        # TELEGRAM_TOKEN, AI_API_KEY и т.д.
systemctl restart aigirl
journalctl -u aigirl -f      # логи, выход — Ctrl+C
```
Напиши боту `/start` — должен ответить.

## 5. Автообновление при push (по желанию)
1. На сервере создай ключ для GitHub Actions:
   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/actions -N ""
   cat ~/.ssh/actions.pub >> ~/.ssh/authorized_keys
   cat ~/.ssh/actions      # это приватный ключ — скопируй целиком
   ```
2. GitHub → репозиторий → **Settings → Secrets and variables → Actions → New secret**:
   - `VPS_HOST` — IP сервера
   - `VPS_USER` — `root`
   - `VPS_SSH_KEY` — приватный ключ из шага 1
3. Готово: каждый `git push` → бот на сервере обновится и перезапустится
   (прогресс во вкладке **Actions**). Вручную обновить: `bash /opt/aigirl/deploy/update.sh`.

## Полезное
- Остановить / запустить: `systemctl stop aigirl` / `systemctl start aigirl`
- Свои фото: положи в `/opt/aigirl/photos/` (или закоммить папку `photos/`)
- Память диалогов хранится в `/opt/aigirl/state.json`
- Сервер в РФ? Если не достучаться до Groq или Telegram, бери VPS за рубежом (Нидерланды, Германия, Финляндия).
