"""Скачивает узоры (символы) и модели NFT-подарков Telegram в .tgs.

Нужен вход в ваш аккаунт (Telethon). api_id и api_hash — с my.telegram.org.
Запуск:  API_ID=123 API_HASH=abc python download_gift_patterns.py [папка]
"""
import asyncio
import os
import re
import sys
from pathlib import Path

from telethon import TelegramClient, functions, types

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "nft_gifts")


def safe(name: str) -> str:
    return re.sub(r"[^\w\- ]+", "", name).strip().replace(" ", "_") or "unnamed"


async def main():
    async with TelegramClient("gifts", int(os.environ["API_ID"]), os.environ["API_HASH"]) as c:
        catalog = await c(functions.payments.GetStarGiftsRequest(hash=0))
        for g in catalog.gifts:
            if not getattr(g, "upgrade_stars", None):
                continue
            title = safe(getattr(g, "title", None) or str(g.id))
            try:
                res = await c(functions.payments.GetStarGiftUpgradeAttributesRequest(gift_id=g.id))
            except Exception as e:
                print("пропуск", title, e)
                continue
            for a in res.attributes:
                if isinstance(a, types.StarGiftAttributePattern):
                    kind = "patterns"
                elif isinstance(a, types.StarGiftAttributeModel):
                    kind = "models"
                else:
                    continue  # фоны — просто цвета, файлов нет
                path = OUT / title / kind / f"{safe(a.name)}.tgs"
                if path.exists():
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                await c.download_media(a.document, file=str(path))
                print("ok", path)


asyncio.run(main())
