from unittest.mock import patch

import pytest
from django.test import override_settings
from django.urls import reverse

from apps.inbox.models import InboxLead


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_convert_message_to_lead_requires_reply_permission(
    inbox_viewer_client,
    inbox_workspace,
    inbox_message_factory,
):
    message = inbox_message_factory(platform_message_id="convert-forbidden-1", lead=None)

    response = inbox_viewer_client.post(
        reverse(
            "inbox:convert_message_to_lead",
            kwargs={"workspace_id": inbox_workspace.id, "message_id": message.id},
        ),
        {
            "sender_name": "Viewer Attempt",
            "phone": "0901234567",
            "email": "viewer@example.com",
            "note": "Denied",
        },
    )

    assert response.status_code == 403


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_convert_message_to_lead_success(
    inbox_manager_client,
    inbox_workspace,
    inbox_message_factory,
):
    message = inbox_message_factory(platform_message_id="convert-ok-1", lead=None, body="Xin tư vấn")

    response = inbox_manager_client.post(
        reverse(
            "inbox:convert_message_to_lead",
            kwargs={"workspace_id": inbox_workspace.id, "message_id": message.id},
        ),
        {
            "sender_name": "Converted Lead",
            "phone": "0901234567",
            "email": "converted@example.com",
            "note": "Need callback",
        },
    )

    message.refresh_from_db()
    assert response.status_code == 200
    assert message.lead_id is not None
    assert b"Open lead" in response.content


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_convert_message_to_lead_handles_service_value_error(
    inbox_manager_client,
    inbox_workspace,
    inbox_message_factory,
):
    message = inbox_message_factory(platform_message_id="convert-value-error", lead=None)

    with patch("apps.inbox.views.LeadCaptureService.manual_convert", side_effect=ValueError("bad payload")):
        response = inbox_manager_client.post(
            reverse(
                "inbox:convert_message_to_lead",
                kwargs={"workspace_id": inbox_workspace.id, "message_id": message.id},
            ),
            {
                "sender_name": "Bad",
                "phone": "0901234567",
                "email": "bad@example.com",
                "note": "bad",
            },
        )

    assert response.status_code == 400
    assert b"bad payload" in response.content


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_update_lead_stage(
    inbox_manager_client,
    inbox_workspace,
    inbox_lead_factory,
):
    lead = inbox_lead_factory(stage=InboxLead.Stage.NEW)

    response = inbox_manager_client.post(
        reverse(
            "inbox:lead_update_stage",
            kwargs={"workspace_id": inbox_workspace.id, "lead_id": lead.id},
        ),
        {"stage": InboxLead.Stage.CONTACTED},
    )

    lead.refresh_from_db()
    assert response.status_code == 302
    assert lead.stage == InboxLead.Stage.CONTACTED


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_update_lead_assignee_must_be_workspace_member(
    inbox_manager_client,
    inbox_workspace,
    inbox_lead_factory,
):
    lead = inbox_lead_factory()

    response = inbox_manager_client.post(
        reverse(
            "inbox:lead_update_assignee",
            kwargs={"workspace_id": inbox_workspace.id, "lead_id": lead.id},
        ),
        {"assigned_to": "11111111-1111-1111-1111-111111111111"},
    )

    assert response.status_code == 400


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_update_lead_assignee_success(
    inbox_manager_client,
    inbox_workspace,
    inbox_lead_factory,
    inbox_assignee_user,
    inbox_assignee_membership,
):
    lead = inbox_lead_factory()

    response = inbox_manager_client.post(
        reverse(
            "inbox:lead_update_assignee",
            kwargs={"workspace_id": inbox_workspace.id, "lead_id": lead.id},
        ),
        {"assigned_to": str(inbox_assignee_user.id)},
    )

    lead.refresh_from_db()
    assert response.status_code == 302
    assert lead.assigned_to_id == inbox_assignee_user.id
