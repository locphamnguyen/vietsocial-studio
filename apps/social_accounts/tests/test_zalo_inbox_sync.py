from unittest.mock import MagicMock, patch

import pytest
from django.utils import timezone

from apps.inbox.models import InboxMessage as DBInboxMessage
from apps.inbox.tasks import InboxSyncEngine
from apps.social_accounts.models import SocialAccount
from providers.types import InboxMessage as ProviderInboxMessage


@pytest.fixture
def workspace(db, organization):
    from apps.workspaces.models import Workspace

    return Workspace.objects.create(name="Test WS", organization=organization)


@pytest.mark.django_db
@patch("apps.inbox.tasks.get_provider")
def test_zalo_sync_account_persists_dm_message(mock_get_provider, workspace):
    account = SocialAccount.objects.create(
        workspace=workspace,
        platform="zalo",
        account_platform_id="oa-1",
        account_name="Zalo OA",
        oauth_access_token="token-a",
    )

    provider = MagicMock()
    provider.get_messages.return_value = [
        ProviderInboxMessage(
            platform_message_id="msg-1",
            sender_id="user-99",
            sender_name="Customer A",
            text="Hi team",
            timestamp=timezone.now(),
            message_type="dm",
            extra={"sender_id": "user-99", "sender_handle": "customer-a"},
        )
    ]
    mock_get_provider.return_value = provider

    engine = InboxSyncEngine()
    engine.lead_capture = MagicMock()

    engine._sync_account(account)

    stored = DBInboxMessage.objects.get(social_account=account, platform_message_id="msg-1")
    assert stored.workspace_id == workspace.id
    assert stored.message_type == DBInboxMessage.MessageType.DM
    assert stored.sender_name == "Customer A"
    assert stored.sender_handle == "customer-a"
    assert stored.body == "Hi team"


@pytest.mark.django_db
@patch("apps.inbox.tasks.get_provider")
def test_zalo_sync_account_uses_latest_message_timestamp_as_since(mock_get_provider, workspace):
    account = SocialAccount.objects.create(
        workspace=workspace,
        platform="zalo",
        account_platform_id="oa-2",
        account_name="Zalo OA",
        oauth_access_token="token-a",
    )
    latest_time = timezone.now()
    DBInboxMessage.objects.create(
        workspace=workspace,
        social_account=account,
        platform_message_id="existing-msg",
        message_type=DBInboxMessage.MessageType.DM,
        sender_name="Existing Customer",
        sender_handle="existing",
        body="old message",
        extra={"sender_id": "user-existing"},
        received_at=latest_time,
    )

    provider = MagicMock()
    provider.get_messages.return_value = []
    mock_get_provider.return_value = provider

    engine = InboxSyncEngine()
    engine.lead_capture = MagicMock()

    engine._sync_account(account)

    kwargs = provider.get_messages.call_args.kwargs
    assert kwargs["access_token"] == "token-a"
    assert kwargs["since"] == latest_time
