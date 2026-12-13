"""폰 알림 어댑터."""
from __future__ import annotations

import logging

import requests

from signalapp.ports import Notifier

log = logging.getLogger(__name__)


class NtfyNotifier(Notifier):
    """ntfy(https://ntfy.sh). 계정 없이 폰에 ntfy 앱을 깔고 같은 토픽을 구독하면 된다.

    토픽 이름을 아는 사람은 누구나 알림을 볼 수 있으니 길고 추측하기 어려운 이름을 쓴다.
    """

    max_length = 3800

    def __init__(self, topic: str, server: str = "https://ntfy.sh", session: requests.Session | None = None):
        if not topic:
            raise ValueError("ntfy 토픽이 비어 있습니다 (SIGNAL_NTFY_TOPIC)")
        self.topic = topic
        self.server = server.rstrip("/")
        self.session = session or requests.Session()

    def send(self, title: str, body: str) -> None:
        payload = {"topic": self.topic, "title": title, "message": body, "tags": ["chart_with_upwards_trend"]}
        r = self.session.post(self.server, json=payload, timeout=15)
        r.raise_for_status()


class TelegramNotifier(Notifier):
    """텔레그램 봇. BotFather로 봇을 만들어 토큰을 받고, 봇에게 말을 건 뒤 chat_id를 넣는다."""

    max_length = 3800

    def __init__(self, token: str, chat_id: str, session: requests.Session | None = None):
        if not token or not chat_id:
            raise ValueError("텔레그램 토큰과 chat_id가 필요합니다 (SIGNAL_TELEGRAM_TOKEN, SIGNAL_TELEGRAM_CHAT_ID)")
        self.url = f"https://api.telegram.org/bot{token}/sendMessage"
        self.chat_id = chat_id
        self.session = session or requests.Session()

    def send(self, title: str, body: str) -> None:
        r = self.session.post(self.url, json={"chat_id": self.chat_id, "text": f"{title}\n\n{body}"}, timeout=15)
        r.raise_for_status()


class ConsoleNotifier(Notifier):
    """알림을 보내지 않고 화면에만 찍는다. 처음 돌려 볼 때 쓴다."""

    max_length = 100_000

    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    def send(self, title: str, body: str) -> None:
        self.sent.append((title, body))
        print(f"===== {title} =====\n{body}\n")
