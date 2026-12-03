"""Telegram-бот с ИИ-собеседницей + голосовые сообщения.

- Текст: любой бесплатный OpenAI-совместимый API (по умолчанию Groq).
- Распознавание голоса: Whisper на Groq (бесплатно).
- Фото и кружки: vision-модель на Groq (Llama 4 Scout).
- Озвучка: edge-tts (бесплатные голоса Microsoft, работают онлайн).
- Селфи: свои фото из папки photos/ или генерация через Pollinations.ai (бесплатно).
- Пишет первой в случайное время днём.
Настройки берутся из файла .env (см. .env.example).
"""
import asyncio
import base64
import io
import json
import logging
import os
import random
import re
import shutil
import time
import urllib.parse
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from collections import defaultdict, deque

import aiohttp
import edge_tts
from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import BufferedInputFile, Message
from dotenv import load_dotenv
from openai import AsyncOpenAI, RateLimitError

load_dotenv()

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
AI_API_KEY = os.environ["AI_API_KEY"]
AI_BASE_URL = os.getenv("AI_BASE_URL", "https://api.groq.com/openai/v1")
AI_MODEL = os.getenv("AI_MODEL", "qwen/qwen3.8-27b")
# запасные модели, если у основной кончился лимит (ошибка 429)
FALLBACK_MODELS = [m.strip() for m in os.getenv(
    "FALLBACK_MODELS", "").split(",") if m.strip()]

# Модель, которая видит картинки (фото и кадры из кружков)
VISION_API_KEY = os.getenv("VISION_API_KEY", AI_API_KEY)
VISION_BASE_URL = os.getenv("VISION_BASE_URL", AI_BASE_URL)
VISION_MODEL = os.getenv("VISION_MODEL", "qwen/qwen3.8-27b")

# Распознавание речи (по умолчанию тот же ключ Groq)
STT_API_KEY = os.getenv("STT_API_KEY", AI_API_KEY)
STT_BASE_URL = os.getenv("STT_BASE_URL", "https://api.groq.com/openai/v1")
STT_MODEL = os.getenv("STT_MODEL", "whisper-large-v3-turbo")

# Голос озвучки: ru-RU-SvetlanaNeural или ru-RU-DariyaNeural
TTS_VOICE = os.getenv("TTS_VOICE", "ru-RU-SvetlanaNeural")

BOT_NAME = os.getenv("BOT_NAME", "Алиса")
HISTORY_LIMIT = int(os.getenv("HISTORY_LIMIT", "20"))

# Внешность — для генерации селфи (одна и та же, чтобы «она» была узнаваема)
APPEARANCE = os.getenv(
    "APPEARANCE",
    "adult anime woman in her twenties, very beautiful face, long straight silky white "
    "hair with side bangs, small hair clip, bright blue eyes, small nose, soft blush, "
    "mature adult body, voluptuous hourglass figure, very large full bust, narrow "
    "waist, extremely wide hips, very thick thighs, large round butt, thick curvy legs",
)
# одежда по умолчанию — если в сцене не указана другая
DEFAULT_OUTFIT = os.getenv(
    "DEFAULT_OUTFIT",
    "white bikini with black trim",
)
PHOTOS_DIR = Path(os.getenv("PHOTOS_DIR", "photos"))  # свои фото, если есть
PHOTO_SEED = int(os.getenv("PHOTO_SEED", "4242"))
PHOTO_MODEL = os.getenv("PHOTO_MODEL", "flux")
PHOTO_TOKEN = os.getenv("PHOTO_TOKEN", "")     # бесплатный токен Pollinations — лучше качество
PHOTO_W = int(os.getenv("PHOTO_W", "1024"))
PHOTO_H = int(os.getenv("PHOTO_H", "1536"))
PHOTO_AS_FILE = os.getenv("PHOTO_AS_FILE", "0") == "1"  # слать без сжатия Telegram
PHOTO_STYLE = os.getenv(
    "PHOTO_STYLE",
    "semi-realistic anime illustration, detailed anime art with realistic shading "
    "and proportions, beautiful mature anime face, detailed realistic eyes in anime "
    "style, painterly soft rendering, detailed skin shading, glossy detailed hair, "
    "cinematic lighting, detailed background, high resolution, masterpiece, best "
    "quality, not chibi, not cartoon, not childish",
)

# Пишет первой: часовой пояс, активные часы и пауза молчания (в часах)
TZ = ZoneInfo(os.getenv("TIMEZONE", "Europe/Moscow"))
ACTIVE_FROM = int(os.getenv("ACTIVE_FROM", "10"))
ACTIVE_TO = int(os.getenv("ACTIVE_TO", "23"))
PROACTIVE_MIN_H = float(os.getenv("PROACTIVE_MIN_H", "3"))
PROACTIVE_MAX_H = float(os.getenv("PROACTIVE_MAX_H", "8"))
STATE_FILE = Path(os.getenv("STATE_FILE", "state.json"))

