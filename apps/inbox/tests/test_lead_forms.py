import pytest

from apps.inbox.forms import LeadConvertForm, LeadStageForm


@pytest.mark.django_db
def test_lead_convert_form_accepts_vietnam_phone_formats():
    form_local = LeadConvertForm(
        data={
            "sender_name": "Lead A",
            "phone": "0901 234 567",
            "email": "lead-a@example.com",
            "note": "ok",
        }
    )
    form_intl = LeadConvertForm(
        data={
            "sender_name": "Lead B",
            "phone": "+84 901234567",
            "email": "lead-b@example.com",
            "note": "ok",
        }
    )

    assert form_local.is_valid() is True
    assert form_local.cleaned_data["phone"] == "0901234567"

    assert form_intl.is_valid() is True
    assert form_intl.cleaned_data["phone"] == "+84901234567"


@pytest.mark.django_db
def test_lead_convert_form_rejects_invalid_phone():
    form = LeadConvertForm(
        data={
            "sender_name": "Lead",
            "phone": "abc123",
            "email": "lead@example.com",
            "note": "bad",
        }
    )

    assert form.is_valid() is False
    assert "phone" in form.errors


@pytest.mark.django_db
def test_lead_stage_form_rejects_invalid_stage_value():
    form = LeadStageForm(data={"stage": "closed"})

    assert form.is_valid() is False
    assert "stage" in form.errors
