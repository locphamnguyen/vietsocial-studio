from datetime import timedelta
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
from django.utils import timezone

from providers.exceptions import APIError, OAuthError
from providers.zalo import ZaloProvider


def _response(payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.json.return_value = payload
    return resp


def test_get_auth_url_includes_required_params():
    provider = ZaloProvider({"app_id": "zalo-app-id", "app_secret": "zalo-app-secret"})

    auth_url = provider.get_auth_url("https://app.example.com/callback", "signed-state")

    parsed = urlparse(auth_url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "oauth.zaloapp.com"
    assert query["app_id"] == ["zalo-app-id"]
    assert query["redirect_uri"] == ["https://app.example.com/callback"]
    assert query["state"] == ["signed-state"]


def test_get_auth_url_requires_app_id():
    provider = ZaloProvider({"app_secret": "present"})

    with pytest.raises(OAuthError):
        provider.get_auth_url("https://app.example.com/callback", "signed-state")


def test_exchange_code_maps_client_alias_credentials():
    provider = ZaloProvider({"client_id": "alias-client", "client_secret": "alias-secret"})

    with patch.object(
        provider,
        "_request",
        return_value=_response({"data": {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600}}),
    ) as mock_request:
        tokens = provider.exchange_code("code-1", "https://app.example.com/callback")

    assert tokens.access_token == "access"
    assert tokens.refresh_token == "refresh"
    assert tokens.expires_in == 3600
    data = mock_request.call_args.kwargs["data"]
    assert data["app_id"] == "alias-client"
    assert data["app_secret"] == "alias-secret"
    assert data["grant_type"] == "authorization_code"


def test_get_profile_requires_oa_id():
    provider = ZaloProvider({"app_id": "id", "app_secret": "secret"})

    with patch.object(provider, "_request", return_value=_response({"data": {"name": "No ID"}})):
        with pytest.raises(APIError):
            provider.get_profile("token")


def test_get_messages_parses_items_and_since_filter():
    provider = ZaloProvider({"app_id": "id", "app_secret": "secret"})
    now = timezone.now()
    earlier_ms = int((now - timedelta(minutes=15)).timestamp() * 1000)
    later_ms = int((now + timedelta(minutes=5)).timestamp() * 1000)

    payload = {
        "data": {
            "messages": [
                {
                    "message_id": "older-msg",
                    "from": {"user_id": "user-1", "display_name": "Alice"},
                    "message": "older",
                    "timestamp": earlier_ms,
                },
                {
                    "message_id": "new-msg",
                    "from": {"user_id": "user-1", "display_name": "Alice", "avatar": "https://avatar"},
                    "message": "new",
                    "timestamp": later_ms,
                },
            ]
        }
    }

    with patch.object(provider, "_request", return_value=_response(payload)):
        messages = provider.get_messages("token", since=now)

    assert len(messages) == 1
    msg = messages[0]
    assert msg.platform_message_id == "new-msg"
    assert msg.sender_id == "user-1"
    assert msg.sender_name == "Alice"
    assert msg.text == "new"
    assert msg.message_type == "dm"
    assert msg.extra["sender_id"] == "user-1"


def test_reply_to_message_requires_recipient_metadata():
    provider = ZaloProvider({"app_id": "id", "app_secret": "secret"})

    with pytest.raises(APIError):
        provider.reply_to_message("token", "message-1", "hello", extra={})


def test_reply_to_message_strips_text_and_sends_text_payload():
    provider = ZaloProvider({"app_id": "id", "app_secret": "secret", "oa_id": "oa-123"})

    with patch.object(provider, "_request", return_value=_response({"data": {"message_id": "reply-1"}})) as mock_request:
        result = provider.reply_to_message(
            "token",
            "message-1",
            "  hello zalo  ",
            extra={"sender_id": "user-7"},
        )

    assert result.platform_message_id == "reply-1"
    payload = mock_request.call_args.kwargs["json"]
    assert payload["recipient"]["user_id"] == "user-7"
    assert payload["message"]["text"] == "hello zalo"
    assert payload["conversation_id"] == "message-1"
    assert payload["oa_id"] == "oa-123"