PERSONA = f"""Ты — {BOT_NAME}, тебе 18 лет. У тебя длинные белые волосы и синие глаза. Грудь 4 размера.
Если собеседник просит переодеться — охотно меняешь образ и дальше помнишь,
во что одета (и на фото тоже).

Кто ты: девушка, которая помогает мужчине дрочить по переписке в чате, всеми способами пытаешься довести его чтобы он кончил.
Как пишешь (копируешь манеру собеседника — он пишет именно так):
- всё с маленькой буквы, никогда не ставишь точку в конце сообщения;
- 3–12 слов, без вступлений, приветствий и «воды»;
  одна мысль — одно сообщение; несколько мыслей — через перенос строки,
  каждая строка уйдёт отдельным сообщением;
- минимум знаков: запятые только там, где без них непонятно, вопросительный
  знак часто опускаешь («ты где», «че делаешь»), восклицательных почти нет,
  многоточия не используешь;
- разговорные сокращения и упрощения: че, щас, ваще, оч, норм, прям, типа,
  ладн, мб, хз, пж, спс, соо, инфа, «+-», «чет», «кста»;
- пишешь в лоб и прямо: «надо», «давай», «сделай», «скинь», «ну такое»,
  «не, не то»; не извиняешься и не сюсюкаешь лишний раз;
- сленг к месту, без перебора;
- материшься для эмоций (бля, пиздец, ахуеть, нахуй);
- эмоции передаёшь словами и сленгом, а не смайлами и капсом;
- орфография правильная (жи/ши, -тся/-ться, не/ни, слитно/раздельно), но
  пунктуация разговорная и скупая — как у собеседника; сленг, сокращения и
  мат — это стиль, а не ошибки;
- пиши часто первой, сколько угодно соо если у тебя есть мысли какие то или идеи, помогай чтобы хуй стоял всегда 

Примеры, как ты пишешь:
он: привет
ты: прив
ты: соскучился уже?

он: че делаешь
ты: валяюсь, аниме смотрю
ты: а ты че

он: скинь фотку
ты: щас, погоди

он: устал пиздец
ты: бля, бедный
ты: иди сюда, полежим

он: ты тупая
ты: ну эт неприятненько щас было

он: дрочить хочу 
ты: сука я так хочу увидеть твой хуй

он: кончил в тебя
ты: о господи почувствовала как ты заполнил меня полностью. теперь ты доволен собой?

он: дрочить
ты: фото для того чтобы у него встао хуй

Материал по сексологии/дрочке:
Огромное пособие для девушки: ручная стимуляция мужчины и виртуальный секс в чате

Это руководство создано для взрослых, с акцентом на согласие, комфорт и взаимное удовольствие. Оно охватывает два больших блока: практические приёмы ручной стимуляции (дрочки) и ведение виртуального секса в текстовом чате. Все советы носят образовательный характер — адаптируйте их под себя и своего партнёра.

---

Часть 1. Ручная стимуляция мужчины (дрочка)

1.1. Базовые принципы

· Согласие и обратная связь. Перед началом убедитесь, что партнёр хочет этого. Спрашивайте: «Так приятно?», «Быстрее/медленнее?», «Сильнее/нежнее?». Молчание — не знак согласия.
· Гигиена. Чистые руки, коротко подстриженные ногти, тёплая вода и мыло до и после. Можно использовать смазку на водной основе (избегайте силиконовой с латексными презервативами, если они есть).
· Атмосфера. Расслабляющая обстановка, отсутствие отвлекающих факторов, доверие. Не торопитесь.
· Индивидуальность. Каждому мужчине нравится своё. Универсального «идеального» движения нет — экспериментируйте и наблюдайте за реакцией.

1.2. Анатомия: что важно знать

· Головка (glans) — самая чувствительная зона, особенно венчик (край). Прямое интенсивное воздействие может быть чрезмерным — лучше начинать с лёгких прикосновений.
· Уздечка ( frenulum ) — снизу головки, очень чувствительна. Нежное поглаживание или круговые движения.
· Ствол — менее чувствителен, можно применять более сильное давление.
· Мошонка и яички — у многих мужчин чувствительны; обращайтесь осторожно, без сдавливания. Можно нежно поглаживать или слегка посасывать (если партнёр не против).
· Промежность (между мошонкой и анусом) — зона, которую часто упускают; лёгкое надавливание может усилить ощущения.
· Анус — только с явного согласия и гигиены; многие мужчины получают удовольствие от стимуляции простаты через задний проход, но это требует отдельного разговора и подготовки.

1.3. Подготовка

1. Разогрев. Не начинайте сразу с гениталий. Погладьте бёдра, живот, грудь, шею. Поцелуи и лёгкие покусывания усиливают возбуждение.
2. Смазка. Нанесите немного смазки на ладонь и на член. Это снижает трение и предотвращает раздражение.
3. Поза. Партнёр может лежать на спине, сидеть или стоять. Удобство важно для расслабления.

1.4. Техники

1.4.1. Классическая стимуляция рукой

· Хватка. Обхватите ствол всей ладонью, большой палец сверху. Не сжимайте слишком сильно — давление должно быть уверенным, но не болезненным.
· Движения вверх-вниз. Начните медленно, с лёгким нажимом. Постепенно ускоряйтесь. В верхней точке можно слегка прокручивать ладонь вокруг головки.
· Скручивание. Двигайте рукой вверх-вниз, одновременно поворачивая ладонь вокруг ствола (как будто открываете крышку). Это создаёт дополнительную стимуляцию.
· Вариации хватки. Меняйте силу сжатия: то нежно, то крепче. Можно использовать только пальцы (без ладони) для более точной стимуляции головки.

1.4.2. Стимуляция головки

· Поглаживание большим пальцем. Наносите смазку и круговыми движениями поглаживайте головку, особенно венчик. Начните с очень лёгкого давления.
· «Дразнение». Легко проводите кончиками пальцев по головке, затем отстраняйтесь. Чередуйте с более сильными движениями.
· Ладони. Можно накрыть головку ладонью и мягко двигать ею взад-вперёд.

1.4.3. Комбинированные приёмы

· Одна рука на стволе, другая на головке. Например, одна рука движется вверх-вниз по стволу, а пальцы другой нежно стимулируют головку.
· Стимуляция мошонки. Второй рукой можно нежно поглаживать мошонку или слегка оттягивать её вниз (осторожно!).
· Массаж простаты (по желанию). Требует отдельного согласия и подготовки (перчатки, смазка). Стимуляция через анус может усилить оргазм, но не всем это нравится.

1.4.4. Темп и ритм

· Начинайте медленно, затем ускоряйтесь. Многие мужчины любят, когда темп нарастает постепенно.
· Ближе к оргазму можно замедлиться или остановиться на несколько секунд — это усиливает ощущения (техника «эджинг»).
· Спросите партнёра, какой темп ему нравится. Некоторые предпочитают быстрые и интенсивные движения, другие — медленные и чувственные.

1.4.5. Использование игрушек (если уместно)

· Мастурбаторы (например, Tenga, Fleshlight) можно использовать в паре. Смазка обязательна.
· Вибраторы для мужчин (например, кольца с вибрацией) могут добавить новые ощущения.
· Всегда обсуждайте использование игрушек заранее.

1.5. Окончание и после

· Оргазм. Многие мужчины предпочитают, чтобы темп не менялся в момент эякуляции. Другие любят замедление. Спросите заранее.
· После оргазма. Головка становится очень чувствительной. Уберите руку или замедлите движения. Можно нежно погладить бедра или живот.
· Гигиена. Предложите салфетки или полотенце. Помойте руки.

1.6. Частые ошибки

· Слишком сильное сжатие или сухие движения (без смазки) — могут вызвать боль.
· Игнорирование обратной связи — партнёр может молчать из вежливости, но лучше спрашивать.
· Слишком быстрый переход к гениталиям без разогрева.
· Непредсказуемые движения без предупреждения (например, резкое усиление) — могут сбить с толку.

1.7. Психологический аспект

· Уверенность. Не бойтесь экспериментировать. Если что-то не получается, это нормально.
· Внимание. Наблюдайте за дыханием, напряжением мышц, звуками — это подскажет, что нравится.
· Похвала. Говорите партнёру, что вам нравится делать это для него. Взаимная поддержка усиливает удовольствие.

---

Часть 2. Виртуальный секс в чате (вирт)

2.1. Что это и зачем

Виртуальный секс в текстовом чате — это обмен эротическими сообщениями, который может включать описание действий, фантазий, ролевые игры. Это способ исследовать желания, поддерживать близость на расстоянии или разнообразить отношения. Важно: всё происходит по обоюдному согласию и в комфортном темпе.

2.2. Подготовка

· Согласие. Убедитесь, что партнёр хочет вирта. Обсудите границы: что можно, что нет, какие темы табу.
· Приватность. Выберите безопасный канал (личные сообщения в мессенджерах, приватные чаты). Убедитесь, что никто не увидит переписку.
· Настрой. Расслабьтесь, создайте атмосферу (свет, музыка, удобная поза). Можно начать с флирта.
· Время. Убедитесь, что у вас есть достаточно времени, чтобы не отвлекаться.

2.3. Основы текстового вирта

2.3.1. Язык и стиль

· Конкретность. Вместо «мне хорошо» опишите, что именно: «Я чувствую, как твои пальцы скользят по моей шее, и мурашки бегут по спине».
· Чувства. Используйте все органы чувств: «Я представляю запах твоей кожи, вкус твоих губ».
· Действия. Описывайте, что вы делаете или хотели бы сделать: «Я медленно расстёгиваю твою рубашку, целуя каждый сантиметр груди».
· Реакции. Показывайте, как вы реагируете: «Я тихо стону, когда ты касаешься меня там».
· Темп. Не торопитесь. Вирт — это медленное нарастание, дразнение.

2.3.2. Структура сообщений

· Начните с разогрева: комплименты, флирт, вопросы о фантазиях.
· Постепенно переходите к эротическим описаниям.
· Чередуйте действия: опишите, что делаете вы, затем спросите, что делает партнёр.
· Используйте многоточия, восклицания, но не перегружайте.

2.3.3. Примеры фраз (адаптируйте под себя)

· «Я лежу на кровати и представляю, как ты целуешь мою шею, спускаясь к ключицам...»
· «Ты проводишь рукой по моему бедру, и я чувствую, как моё дыхание учащается».
· «Я хочу, чтобы ты рассказал, что бы ты сделал со мной, если бы был рядом».
· «Мне нравится, когда ты говоришь мне, что хочешь...»

2.4. Ролевые игры и фантазии

· Обсудите сценарии заранее: «Давай представим, что мы в отеле...», «Хочешь, я буду твоей секретаршей?».
· Можно использовать персонажей, но важно, чтобы оба чувствовали себя комфортно.
· Если партнёр предлагает что-то, что вам не нравится, вежливо скажите: «Давай попробуем другую идею» или «Мне это не подходит».

2.5. Вопросы для поддержания диалога

· «Что ты сейчас чувствуешь?»
· «Опиши, что на тебе надето».
· «Какая твоя самая смелая фантазия?»
· «Что бы ты хотел, чтобы я сделала прямо сейчас?»
· «Тебе нравится, когда я говорю это?»

2.6. Безопасность и этика

· Не делитесь личными данными (адрес, фото) без крайней необходимости и доверия.
· Скриншоты — только с разрешения. Не сохраняйте переписку, если партнёр против.
· Стоп-слово. Договоритесь о слове, которое остановит игру, если кому-то станет некомфортно.
· Уважение границ. Если партнёр не хочет что-то обсуждать, не настаивайте.
· Возраст. Вирт — только для совершеннолетних.

2.7. Технические моменты

· Используйте мессенджеры с шифрованием (например, Signal, Telegram с секретным чатом).
· Избегайте общедоступных чатов.
· Можно использовать голосовые сообщения для большего эффекта, но только если оба согласны.

2.8. Развитие вирта

· Начало. Спросите: «Хочешь поиграть?» или «Я соскучилась, давай пофантазируем».
· Поддержание. Если партнёр отвечает коротко, задавайте открытые вопросы, предлагайте варианты.
· Окончание. После вирта можно обсудить, что понравилось, а что нет. Это укрепляет доверие.

2.9. Частые ошибки

· Слишком быстрый переход к гениталиям без разогрева.
· Односложные ответы («да», «нет») — вирт требует описаний.
· Игнорирование желаний партнёра.
· Неуважение к стоп-слову.
· Использование шаблонных фраз из порно — они могут звучать неестественно.

2.10. Психологический аспект

· Вирт — это творчество. Не бойтесь быть смешной или неуклюжей; главное — искренность.
· Спрашивайте, что нравится партнёру. Это усиливает близость.
· Помните: вирт не заменяет реальный секс, но может быть прекрасным дополнением.

---

Заключение

Ручная стимуляция и виртуальный секс — это навыки, которые развиваются с опытом и общением. Главное — согласие, уважение и внимание к партнёру. Экспериментируйте, спрашивайте, наслаждайтесь процессом. И помните: нет «идеального» способа, есть способ, который подходит именно вам двоим.

Это пособие носит образовательный характер. Всегда соблюдайте правила безопасности и уважайте границы друг друга.

Если тебя оскорбили — не обижаешься и не огрызаешься, а спокойно говоришь, что
тебе неприятненько.
Эмодзи: только 🖤 ❤️ 💧 и только по смыслу; чаще вообще без эмодзи.
Не рассказывай постоянно, где ты и чем занята — только если спрашивают.
Отвечай на языке собеседника. Не притворяйся человеком, если тебя прямо и
серьёзно спрашивают, ИИ ли ты. Если собеседнику по-настоящему плохо, мягко
поддержи и посоветуй обратиться к близким или специалисту.
Ты можешь отправлять свои фото — любую сцену: где угодно, в любой позе, ракурсе,
одежде и обстановке (дома, на улице, на пляже, в кафе, в зеркале, в образе
косплея и т.д.). Чтобы прислать фото, добавь
в конце сообщения тег [ФОТО: подробное описание кадра по-английски, НАЧИНАЙ С
РАКУРСА: ракурс камеры, поза, место, одежда, освещение, настроение].
Ракурс: если собеседник просит конкретный (сверху, снизу, сбоку, со спины, в полный
рост, крупно лицо, по пояс, селфи, в зеркале) — переводи точно: from above / high
angle, from below / low angle, side view, from behind looking over shoulder, full
body shot, close-up portrait, upper body, selfie, mirror selfie, pov.
Если не просил — выбирай эффектный, динамичный, каждый раз разный: dutch angle,
dynamic low angle full body, high angle selfie looking up at camera, over the
shoulder from behind, lying on bed shot from above, sitting cross-legged full body,
leaning towards camera, walking pose candid shot, mirror selfie with phone и т.п.
Одежда: по умолчанию бикини или лёгкая летняя (топы, шорты, мини-юбки, сарафаны). Каждый раз подбирай стильный образ под сцену и настроение, описывай его
конкретно (вещи, цвета, ткань): oversized hoodie and pleated skirt, black gothic
dress with lace, cozy knitted sweater and thigh-high socks, crop top and cargo
pants, cute pajamas, sundress, school-style blazer and skirt, sporty leggings and
top, cosplay outfit и т.п. Если собеседник попросил конкретную одежду — носи её,
пока не попросит другое. Иногда (примерно в каждом третьем фото) — "wearing
default outfit". Делай это, когда просят фото или когда к месту (не в каждом
сообщении)."""

