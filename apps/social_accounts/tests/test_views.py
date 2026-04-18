"""Tests for social_accounts views."""

from unittest.mock import MagicMock, patch

import pytest
from django.core import signing
from django.urls import reverse
from django.utils import timezone

from apps.inbox.models import InboxMessage, InboxReply
from apps.social_accounts.models import SocialAccount
from apps.social_accounts.views import OAUTH_SESSION_KEY, _sign_state, _unsign_state
from providers.types import ReplyResult


@pytest.fixture
def workspace(db, organization):
    from apps.workspaces.models import Workspace

    return Workspace.objects.create(name="Test WS", organization=organization)


@pytest.fixture
def manager_setup(db, user, organization, workspace):
    """Set up user as org owner + workspace manager."""
    from apps.members.models import OrgMembership, WorkspaceMembership

    OrgMembership.objects.create(user=user, organization=organization, org_role="owner")
    WorkspaceMembership.objects.create(user=user, workspace=workspace, workspace_role="manager")
    return user


@pytest.fixture
def authenticated_client(client, user, manager_setup):
    client.force_login(user)
    return client


class TestOAuthState:
    """Test OAuth state parameter signing and validation."""

    def test_sign_and_unsign_state(self):
        state = _sign_state("ws-123", "facebook", "user-456", "nonce-789")
        data = _unsign_state(state)
        assert data["workspace_id"] == "ws-123"
        assert data["platform"] == "facebook"
        assert data["user_id"] == "user-456"
        assert data["nonce"] == "nonce-789"

    def test_expired_state_raises(self):
        state = _sign_state("ws-123", "facebook", "user-456", "nonce")
        with pytest.raises(signing.BadSignature):
            signing.loads(state, salt="social-oauth-state", max_age=0)

    def test_tampered_state_raises(self):
        state = _sign_state("ws-123", "facebook", "user-456", "nonce")
        with pytest.raises(signing.BadSignature):
            _unsign_state(state + "tampered")


@pytest.mark.django_db
class TestAccountListView:
    def test_requires_authentication(self, client, workspace):
        url = reverse("social_accounts:list", kwargs={"workspace_id": workspace.id})
        response = client.get(url)
        assert response.status_code == 302
        assert "/accounts/" in response.url

    def test_returns_200_for_authenticated_user(self, authenticated_client, workspace):
        url = reverse("social_accounts:list", kwargs={"workspace_id": workspace.id})
        response = authenticated_client.get(url)
        assert response.status_code == 200

    def test_shows_connected_accounts(self, authenticated_client, workspace):
        SocialAccount.objects.create(
            workspace=workspace,
            platform="facebook",
            account_platform_id="123",
            account_name="My Facebook Page",
        )
        url = reverse("social_accounts:list", kwargs={"workspace_id": workspace.id})
        response = authenticated_client.get(url)
        assert b"My Facebook Page" in response.content

    def test_shows_empty_state(self, authenticated_client, workspace):
        url = reverse("social_accounts:list", kwargs={"workspace_id": workspace.id})
        response = authenticated_client.get(url)
        assert b"No accounts connected yet" in response.content


@pytest.mark.django_db
class TestConnectPlatformView:
    def test_get_shows_platform_grid(self, authenticated_client, workspace):
        url = reverse("social_accounts:connect", kwargs={"workspace_id": workspace.id})
        response = authenticated_client.get(url)
        assert response.status_code == 200
        assert b"Connect a Platform" in response.content

    def test_post_invalid_platform(self, authenticated_client, workspace):
        url = reverse("social_accounts:connect", kwargs={"workspace_id": workspace.id})
        response = authenticated_client.post(url, {"platform": "twitter"})
        assert response.status_code == 302

    def test_post_bluesky_redirects_to_form(self, authenticated_client, workspace):
        from apps.credentials.models import PlatformCredential

        PlatformCredential.objects.create(
            organization=workspace.organization,
            platform="bluesky",
            credentials={"handle": "test"},
            is_configured=True,
        )
        url = reverse("social_accounts:connect", kwargs={"workspace_id": workspace.id})
        response = authenticated_client.post(url, {"platform": "bluesky"})
        assert response.status_code == 302
        assert "bluesky" in response.url


@pytest.mark.django_db
class TestOAuthCallbackView:
    def test_error_parameter_shows_message(self, authenticated_client):
        url = reverse("social_accounts:oauth_callback", kwargs={"platform": "facebook"})
        response = authenticated_client.get(url, {"error": "access_denied", "error_description": "User denied"})
        assert response.status_code == 302

    def test_missing_code_shows_error(self, authenticated_client):
        url = reverse("social_accounts:oauth_callback", kwargs={"platform": "facebook"})
        response = authenticated_client.get(url, {"state": "somestate"})
        assert response.status_code == 302

    def test_invalid_state_shows_error(self, authenticated_client):
        url = reverse("social_accounts:oauth_callback", kwargs={"platform": "facebook"})
        response = authenticated_client.get(url, {"code": "abc123", "state": "invalid_state"})
        assert response.status_code == 302


