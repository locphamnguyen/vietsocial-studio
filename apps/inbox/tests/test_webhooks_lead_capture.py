from unittest.mock import patch

import pytest
from django.test import override_settings

from apps.inbox.models import InboxLead, InboxMessage
from apps.inbox.webhooks import _create_if_new


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_webhook_dm_event_creates_message_and_lead(inbox_social_account, inbox_workspace):
    with patch("apps.inbox.tasks.InboxSyncEngine._notify_new_message"):
        _create_if_new(
            account=inbox_social_account,
            platform_message_id="webhook-dm-1",
            message_type=InboxMessage.MessageType.DM,
            sender_name="Webhook Sender",
            sender_id="sender-100",
            body="Xin giá gói A",
            extra={"conversation_id": "conv-100"},
        )

    message = InboxMessage.objects.get(social_account=inbox_social_account, platform_message_id="webhook-dm-1")
    assert message.lead_id is not None

    lead = InboxLead.objects.get(id=message.lead_id)
    assert lead.workspace_id == inbox_workspace.id
    assert lead.source_type == InboxLead.SourceType.DM
    assert lead.lead_key == "facebook:sender-100"


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_webhook_dedupes_message_and_lead(inbox_social_account):
    with patch("apps.inbox.tasks.InboxSyncEngine._notify_new_message"):
        _create_if_new(
            account=inbox_social_account,
            platform_message_id="webhook-dm-dedupe",
            message_type=InboxMessage.MessageType.DM,
            sender_name="Dup Sender",
            sender_id="dup-1",
            body="inbox giúp mình",
            extra={"conversation_id": "conv-dup"},
        )
        _create_if_new(
            account=inbox_social_account,
            platform_message_id="webhook-dm-dedupe",
            message_type=InboxMessage.MessageType.DM,
            sender_name="Dup Sender",
            sender_id="dup-1",
            body="inbox giúp mình",
            extra={"conversation_id": "conv-dup"},
        )

    assert InboxMessage.objects.filter(platform_message_id="webhook-dm-dedupe").count() == 1
    assert InboxLead.objects.filter(lead_key="facebook:dup-1").count() == 1


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_webhook_comment_capture_only_when_buyer_intent(inbox_social_account):
    with patch("apps.inbox.tasks.InboxSyncEngine._notify_new_message"):
        _create_if_new(
            account=inbox_social_account,
            platform_message_id="comment-no-intent",
            message_type=InboxMessage.MessageType.COMMENT,
            sender_name="Comment User A",
            sender_id="comment-a",
            body="Bài viết hay quá",
            extra={},
        )
        _create_if_new(
            account=inbox_social_account,
            platform_message_id="comment-intent",
            message_type=InboxMessage.MessageType.COMMENT,
            sender_name="Comment User B",
            sender_id="comment-b",
            body="Shop ơi bao nhiêu tiền?",
            extra={},
        )

    first = InboxMessage.objects.get(platform_message_id="comment-no-intent")
    second = InboxMessage.objects.get(platform_message_id="comment-intent")

    assert first.lead_id is None
    assert second.lead_id is not None