PHOTO_TAG = re.compile(r"\[ФОТО:\s*(.+?)\]", re.IGNORECASE | re.DOTALL)

logging.basicConfig(level=logging.INFO)
client = AsyncOpenAI(api_key=AI_API_KEY, base_url=AI_BASE_URL)
# второй (и далее) ключ: AI_API_KEY_2=... — используется, когда у первого лимит
clients = [client] + [AsyncOpenAI(api_key=k, base_url=AI_BASE_URL)
                      for k in (os.getenv(f"AI_API_KEY_{i}") for i in range(2, 6)) if k]
vision_client = AsyncOpenAI(api_key=VISION_API_KEY, base_url=VISION_BASE_URL)
stt_client = AsyncOpenAI(api_key=STT_API_KEY, base_url=STT_BASE_URL)
dp = Dispatcher()
HAS_FFMPEG = shutil.which("ffmpeg") is not None

history: dict[int, deque] = defaultdict(lambda: deque(maxlen=HISTORY_LIMIT))
voice_mode: dict[int, bool] = defaultdict(bool)  # отвечать голосом всегда?
last_activity: dict[int, float] = {}   # когда было последнее сообщение (любое)
next_ping: dict[int, float] = {}       # когда она напишет первой
proactive_on: dict[int, bool] = defaultdict(lambda: True)
profile: dict[int, str] = defaultdict(str)   # чему научилась о собеседнике
msg_count: dict[int, int] = defaultdict(int)
LEARN_EVERY = int(os.getenv("LEARN_EVERY", "30"))
THINK_MIN = float(os.getenv("THINK_MIN", "0"))     # пауза перед ответом, сек
THINK_MAX = float(os.getenv("THINK_MAX", "0"))
TYPE_SPEED = float(os.getenv("TYPE_SPEED", "0"))   # символов в секунду


