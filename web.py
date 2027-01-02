"""Render entry point. Keep main.py for local polling."""
import hmac
import os

from aiohttp import web
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

from main import bot, dp, key

PATH = "/telegram"


async def health(request):
    return web.Response(text="ok", headers={"X-Menu-Version": "1.4.0"})


def create_app():
    url = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")
    secret = os.environ["WEBHOOK_SECRET"]
    if key and secret:
        secret = hmac.digest(key.encode(), secret.encode(), "sha256").hex()
    if not url.startswith("https://") or not secret:
        raise RuntimeError("HTTPS URL and WEBHOOK_SECRET required")

    async def register(app):
        await bot.set_webhook(url + PATH, secret_token=secret,
                              allowed_updates=["message", "callback_query"], max_connections=1)

    app = web.Application()
    app.router.add_get("/", health)
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=secret,
                         handle_in_background=False).register(app, path=PATH)
    setup_application(app, dp, bot=bot)
    app.on_startup.append(register)
    return app


if __name__ == "__main__":
    web.run_app(create_app(), host="0.0.0.0", port=int(os.getenv("PORT", "10000")))


