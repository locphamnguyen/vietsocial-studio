from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.inbox.models import InboxLead, InboxMessage
from apps.inbox.tasks import InboxSyncEngine


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_sync_engine_dedupes_lead_for_same_sender(
    inbox_social_account,
    inbox_workspace,
):
    engine = InboxSyncEngine()
    now = timezone.now()

    msg1 = SimpleNamespace(
        platform_message_id="sync-msg-1",
        sender_id="sync-sender-1",
        sender_name="Sync Sender",
        text="Cho mình xin giá",
        timestamp=now - timedelta(minutes=5),
        message_type=InboxMessage.MessageType.DM,
        extra={"sender_handle": "sync-sender-1", "conversation_id": "conv-sync"},
    )
    msg2 = SimpleNamespace(
        platform_message_id="sync-msg-2",
        sender_id="sync-sender-1",
        sender_name="Sync Sender",
        text="Tư vấn thêm giúp",
        timestamp=now,
        message_type=InboxMessage.MessageType.DM,
        extra={"sender_handle": "sync-sender-1", "conversation_id": "conv-sync"},
    )

    with patch.object(engine, "_notify_new_message"):
        engine._upsert_message(inbox_social_account, msg1)
        engine._upsert_message(inbox_social_account, msg2)

    assert InboxMessage.objects.filter(social_account=inbox_social_account).count() == 2
    assert InboxLead.objects.filter(workspace=inbox_workspace, lead_key="facebook:sync-sender-1").count() == 1

    lead = InboxLead.objects.get(workspace=inbox_workspace, lead_key="facebook:sync-sender-1")
    assert lead.message_count == 2


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_sync_engine_keeps_one_lead_when_replaying_same_message(
    inbox_social_account,
    inbox_workspace,
):
    engine = InboxSyncEngine()
    now = timezone.now()

    msg = SimpleNamespace(
        platform_message_id="sync-msg-replay",
        sender_id="sync-replay-sender",
        sender_name="Replay Sender",
        text="Xin báo giá",
        timestamp=now,
        message_type=InboxMessage.MessageType.DM,
        extra={"sender_handle": "sync-replay-sender", "conversation_id": "conv-replay"},
    )

    with patch.object(engine, "_notify_new_message"):
        engine._upsert_message(inbox_social_account, msg)
        engine._upsert_message(inbox_social_account, msg)

    assert InboxMessage.objects.filter(platform_message_id="sync-msg-replay").count() == 1
    assert InboxLead.objects.filter(workspace=inbox_workspace, lead_key="facebook:sync-replay-sender").count() == 1