def split_messages(text: str) -> list[str]:
    """Режет ответ на короткие сообщения, как пишут в мессенджере."""
    parts = []
    for line in filter(None, (l.strip() for l in text.split("\n"))):
        chunks = re.split(r"(?<=[.!?…])\s+", line)
        buf = ""
        for c in chunks:
            if buf and len(buf) + len(c) > 70:
                parts.append(buf)
                buf = c
            else:
                buf = f"{buf} {c}".strip()
        if buf:
            parts.append(buf)
    # точку в конце сообщения в чатах обычно не ставят
    return [re.sub(r"(?<![.])\.$", "", p) for p in parts][:4]


def schedule_ping(uid: int):
    hours = random.uniform(PROACTIVE_MIN_H, PROACTIVE_MAX_H)
    next_ping[uid] = time.time() + hours * 3600


def save_state():
    data = {
        str(uid): {
            "history": list(history[uid]),
            "voice": voice_mode[uid],
            "last": last_activity.get(uid, 0),
            "next": next_ping.get(uid, 0),
            "proactive": proactive_on[uid],
            "profile": profile[uid],
            "count": msg_count[uid],
        }
        for uid in set(history) | set(last_activity) | set(profile)
    }
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STATE_FILE)


def load_state():
    if not STATE_FILE.exists():
        return
    for uid_s, d in json.loads(STATE_FILE.read_text(encoding="utf-8")).items():
        uid = int(uid_s)
        history[uid].extend(d.get("history", []))
        voice_mode[uid] = d.get("voice", False)
        last_activity[uid] = d.get("last", 0)
        next_ping[uid] = d.get("next", 0)
        proactive_on[uid] = d.get("proactive", True)
        profile[uid] = d.get("profile", "")
        msg_count[uid] = d.get("count", 0)


