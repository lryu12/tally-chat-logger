"""Outbound calls to the Telegram Bot API."""

import logging
import os

import httpx

logger = logging.getLogger(__name__)


class TelegramSendError(Exception):
    """Telegram did not accept the call (network error, timeout, or non-2xx)."""


def _call(method: str, payload: dict) -> None:
    """POST `payload` to a Bot API method; raise TelegramSendError on any failure."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise TelegramSendError("Cannot access telegram bot token")
    api_url = f"https://api.telegram.org/bot{token}/{method}"
    # httpx error text contains api_url, which contains the token: never use
    # str(exc) in a message, and `from None` keeps it out of the traceback.
    try:
        response = httpx.post(api_url, json=payload, timeout=5)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise TelegramSendError(
            f"Telegram returned {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise TelegramSendError(
            f"Telegram request failed: {type(exc).__name__}"
        ) from None


def send_message(
    chat_id: int,
    text: str,
    reply_markup: dict | None = None,
    disable_link_preview: bool = False,
) -> None:
    """Send `text` to `chat_id`.

    `reply_markup` is passed through as-is (e.g. an inline keyboard).
    `disable_link_preview` stops Telegram fetching links in the text, which matters
    for a one-time link that a preview fetch could otherwise use up."""
    payload: dict = {"chat_id": chat_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    if disable_link_preview:
        payload["link_preview_options"] = {"is_disabled": True}
    _call("sendMessage", payload)


def answer_callback_query(callback_query_id: str, text: str | None = None) -> None:
    """Acknowledge a button tap so Telegram stops showing the spinner. `text`
    appears briefly as a toast."""
    payload: dict = {"callback_query_id": callback_query_id}
    if text is not None:
        payload["text"] = text
    _call("answerCallbackQuery", payload)


def edit_message_text(
    chat_id: int, message_id: int, text: str, reply_markup: dict | None = None
) -> None:
    """Replace a message's text. Omitting reply_markup also removes its buttons."""
    payload: dict = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    _call("editMessageText", payload)
