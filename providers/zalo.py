"""Zalo OA provider (smallest viable connector).

Scope:
- OAuth connect + token refresh
- Profile fetch for OA account mapping
- Poll-based inbox fetch (DM-first)
- Text-only reply path

This implementation is intentionally minimal and additive.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from urllib.parse import urlencode

from .base import SocialProvider
from .exceptions import APIError, OAuthError, PublishError
from .types import (
    AccountProfile,
    AuthType,
    InboxMessage,
    MediaType,
    OAuthTokens,
    PostType,
    PublishContent,
    PublishResult,
    ReplyResult,
)

AUTH_URL = "https://oauth.zaloapp.com/v4/oa/permission"
TOKEN_URL = "https://oauth.zaloapp.com/v4/oa/access_token"
OA_PROFILE_URL = "https://openapi.zalo.me/v2.0/oa/getoa"
INBOX_URL = "https://openapi.zalo.me/v2.0/oa/conversation"
REPLY_URL = "https://openapi.zalo.me/v3.0/oa/message/cs"


class ZaloProvider(SocialProvider):
    """Zalo Official Account provider."""

    def __init__(self, credentials: dict | None = None):
        creds = dict(credentials or {})

        if "client_id" in creds and "app_id" not in creds:
            creds["app_id"] = creds.pop("client_id")
        if "client_secret" in creds and "app_secret" not in creds:
            creds["app_secret"] = creds.pop("client_secret")

        creds.setdefault("app_id", os.getenv("PLATFORM_ZALO_APP_ID", ""))
        creds.setdefault("app_secret", os.getenv("PLATFORM_ZALO_APP_SECRET", ""))
        super().__init__(creds)

    @property
    def platform_name(self) -> str:
        return "Zalo OA"

    @property
    def auth_type(self) -> AuthType:
        return AuthType.OAUTH2

    @property
    def max_caption_length(self) -> int:
        return 2000

    @property
    def supported_post_types(self) -> list[PostType]:
        return [PostType.TEXT]

    @property
    def supported_media_types(self) -> list[MediaType]:
        return []

    @property
    def required_scopes(self) -> list[str]:
        return ["oa.message", "oa.manage"]

    def _require_credential(self, key: str) -> str:
        value = str(self.credentials.get(key, "")).strip()
        if not value:
            raise OAuthError(
                f"Missing required credential: {key}",
                platform=self.platform_name,
            )
        return value

    def get_auth_url(self, redirect_uri: str, state: str) -> str:
        app_id = self._require_credential("app_id")
        params = {
            "app_id": app_id,
            "redirect_uri": redirect_uri,
            "state": state,
        }
        return f"{AUTH_URL}?{urlencode(params)}"

    def exchange_code(self, code: str, redirect_uri: str) -> OAuthTokens:
        app_id = self._require_credential("app_id")
        app_secret = self._require_credential("app_secret")

        resp = self._request(
            "POST",
            TOKEN_URL,
            data={
                "app_id": app_id,
                "app_secret": app_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
        )
        body = resp.json()
        token_data = body.get("data", body)
        access_token = token_data.get("access_token")
        if not access_token:
            raise OAuthError(
                "Zalo token exchange failed",
                platform=self.platform_name,
                raw_response=body,
            )

        return OAuthTokens(
            access_token=access_token,
            refresh_token=token_data.get("refresh_token"),
            expires_in=token_data.get("expires_in"),
            token_type=token_data.get("token_type", "Bearer"),
            scope=token_data.get("scope"),
            raw_response=body,
        )

    def refresh_token(self, refresh_token: str) -> OAuthTokens:
        app_id = self._require_credential("app_id")
        app_secret = self._require_credential("app_secret")

        resp = self._request(
            "POST",
            TOKEN_URL,
            data={
                "app_id": app_id,
                "app_secret": app_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        body = resp.json()
        token_data = body.get("data", body)
        access_token = token_data.get("access_token")
        if not access_token:
            raise OAuthError(
                "Zalo token refresh failed",
                platform=self.platform_name,
                raw_response=body,
            )

        return OAuthTokens(
            access_token=access_token,
            refresh_token=token_data.get("refresh_token", refresh_token),
            expires_in=token_data.get("expires_in"),
            token_type=token_data.get("token_type", "Bearer"),
            scope=token_data.get("scope"),
            raw_response=body,
        )

    def get_profile(self, access_token: str) -> AccountProfile:
        resp = self._request("GET", OA_PROFILE_URL, access_token=access_token)
        body = resp.json()
        data = body.get("data", body)

        platform_id = str(data.get("oa_id") or data.get("id") or self.credentials.get("oa_id") or "")
        if not platform_id:
            raise APIError(
                "Zalo profile did not include oa_id",
                platform=self.platform_name,
                raw_response=body,
            )

        name = str(data.get("name") or data.get("display_name") or platform_id)
        avatar = data.get("avatar") or data.get("avatar_url")

        return AccountProfile(
            platform_id=platform_id,
            name=name,
            handle=str(data.get("alias") or data.get("oa_name") or "") or None,
            avatar_url=str(avatar) if avatar else None,
            follower_count=int(data.get("followers", 0) or 0),
            extra=body,
        )

    def publish_post(self, access_token: str, content: PublishContent) -> PublishResult:
        raise PublishError("Zalo OA publishing is not implemented in this phase", platform=self.platform_name)

    def get_messages(self, access_token: str, since: datetime | None = None) -> list[InboxMessage]:
        params: dict[str, str | int] = {"limit": 50}
        if since is not None:
            params["since"] = int(since.timestamp())
        if self.credentials.get("oa_id"):
            params["oa_id"] = str(self.credentials["oa_id"])

        resp = self._request("GET", INBOX_URL, access_token=access_token, params=params)
        body = resp.json()
        items = self._extract_items(body)

        messages: list[InboxMessage] = []
        for item in items:
            message_id = str(item.get("message_id") or item.get("msg_id") or item.get("id") or "")
            if not message_id:
                continue

            sender = item.get("from") or item.get("sender") or {}
            sender_id = str(sender.get("user_id") or sender.get("id") or item.get("srcuid") or "")
            sender_name = str(sender.get("display_name") or sender.get("name") or sender_id or "Unknown")

            text = str(item.get("message") or item.get("text") or item.get("content") or "")
            timestamp = self._parse_timestamp(item.get("time") or item.get("timestamp") or item.get("created_at"))
            if timestamp is None:
                continue
            if since is not None and timestamp <= since:
                continue

            extra = dict(item)
            if sender_id:
                extra.setdefault("sender_id", sender_id)
            if sender.get("avatar"):
                extra.setdefault("sender_avatar_url", sender.get("avatar"))
            if sender.get("username"):
                extra.setdefault("sender_handle", sender.get("username"))

            messages.append(
                InboxMessage(
                    platform_message_id=message_id,
                    sender_id=sender_id,
                    sender_name=sender_name,
                    text=text,
                    timestamp=timestamp,
                    message_type="dm",
                    extra=extra,
                )
            )

        return messages

    def reply_to_message(self, access_token: str, message_id: str, text: str, extra: dict | None = None) -> ReplyResult:
        cleaned = text.strip()
        if not cleaned:
            raise APIError("Reply text cannot be empty", platform=self.platform_name)

        metadata = extra or {}
        recipient_id = str(
            metadata.get("sender_id")
            or metadata.get("user_id")
            or metadata.get("srcuid")
            or metadata.get("recipient_id")
            or ""
        )
        if not recipient_id:
            raise APIError(
                "Zalo reply requires recipient user id in message metadata",
                platform=self.platform_name,
            )

        payload: dict = {
            "recipient": {"user_id": recipient_id},
            "message": {"text": cleaned},
        }
        if self.credentials.get("oa_id"):
            payload["oa_id"] = str(self.credentials["oa_id"])
        payload["conversation_id"] = metadata.get("conversation_id") or metadata.get("thread_id") or message_id

        resp = self._request("POST", REPLY_URL, access_token=access_token, json=payload)
        body = resp.json()
        data = body.get("data", body)
        reply_id = str(data.get("message_id") or data.get("msg_id") or data.get("id") or "")

        return ReplyResult(platform_message_id=reply_id, extra=body)

    @staticmethod
    def _extract_items(body: dict) -> list[dict]:
        data = body.get("data", body)
        for key in ("messages", "conversations", "items", "data"):
            value = data.get(key) if isinstance(data, dict) else None
            if isinstance(value, list):
                return [v for v in value if isinstance(v, dict)]
        if isinstance(data, list):
            return [v for v in data if isinstance(v, dict)]
        return []

    @staticmethod
    def _parse_timestamp(raw: object) -> datetime | None:
        if raw is None:
            return None

        if isinstance(raw, datetime):
            return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)

        if isinstance(raw, (int, float)):
            value = float(raw)
            if value > 10_000_000_000:
                value /= 1000.0
            return datetime.fromtimestamp(value, tz=timezone.utc)

        if isinstance(raw, str):
            value = raw.strip()
            if not value:
                return None
            if value.isdigit():
                num = int(value)
                if num > 10_000_000_000:
                    num //= 1000
                return datetime.fromtimestamp(num, tz=timezone.utc)
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            except ValueError:
                return None

        return None
