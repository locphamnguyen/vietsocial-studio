from datetime import timedelta

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.inbox.models import InboxLead
from apps.inbox.services import LeadCaptureService


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_build_lead_key_uses_sender_handle(inbox_message_factory):
    service = LeadCaptureService()
    message = inbox_message_factory(sender_handle="fb-user-123")

    lead_key = service.build_lead_key(message)

    assert lead_key == "facebook:fb-user-123"


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_build_lead_key_fallback_without_sender_handle(inbox_message_factory):
    service = LeadCaptureService()
    message = inbox_message_factory(sender_handle="", sender_name="Nguyễn Văn A")

    lead_key = service.build_lead_key(message)

    assert lead_key.startswith("facebook:fallback:")


@pytest.mark.django_db
def test_buyer_intent_keyword_matches_vietnamese_text():
    service = LeadCaptureService()

    assert service.is_buyer_intent_comment("  Báo   nhiêu  vậy shop? ") is True
    assert service.is_buyer_intent_comment("chỉ ghé ngang") is False


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_capture_dm_creates_and_links_lead(inbox_message_factory):
    service = LeadCaptureService()
    message = inbox_message_factory(
        message_type="dm",
        sender_handle="dm-user-1",
        body="Cho mình xin giá",
    )

    lead = service.capture_from_message(message)
    message.refresh_from_db()

    assert lead is not None
    assert message.lead_id == lead.id
    assert lead.source_type == InboxLead.SourceType.DM
    assert lead.message_count == 1


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_capture_comment_requires_buyer_intent_keyword(inbox_message_factory):
    service = LeadCaptureService()
    message = inbox_message_factory(
        message_type="comment",
        sender_handle="comment-user-1",
        body="bài viết hay quá",
    )

    lead = service.capture_from_message(message)
    message.refresh_from_db()

    assert lead is None
    assert message.lead_id is None


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_capture_dedupes_sender_and_increments_message_count(inbox_message_factory):
    service = LeadCaptureService()
    first = inbox_message_factory(
        platform_message_id="dm-1",
        message_type="dm",
        sender_handle="same-sender",
        body="Giá sao shop?",
        received_at=timezone.now() - timedelta(minutes=10),
    )
    second = inbox_message_factory(
        platform_message_id="dm-2",
        message_type="dm",
        sender_handle="same-sender",
        body="Tư vấn giúp mình",
        received_at=timezone.now(),
    )

    lead_one = service.capture_from_message(first)
    lead_two = service.capture_from_message(second)
    lead_one.refresh_from_db()

    assert lead_two.id == lead_one.id
    assert lead_one.message_count == 2
    assert lead_one.messages.count() == 2


@pytest.mark.django_db
@override_settings(FEATURE_FACEBOOK_CRM_LITE=True)
def test_manual_convert_enriches_contact_and_actor(inbox_message_factory, inbox_manager_user):
    service = LeadCaptureService()
    message = inbox_message_factory(message_type="comment", sender_handle="manual-sender", body="xin giá")

    lead = service.manual_convert(
        message=message,
        payload={
            "sender_name": "Nguyen Van B",
            "phone": "+84901234567",
            "email": "lead@example.com",
            "note": "Interested in package A",
        },
        actor=inbox_manager_user,
    )
    message.refresh_from_db()

    assert message.lead_id == lead.id
    assert lead.source_type == InboxLead.SourceType.MANUAL
    assert lead.phone == "+84901234567"
    assert lead.email == "lead@example.com"
    assert lead.extra.get("last_manual_note") == "Interested in package A"
    assert lead.extra.get("last_manual_actor_id") == str(inbox_manager_user.id)