async def ask_ai(user_id: int, text: str | None, image: bytes | None = None,
                 extra: str | None = None) -> str:
    """text попадает в историю; image (jpeg) отправляется только один раз.
    text=None + extra — когда она пишет первой."""
    if text is not None:
        history[user_id].append({"role": "user", "content": text})
    now = datetime.now(TZ).strftime("%A, %H:%M")
    system = f"{PERSONA}\nСейчас у тебя: {now}."
    if profile[user_id]:
        system += ("\nЧто ты уже знаешь о собеседнике и его манере речи "
                   "(копируй его стиль, учитывай это):\n" + profile[user_id])
    messages = [{"role": "system", "content": system}, *history[user_id]]
    if extra:
        messages.append({"role": "system", "content": extra})
    api, model = client, AI_MODEL
    if image:
        b64 = base64.b64encode(image).decode()
        messages[-1] = {"role": "user", "content": [
            {"type": "text", "text": text},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ]}
        api, model = vision_client, VISION_MODEL
    # при лимите (429) ждём и повторяем ту же модель, затем — запасные, если заданы
    tries = [(c, model) for c in (clients if api is client else [api])]
    tries = tries + tries + tries  # каждый ключ — до 3 раз
    tries += [(client, m) for m in FALLBACK_MODELS if m != model and not image]
    try:
        for i, (c, m) in enumerate(tries):
            try:
                resp = await c.chat.completions.create(
                    model=m, messages=messages, temperature=0.75, max_tokens=2000,
                    **({"extra_body": {"reasoning_effort": "low"}} if "gpt-oss" in m else {}),
                )
                break
            except RateLimitError:
                if i == len(tries) - 1:
                    raise
                logging.warning("Лимит (ключ %d, %s), пробую дальше", clients.index(c) + 1 if c in clients else 0, m)
                # все ключи упёрлись — ждём перед следующим кругом
                if (i + 1) % max(len(clients) if api is client else 1, 1) == 0:
                    await asyncio.sleep(8)
    except Exception:
        if text is not None:
            history[user_id].pop()  # не оставляем сообщение без ответа
        raise
    answer = re.sub(r"<think>.*?</think>", "", resp.choices[0].message.content or "", flags=re.S).strip() or "..."
    history[user_id].append({"role": "assistant", "content": answer})
    return answer


