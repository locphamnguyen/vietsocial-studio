from unittest.mock import patch

import pytest
from django.test import override_settings
from django.urls import reverse

from apps.inbox.models import InboxReply


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_send_reply_uses_facebook_conversation_id_when_present(
    inbox_manager_client,
    inbox_workspace,
    inbox_message_factory,
):
    message = inbox_message_factory(
        platform_message_id="fb-mid-123",
        extra={"conversation_id": "fb-conv-456"},
        message_type="dm",
    )

    with patch("apps.inbox.views.get_provider") as mock_get_provider:
        provider = mock_get_provider.return_value
        provider.reply_to_message.return_value.platform_message_id = "reply-1"

        response = inbox_manager_client.post(
            reverse(
                "inbox:send_reply",
                kwargs={"workspace_id": inbox_workspace.id, "message_id": message.id},
            ),
            {"body": "Reply via conversation"},
        )

    assert response.status_code == 200
    provider.reply_to_message.assert_called_once()
    called_kwargs = provider.reply_to_message.call_args.kwargs
    assert called_kwargs["message_id"] == "fb-conv-456"
    assert InboxReply.objects.filter(inbox_message=message).count() == 1


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_send_reply_falls_back_to_platform_message_id_when_conversation_missing(
    inbox_manager_client,
    inbox_workspace,
    inbox_message_factory,
):
    message = inbox_message_factory(
        platform_message_id="fb-mid-789",
        extra={},
        message_type="dm",
    )

    with patch("apps.inbox.views.get_provider") as mock_get_provider:
        provider = mock_get_provider.return_value
        provider.reply_to_message.return_value.platform_message_id = "reply-2"

        response = inbox_manager_client.post(
            reverse(
                "inbox:send_reply",
                kwargs={"workspace_id": inbox_workspace.id, "message_id": message.id},
            ),
            {"body": "Reply via message id"},
        )

    assert response.status_code == 200
    called_kwargs = provider.reply_to_message.call_args.kwargs
    assert called_kwargs["message_id"] == "fb-mid-789"