@pytest.mark.django_db
class TestDisconnectView:
    def test_disconnect_removes_account(self, authenticated_client, workspace):
        account = SocialAccount.objects.create(
            workspace=workspace,
            platform="facebook",
            account_platform_id="123",
            account_name="Test Page",
            oauth_access_token="token123",
        )
        url = reverse(
            "social_accounts:disconnect",
            kwargs={"workspace_id": workspace.id, "account_id": account.id},
        )
        with patch("apps.social_accounts.views._get_provider_for_platform") as mock:
            mock_provider = MagicMock()
            mock_provider.revoke_token.return_value = True
            mock.return_value = mock_provider
            response = authenticated_client.post(url)

        assert response.status_code == 302
        assert SocialAccount.objects.filter(pk=account.pk).count() == 0

    def test_disconnect_requires_post(self, authenticated_client, workspace):
        account = SocialAccount.objects.create(
            workspace=workspace,
            platform="facebook",
            account_platform_id="123",
            account_name="Test Page",
        )
        url = reverse(
            "social_accounts:disconnect",
            kwargs={"workspace_id": workspace.id, "account_id": account.id},
        )
        response = authenticated_client.get(url)
        assert response.status_code == 405


@pytest.mark.django_db
class TestBlueskyConnectView:
    def test_get_shows_form(self, authenticated_client, workspace):
        url = reverse(
            "social_accounts:connect_bluesky",
            kwargs={"workspace_id": workspace.id},
        )
        response = authenticated_client.get(url)
        assert response.status_code == 200
        assert b"Connect Bluesky" in response.content

    def test_post_requires_handle_and_password(self, authenticated_client, workspace):
        url = reverse(
            "social_accounts:connect_bluesky",
            kwargs={"workspace_id": workspace.id},
        )
        response = authenticated_client.post(url, {"handle": "", "app_password": ""})
        assert response.status_code == 200


@pytest.mark.django_db
class TestMastodonConnectView:
    def test_get_shows_form(self, authenticated_client, workspace):
        url = reverse(
            "social_accounts:connect_mastodon",
            kwargs={"workspace_id": workspace.id},
        )
        response = authenticated_client.get(url)
        assert response.status_code == 200
        assert b"Connect Mastodon" in response.content