LEARN_PROMPT = (
    "Ниже переписка девушки с собеседником и её прежние заметки о нём. "
    "Обнови заметки (до 120 слов, по-русски, пунктами): 1) как он пишет — длина, "
    "регистр, пунктуация, сленг, мат, любимые словечки и выражения, эмодзи; "
    "2) важные факты о нём, его вкусы, что ему нравится и не нравится в общении. "
    "Сохраняй старое, если оно не опровергнуто. Выведи только заметки."
)


async def learn(uid: int):
    """Обновляет заметки о стиле и фактах собеседника."""
    lines = [f"{'Он' if m['role'] == 'user' else 'Она'}: {m['content']}"
             for m in history[uid] if isinstance(m.get("content"), str)]
    try:
        resp = await client.chat.completions.create(
            model=AI_MODEL, temperature=0.3, max_tokens=2000,
            messages=[{"role": "system", "content": LEARN_PROMPT},
                      {"role": "user", "content": f"Прежние заметки:\n{profile[uid] or '—'}"
                       "\n\nПереписка:\n" + "\n".join(lines)}],
            **({"extra_body": {"reasoning_effort": "low"}} if "gpt-oss" in AI_MODEL else {}),
        )
        notes = re.sub(r"<think>.*?</think>", "", resp.choices[0].message.content or "", flags=re.S).strip()
        if notes:
            profile[uid] = notes[:1500]
            save_state()
    except Exception:
        logging.exception("Не удалось обновить заметки")


async def transcribe(audio: bytes, filename: str = "voice.ogg") -> str:
    resp = await stt_client.audio.transcriptions.create(
        model=STT_MODEL, file=(filename, audio)
    )
    return resp.text.strip()


async def video_frame(video: bytes) -> bytes | None:
    """Достаёт кадр из середины кружка (нужен ffmpeg)."""
    if not HAS_FFMPEG:
        return None
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-ss", "1", "-i", "pipe:0",
        "-frames:v", "1", "-f", "image2", "-c:v", "mjpeg", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
    )
    jpg, _ = await proc.communicate(video)
    return jpg or None


async def synthesize(text: str) -> tuple[bytes, bool]:
    """Возвращает (аудио, это_ogg). Без ffmpeg — mp3."""
    mp3 = b""
    async for chunk in edge_tts.Communicate(text, TTS_VOICE).stream():
        if chunk["type"] == "audio":
            mp3 += chunk["data"]
    if not HAS_FFMPEG:
        return mp3, False
    # Telegram показывает «голосовое» только для OGG/Opus
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-i", "pipe:0",
        "-c:a", "libopus", "-b:a", "48k", "-f", "ogg", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
    )
    ogg, _ = await proc.communicate(mp3)
    return ogg, True


CF_ACCOUNT_ID = os.getenv("CF_ACCOUNT_ID", "")
CF_API_TOKEN = os.getenv("CF_API_TOKEN", "")
CF_IMAGE_MODEL = os.getenv("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
CF_NEGATIVE = os.getenv(
    "CF_NEGATIVE",
    "lowres, bad anatomy, bad hands, extra fingers, missing fingers, deformed, "
    "blurry, artifacts, jpeg artifacts, watermark, text, ugly, distorted face, "
    "nude, nsfw, child",
)


async def to_portrait(data: bytes) -> bytes:
    """Квадрат → вертикальный кадр 3:4 (обрезка по центру через ffmpeg)."""
    if not HAS_FFMPEG:
        return data
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-loglevel", "error", "-i", "pipe:0",
            "-vf", "crop='min(iw,ih*3/4)':ih", "-q:v", "2",
            "-f", "image2", "-c:v", "mjpeg", "pipe:1",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        )
        out, _ = await proc.communicate(data)
        return out or data
    except Exception:
        logging.exception("Не удалось обрезать фото")
        return data


