import uuid

import pytest
from django.test import Client
from django.utils import timezone

from apps.accounts.models import User
from apps.inbox.models import InboxLead, InboxMessage
from apps.members.models import OrgMembership, WorkspaceMembership
from apps.organizations.models import Organization
from apps.social_accounts.models import SocialAccount
from apps.workspaces.models import Workspace


@pytest.fixture
def inbox_organization(db):
    return Organization.objects.create(name="Inbox Test Org")


@pytest.fixture
def inbox_workspace(db, inbox_organization):
    return Workspace.objects.create(name="Inbox Test Workspace", organization=inbox_organization)


@pytest.fixture
def inbox_manager_user(db):
    return User.objects.create_user(
        email="manager@example.com",
        password="testpass123",
        name="Manager User",
        tos_accepted_at=timezone.now(),
    )


@pytest.fixture
def inbox_viewer_user(db):
    return User.objects.create_user(
        email="viewer@example.com",
        password="testpass123",
        name="Viewer User",
        tos_accepted_at=timezone.now(),
    )


@pytest.fixture
def inbox_assignee_user(db):
    return User.objects.create_user(
        email="assignee@example.com",
        password="testpass123",
        name="Assignee User",
        tos_accepted_at=timezone.now(),
    )


@pytest.fixture
def inbox_assignee_membership(db, inbox_assignee_user, inbox_workspace, inbox_organization):
    OrgMembership.objects.create(
        user=inbox_assignee_user,
        organization=inbox_organization,
        org_role=OrgMembership.OrgRole.MEMBER,
    )
    return WorkspaceMembership.objects.create(
        user=inbox_assignee_user,
        workspace=inbox_workspace,
        workspace_role=WorkspaceMembership.WorkspaceRole.EDITOR,
    )


@pytest.fixture
def inbox_manager_membership(db, inbox_manager_user, inbox_workspace, inbox_organization):
    OrgMembership.objects.create(
        user=inbox_manager_user,
        organization=inbox_organization,
        org_role=OrgMembership.OrgRole.OWNER,
    )
    return WorkspaceMembership.objects.create(
        user=inbox_manager_user,
        workspace=inbox_workspace,
        workspace_role=WorkspaceMembership.WorkspaceRole.MANAGER,
    )


@pytest.fixture
def inbox_viewer_membership(db, inbox_viewer_user, inbox_workspace, inbox_organization):
    OrgMembership.objects.create(
        user=inbox_viewer_user,
        organization=inbox_organization,
        org_role=OrgMembership.OrgRole.MEMBER,
    )
    return WorkspaceMembership.objects.create(
        user=inbox_viewer_user,
        workspace=inbox_workspace,
        workspace_role=WorkspaceMembership.WorkspaceRole.VIEWER,
    )


@pytest.fixture
def inbox_manager_client(client: Client, inbox_manager_user, inbox_manager_membership):
    client.force_login(inbox_manager_user)
    return client


@pytest.fixture
def inbox_viewer_client(client: Client, inbox_viewer_user, inbox_viewer_membership):
    client.force_login(inbox_viewer_user)
    return client


@pytest.fixture
def inbox_social_account(db, inbox_workspace):
    return SocialAccount.objects.create(
        workspace=inbox_workspace,
        platform="facebook",
        account_platform_id="fb-page-123",
        account_name="Facebook Test Page",
        account_handle="fb-test-page",
        oauth_access_token="fake-token",
        connection_status=SocialAccount.ConnectionStatus.CONNECTED,
    )


@pytest.fixture
def inbox_message_factory(db, inbox_workspace, inbox_social_account):
    def _factory(**kwargs):
        defaults = {
            "workspace": inbox_workspace,
            "social_account": inbox_social_account,
            "platform_message_id": f"msg-{uuid.uuid4()}",
            "message_type": InboxMessage.MessageType.DM,
            "sender_name": "Lead Sender",
            "sender_handle": "sender-001",
            "body": "Xin giá giúp mình",
            "received_at": timezone.now(),
            "extra": {},
        }
        defaults.update(kwargs)
        return InboxMessage.objects.create(**defaults)

    return _factory


@pytest.fixture
def inbox_lead_factory(db, inbox_workspace, inbox_social_account):
    def _factory(**kwargs):
        now = timezone.now()
        defaults = {
            "workspace": inbox_workspace,
            "social_account": inbox_social_account,
            "platform": "facebook",
            "lead_key": f"facebook:lead-{uuid.uuid4()}",
            "sender_platform_id": "sender-001",
            "sender_name": "Lead Sender",
            "sender_handle": "sender-001",
            "source_type": InboxLead.SourceType.DM,
            "first_message_at": now,
            "last_activity_at": now,
            "message_count": 1,
            "extra": {},
        }
        defaults.update(kwargs)
        return InboxLead.objects.create(**defaults)

    return _factory