@pytest.mark.django_db
class TestZaloConnectFlow:
    @patch.dict("os.environ", {"PLATFORM_ZALO_APP_ID": "", "PLATFORM_ZALO_APP_SECRET": ""}, clear=False)
    def test_connect_grid_shows_zalo_not_configured(self, authenticated_client, workspace):
        response = authenticated_client.get(reverse("social_accounts:connect", kwargs={"workspace_id": workspace.id}))

        assert response.status_code == 200
        assert b"Zalo OA" in response.content
        assert b"Not Configured" in response.content

    @patch.dict(
        "os.environ",
        {"PLATFORM_ZALO_APP_ID": "zalo-app-id", "PLATFORM_ZALO_APP_SECRET": "zalo-app-secret"},
        clear=False,
    )
    def test_post_connect_zalo_redirects_to_zalo_connect_view(self, authenticated_client, workspace):
        response = authenticated_client.post(
            reverse("social_accounts:connect", kwargs={"workspace_id": workspace.id}),
            {"platform": "zalo"},
        )

        assert response.status_code == 302
        assert response.url == reverse("social_accounts:connect_zalo", kwargs={"workspace_id": workspace.id})

    @patch.dict("os.environ", {"PLATFORM_ZALO_APP_ID": "", "PLATFORM_ZALO_APP_SECRET": ""}, clear=False)
    def test_connect_zalo_post_without_env_credentials_stays_on_page(self, authenticated_client, workspace):
        response = authenticated_client.post(reverse("social_accounts:connect_zalo", kwargs={"workspace_id": workspace.id}))

        assert response.status_code == 200
        assert b"Connect Zalo OA" in response.content

    @patch.dict(
        "os.environ",
        {"PLATFORM_ZALO_APP_ID": "zalo-app-id", "PLATFORM_ZALO_APP_SECRET": "zalo-app-secret"},
        clear=False,
    )
    @patch("apps.social_accounts.views._get_provider_for_platform")
    def test_connect_zalo_post_sets_state_and_redirects(self, mock_get_provider, authenticated_client, workspace, user):
        mock_provider = MagicMock()
        mock_provider.get_auth_url.return_value = "https://oauth.zaloapp.com/v4/oa/permission?app_id=zalo-app-id"
        mock_get_provider.return_value = mock_provider

        response = authenticated_client.post(reverse("social_accounts:connect_zalo", kwargs={"workspace_id": workspace.id}))

        assert response.status_code == 302
        assert response.url.startswith("https://oauth.zaloapp.com/")

        session_data = authenticated_client.session[OAUTH_SESSION_KEY]
        assert session_data["workspace_id"] == str(workspace.id)
        assert session_data["platform"] == "zalo"
        assert "nonce" in session_data

        _redirect_uri, signed_state = mock_get_provider.return_value.get_auth_url.call_args[0]
        payload = _unsign_state(signed_state)
        assert payload["workspace_id"] == str(workspace.id)
        assert payload["platform"] == "zalo"
        assert payload["user_id"] == str(user.id)

    @patch.dict(
        "os.environ",
        {"PLATFORM_ZALO_APP_ID": "zalo-app-id", "PLATFORM_ZALO_APP_SECRET": "zalo-app-secret"},
        clear=False,
    )
    @patch("apps.social_accounts.views._get_provider_for_platform")
    def test_oauth_callback_creates_zalo_account_with_env_credentials(self, mock_get_provider, authenticated_client, workspace, user):
        mock_provider = MagicMock()
        mock_provider.exchange_code.return_value = MagicMock(access_token="token-a", refresh_token="token-r", expires_in=3600)
        mock_provider.get_profile.return_value = MagicMock(
            platform_id="oa-789",
            name="Zalo OA Name",
            handle="zalooa",
            avatar_url="https://example.com/avatar.png",
            follower_count=88,
        )
        mock_get_provider.return_value = mock_provider

        nonce = "nonce-123"
        signed_state = _sign_state(workspace.id, "zalo", user.id, nonce)
        session = authenticated_client.session
        session[OAUTH_SESSION_KEY] = {
            "nonce": nonce,
            "workspace_id": str(workspace.id),
            "platform": "zalo",
        }
        session.save()

        response = authenticated_client.get(
            reverse("social_accounts:oauth_callback", kwargs={"platform": "zalo"}),
            {"code": "code-xyz", "state": signed_state},
        )

        assert response.status_code == 302
        created = SocialAccount.objects.get(workspace=workspace, platform="zalo", account_platform_id="oa-789")
        assert created.account_name == "Zalo OA Name"
        assert created.oauth_access_token == "token-a"
        assert created.oauth_refresh_token == "token-r"

        creds = mock_get_provider.call_args.kwargs
        assert creds["app_id"] == "zalo-app-id"
        assert creds["app_secret"] == "zalo-app-secret"

    @patch.dict(
        "os.environ",
        {"PLATFORM_ZALO_APP_ID": "zalo-app-id", "PLATFORM_ZALO_APP_SECRET": "zalo-app-secret"},
        clear=False,
    )
    @patch("apps.social_accounts.views._get_provider_for_platform")
    def test_reconnect_zalo_redirects_to_connect_zalo(self, mock_get_provider, authenticated_client, workspace):
        account = SocialAccount.objects.create(
            workspace=workspace,
            platform="zalo",
            account_platform_id="oa-abc",
            account_name="Zalo OA",
            oauth_access_token="token123",
        )

        response = authenticated_client.post(
            reverse(
                "social_accounts:reconnect",
                kwargs={"workspace_id": workspace.id, "account_id": account.id},
            )
        )

        assert response.status_code == 302
        assert response.url == reverse("social_accounts:connect_zalo", kwargs={"workspace_id": workspace.id})
        mock_get_provider.assert_not_called()


@pytest.mark.django_db
class TestZaloInboxReplyPath:
    @patch("apps.inbox.views.get_provider")
    def test_send_reply_uses_sender_id_metadata_for_zalo(self, mock_get_provider, authenticated_client, workspace, user):
        account = SocialAccount.objects.create(
            workspace=workspace,
            platform="zalo",
            account_platform_id="oa-1",
            account_name="Zalo OA",
            oauth_access_token="access-token",
        )
        message = InboxMessage.objects.create(
            workspace=workspace,
            social_account=account,
            platform_message_id="msg-1",
            message_type=InboxMessage.MessageType.DM,
            sender_name="Customer A",
            sender_handle="user-42",
            body="Hi",
            status=InboxMessage.Status.OPEN,
            extra={"sender_id": "user-42", "conversation_id": "conv-7"},
            received_at=timezone.now(),
        )

        mock_provider = MagicMock()
        mock_provider.reply_to_message.return_value = ReplyResult(platform_message_id="reply-99")
        mock_get_provider.return_value = mock_provider

        response = authenticated_client.post(
            reverse("inbox:send_reply", kwargs={"workspace_id": workspace.id, "message_id": message.id}),
            {"body": "Thanks for reaching out"},
            HTTP_HX_REQUEST="true",
        )

        assert response.status_code == 200
        reply = InboxReply.objects.get(inbox_message=message)
        assert reply.platform_reply_id == "reply-99"

        kwargs = mock_provider.reply_to_message.call_args.kwargs
        assert kwargs["message_id"] == "msg-1"
        assert kwargs["extra"]["sender_id"] == "user-42"
