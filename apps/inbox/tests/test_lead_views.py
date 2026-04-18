import pytest
from django.test import override_settings
from django.urls import reverse

from apps.inbox.models import InboxLead


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_leads_list_renders_for_user_with_inbox_permission(
    inbox_manager_client,
    inbox_workspace,
    inbox_lead_factory,
):
    inbox_lead_factory(sender_name="Lead In List")

    response = inbox_manager_client.get(
        reverse("inbox:leads_list", kwargs={"workspace_id": inbox_workspace.id})
    )

    assert response.status_code == 200
    assert b"Lead In List" in response.content


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_leads_list_filtered_by_stage(
    inbox_manager_client,
    inbox_workspace,
    inbox_lead_factory,
):
    inbox_lead_factory(sender_name="Qualified Lead", stage=InboxLead.Stage.QUALIFIED)
    inbox_lead_factory(sender_name="New Lead", stage=InboxLead.Stage.NEW)

    response = inbox_manager_client.get(
        reverse("inbox:leads_list", kwargs={"workspace_id": inbox_workspace.id}),
        {"stage": InboxLead.Stage.QUALIFIED},
    )

    assert response.status_code == 200
    assert b"Qualified Lead" in response.content
    assert b"New Lead" not in response.content


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_lead_detail_renders_related_messages(
    inbox_manager_client,
    inbox_workspace,
    inbox_lead_factory,
    inbox_message_factory,
):
    lead = inbox_lead_factory(sender_name="Detail Lead")
    inbox_message_factory(platform_message_id="detail-msg-1", lead=lead, body="First message")

    response = inbox_manager_client.get(
        reverse(
            "inbox:lead_detail",
            kwargs={"workspace_id": inbox_workspace.id, "lead_id": lead.id},
        )
    )

    assert response.status_code == 200
    assert b"Detail Lead" in response.content
    assert b"First message" in response.content


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_lead_forms_rendered_in_message_detail(
    inbox_manager_client,
    inbox_workspace,
    inbox_message_factory,
):
    message = inbox_message_factory(platform_message_id="msg-detail-lead-1", lead=None)

    response = inbox_manager_client.get(
        reverse(
            "inbox:message_detail",
            kwargs={"workspace_id": inbox_workspace.id, "message_id": message.id},
        )
    )

    assert response.status_code == 200
    assert b"Not converted yet" in response.content


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=False)
def test_leads_routes_blocked_when_feature_disabled(
    inbox_manager_client,
    inbox_workspace,
):
    response = inbox_manager_client.get(
        reverse("inbox:leads_list", kwargs={"workspace_id": inbox_workspace.id})
    )

    assert response.status_code == 403
