from unittest.mock import patch

from providers.facebook import FacebookProvider


class _DummyResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def test_get_messages_maps_conversation_id_into_message_extra():
    provider = FacebookProvider(credentials={"page_id": "page-1"})

    conversations_response = _DummyResponse({"data": [{"id": "conv-001"}]})
    messages_response = _DummyResponse(
        {
            "data": [
                {
                    "id": "mid-001",
                    "message": "hello from dm",
                    "from": {"id": "user-001", "name": "Alice"},
                    "created_time": "2026-04-18T10:00:00+0000",
                }
            ]
        }
    )

    with patch.object(provider, "_request", side_effect=[conversations_response, messages_response]) as mock_request:
        messages = provider.get_messages(access_token="token-1")

    assert len(messages) == 1
    assert messages[0].platform_message_id == "mid-001"
    assert messages[0].sender_id == "user-001"
    assert messages[0].message_type == "dm"
    assert messages[0].extra["conversation_id"] == "conv-001"

    second_call_args = mock_request.call_args_list[1].args
    assert second_call_args[1].endswith("/conv-001/messages")


def test_reply_to_message_posts_to_conversation_messages_endpoint():
    provider = FacebookProvider()

    with patch.object(provider, "_request", return_value=_DummyResponse({"id": "reply-001"})) as mock_request:
        result = provider.reply_to_message(
            access_token="token-2",
            message_id="conv-xyz",
            text="Hello back",
            extra={"conversation_id": "conv-xyz"},
        )

    assert result.platform_message_id == "reply-001"

    request_args = mock_request.call_args.args
    request_kwargs = mock_request.call_args.kwargs
    assert request_args[0] == "POST"
    assert request_args[1].endswith("/conv-xyz/messages")
    assert request_kwargs["json"] == {"message": "Hello back"}