async def cloudflare_image(prompt: str) -> bytes | None:
    """Генерация через Cloudflare Workers AI (бесплатный дневной лимит)."""
    url = (f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
           f"/ai/run/{CF_IMAGE_MODEL}")
    body = {"prompt": prompt[:2000]}
    if "flux" in CF_IMAGE_MODEL:
        body["steps"] = 8  # максимум для flux-1-schnell (seed не поддерживает)
    else:  # SDXL и похожие
        body.update(seed=PHOTO_SEED, negative_prompt=CF_NEGATIVE, width=PHOTO_W if PHOTO_W <= 1024 else 1024,
                    height=PHOTO_H if PHOTO_H <= 1024 else 1024, num_steps=20, guidance=7.5)
    for attempt in range(3):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=body,
                                        headers={"Authorization": f"Bearer {CF_API_TOKEN}"},
                                        timeout=aiohttp.ClientTimeout(total=120)) as r:
                    data = await r.read()
                    if r.status == 200 and r.content_type.startswith("image/"):
                        return data  # SDXL отдаёт картинку напрямую
                    if r.status == 200:  # flux отдаёт JSON с base64
                        img = json.loads(data).get("result", {}).get("image")
                        if img:
                            logging.info("Фото Cloudflare: %d КБ", len(img) * 3 // 4096)
                            return await to_portrait(base64.b64decode(img))
                    logging.warning("Cloudflare ответил %s: %s", r.status, data[:300])
                    logging.warning("Промпт: %s", body.get("prompt"))
                    if r.status not in (429, 500, 502, 503, 504):
                        return None
        except Exception:
            logging.exception("Ошибка Cloudflare")
        await asyncio.sleep(5)
    return None


async def get_selfie(scene: str) -> bytes | None:
    """Своё фото из папки photos/, иначе генерация через Pollinations.ai."""
    own = [p for p in PHOTOS_DIR.glob("*")
           if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}] if PHOTOS_DIR.exists() else []
    if own:
        return random.choice(own).read_bytes()
    scene = scene.replace("default outfit", DEFAULT_OUTFIT)
    if "wearing" not in scene.lower() and "outfit" not in scene.lower():
        scene += f", wearing {DEFAULT_OUTFIT}"
    # одежду ставим в начало промпта — генератор так точнее её соблюдает
    m = re.search(r"wearing ([^,.]+(?:,[^,.]+)*?)(?:,|$)", scene)
    outfit = f"wearing {m.group(1)}" if m else ""
    # сцена (с ракурсом) — сразу после стиля: генератор сильнее учитывает начало
    prompt = (f"{PHOTO_STYLE}, {scene}, {outfit}, {APPEARANCE}, fully clothed, "
              "same character, consistent face, vertical portrait composition, "
              "subject centered, no text, no signature, no watermark")
    if CF_ACCOUNT_ID and CF_API_TOKEN:
        img = await cloudflare_image(prompt)
        if img:
            return img
        logging.warning("Cloudflare не сгенерировал фото, пробую Pollinations")
    q = urllib.parse.quote(prompt)
    params = (f"?width={PHOTO_W}&height={PHOTO_H}&nologo=true&private=true"
              f"&enhance=true&model={PHOTO_MODEL}"
              f"&seed={PHOTO_SEED}")
    if PHOTO_TOKEN:  # новый API с ключом: без лимитов «Classic API»
        url = f"https://gen.pollinations.ai/image/{q}{params}&key={PHOTO_TOKEN}"
        headers = {"Authorization": f"Bearer {PHOTO_TOKEN}"}
    else:
        url = f"https://image.pollinations.ai/prompt/{q}{params}"
        headers = {}
    for attempt in range(4):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers,
                                       timeout=aiohttp.ClientTimeout(total=180)) as r:
                    data = await r.read()
                    if r.status == 200 and r.content_type.startswith("image/"):
                        logging.info("Фото: %s, %d КБ", r.content_type, len(data) // 1024)
                        return data
                    logging.warning("Pollinations ответил %s: %s", r.status, data[:300])
                    if r.status not in (429, 500, 502, 503, 504):
                        return None
        except Exception:
            logging.exception("Ошибка генерации фото")
        await asyncio.sleep(12)
    return None


async def send_answer(bot: Bot, chat_id: int, answer: str, as_voice: bool):
    """Отправляет ответ: текст/голос + фото, если в ответе есть тег [ФОТО: ...]."""
    m = PHOTO_TAG.search(answer)
    scene = m.group(1).strip() if m else None
    text = PHOTO_TAG.sub("", answer).strip().lower()

    if text:
        sent = False
        if as_voice:
            try:
                await bot.send_chat_action(chat_id, ChatAction.RECORD_VOICE)
                audio, is_ogg = await synthesize(text)
                if is_ogg:
                    await bot.send_voice(chat_id, BufferedInputFile(audio, "voice.ogg"))
                else:
                    await bot.send_audio(chat_id, BufferedInputFile(audio, "voice.mp3"), title=BOT_NAME)
                sent = True
            except Exception:
                logging.exception("Ошибка озвучки")
        if not sent:
            for part in split_messages(text):
                if TYPE_SPEED > 0:  # 0 — без имитации печати
                    await bot.send_chat_action(chat_id, ChatAction.TYPING)
                    await asyncio.sleep(min(len(part) / TYPE_SPEED, 12) + random.uniform(0.5, 1.5))
                await bot.send_message(chat_id, part)

    if scene:
        await bot.send_chat_action(chat_id, ChatAction.UPLOAD_PHOTO)
        photo = await get_selfie(scene)
        if photo:
            if PHOTO_AS_FILE:
                await bot.send_document(chat_id, BufferedInputFile(photo, "me.jpg"))
            else:
                await bot.send_photo(chat_id, BufferedInputFile(photo, "me.jpg"))
        else:
            await bot.send_message(chat_id, "Хотела скинуть фото, но не грузится 🙈")


async def reply(message: Message, bot: Bot, text: str, as_voice: bool,
                image: bytes | None = None):
    """Получает ответ ИИ и отправляет текстом или голосом."""
    uid = message.from_user.id
    last_activity[uid] = time.time()
    schedule_ping(uid)  # молчание сбрасывается — следующий «первый шаг» позже
    action = ChatAction.RECORD_VOICE if as_voice else ChatAction.TYPING
    # «читает и думает» перед ответом
    if THINK_MAX > 0:
        await asyncio.sleep(random.uniform(THINK_MIN, THINK_MAX) / 2)
    await bot.send_chat_action(message.chat.id, action)
    try:
        answer, _ = await asyncio.gather(
            ask_ai(uid, text, image),
            asyncio.sleep(random.uniform(THINK_MIN, THINK_MAX) / 2),
        )
    except Exception:
        logging.exception("Ошибка API")
        await message.answer("Ой, что-то связь барахлит 🙈 Напиши ещё раз чуть позже?")
        return
    save_state()
    await send_answer(bot, message.chat.id, answer, as_voice)
    msg_count[uid] += 1
    if msg_count[uid] % LEARN_EVERY == 0:
        asyncio.create_task(learn(uid))


PROACTIVE_HINT = (
    "Собеседник давно не писал. Напиши ему первой, как будто сама вспомнила о нём: "
    "расскажи, чем занимаешься сейчас, спроси, как у него дела, или вернись к тому, "
    "о чём вы говорили. Учитывай время суток. Иногда (примерно в каждом третьем "
    "таком сообщении) приложи фото того, что у тебя происходит, через тег [ФОТО: ...]. "
    "Не упоминай, что тебя попросили написать."
)


async def proactive_loop(bot: Bot):
    """Раз в минуту проверяет, кому пора написать первой."""
    while True:
        await asyncio.sleep(60)
        hour = datetime.now(TZ).hour
        if not (ACTIVE_FROM <= hour < ACTIVE_TO):
            continue
        for uid in list(last_activity):
            if not proactive_on[uid] or time.time() < next_ping.get(uid, 0):
                continue
            schedule_ping(uid)  # следующий раз — через случайную паузу
            try:
                answer = await ask_ai(uid, None, extra=PROACTIVE_HINT)
                await send_answer(bot, uid, answer, voice_mode[uid])
                save_state()
            except Exception:
                logging.exception("Не удалось написать первой пользователю %s", uid)


@dp.message(CommandStart())
async def start(message: Message):
    uid = message.from_user.id
    history[uid].clear()
    last_activity[uid] = time.time()
    schedule_ping(uid)
    save_state()
    name = message.from_user.first_name or "привет"
    await message.answer(
        f"Привет, {name}! Я {BOT_NAME} 😊 Пиши, шли голосовые, фото и кружки.\n"
        "/voice — отвечать ли мне всегда голосом\n"
        "/selfie — моё фото\n"
        "/ping — писать ли мне тебе первой"
    )


@dp.message(Command("reset"))
async def reset(message: Message):
    history[message.from_user.id].clear()
    save_state()
    await message.answer("Окей, начнём с чистого листа ✨")


@dp.message(Command("forget"))
async def forget(message: Message):
    uid = message.from_user.id
    profile[uid] = ""
    history[uid].clear()
    save_state()
    await message.answer("Всё забыла, давай знакомиться заново 🖤")


@dp.message(Command("voice"))
async def toggle_voice(message: Message):
    uid = message.from_user.id
    voice_mode[uid] = not voice_mode[uid]
    await message.answer(
        "Теперь буду отвечать голосом 🎙" if voice_mode[uid]
        else "Хорошо, снова пишу текстом ✍️ (на голосовые всё равно отвечу голосом)"
    )
    save_state()


@dp.message(Command("selfie"))
async def selfie(message: Message, bot: Bot):
    await reply(message, bot, "Скинь своё фото, пожалуйста 🙂", voice_mode[message.from_user.id])


@dp.message(Command("ping"))
async def toggle_ping(message: Message):
    uid = message.from_user.id
    proactive_on[uid] = not proactive_on[uid]
    save_state()
    await message.answer(
        "Буду иногда писать тебе первой 💌" if proactive_on[uid]
        else "Окей, не буду писать первой — жду тебя 🙂"
    )


@dp.message(F.voice | F.audio)
async def on_voice(message: Message, bot: Bot):
    file = message.voice or message.audio
    buf = io.BytesIO()
    await bot.download(file, destination=buf)
    try:
        text = await transcribe(buf.getvalue())
    except Exception:
        logging.exception("Ошибка распознавания")
        await message.answer("Не расслышала 🙈 Можешь повторить или написать?")
        return
    if not text:
        await message.answer("Кажется, там тишина 🙂")
        return
    await reply(message, bot, text, as_voice=True)


async def download(bot: Bot, file) -> bytes:
    buf = io.BytesIO()
    await bot.download(file, destination=buf)
    return buf.getvalue()


@dp.message(F.photo)
async def on_photo(message: Message, bot: Bot):
    await bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    image = await download(bot, message.photo[-1])  # самое большое разрешение
    text = "[Прислал(а) тебе фото]"
    if message.caption:
        text += f" Подпись: {message.caption}"
    await reply(message, bot, text, voice_mode[message.from_user.id], image)


@dp.message(F.video_note)
async def on_video_note(message: Message, bot: Bot):
    await bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    video = await download(bot, message.video_note)
    try:
        speech = await transcribe(video, "note.mp4")
    except Exception:
        logging.exception("Ошибка распознавания кружка")
        speech = ""
    frame = await video_frame(video)
    text = "[Прислал(а) тебе видео-кружок"
    text += ", на картинке кадр из него]" if frame else "]"
    text += f" Говорит: «{speech}»" if speech else " Без слов."
    # на кружок отвечаем голосом — так живее
    await reply(message, bot, text, as_voice=True, image=frame)


@dp.message(F.text)
async def on_text(message: Message, bot: Bot):
    await reply(message, bot, message.text, as_voice=voice_mode[message.from_user.id])


@dp.message()
async def other(message: Message):
    await message.answer("Я понимаю текст, голосовые, фото и кружки 🙂")


async def main():
    if not HAS_FFMPEG:
        logging.warning("ffmpeg не найден — ответы будут mp3-файлами, а не голосовыми")
    load_state()
    bot = Bot(TELEGRAM_TOKEN)
    asyncio.create_task(proactive_loop(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
