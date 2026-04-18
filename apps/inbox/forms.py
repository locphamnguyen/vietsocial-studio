"""Forms for the Unified Social Inbox."""

from django import forms

from .models import InboxLead, InboxMessage, InboxSLAConfig, SavedReply


class ReplyForm(forms.Form):
    body = forms.CharField(
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Write a reply...",
                "class": "form-input w-full",
            }
        ),
    )


class InternalNoteForm(forms.Form):
    body = forms.CharField(
        widget=forms.Textarea(
            attrs={
                "rows": 2,
                "placeholder": "Add an internal note...",
                "class": "form-input w-full",
            }
        ),
    )


class AssignForm(forms.Form):
    assigned_to = forms.UUIDField(required=False)


class StatusForm(forms.Form):
    status = forms.ChoiceField(choices=InboxMessage.Status.choices)


class SentimentForm(forms.Form):
    sentiment = forms.ChoiceField(choices=InboxMessage.Sentiment.choices)


class BulkActionForm(forms.Form):
    message_ids = forms.CharField()
    action = forms.ChoiceField(
        choices=[
            ("mark_read", "Mark as Read"),
            ("resolve", "Resolve"),
            ("archive", "Archive"),
            ("assign", "Assign"),
        ]
    )
    value = forms.CharField(required=False)

    def clean_message_ids(self):
        raw = self.cleaned_data["message_ids"]
        return [mid.strip() for mid in raw.split(",") if mid.strip()]


class SavedReplyForm(forms.ModelForm):
    class Meta:
        model = SavedReply
        fields = ["title", "body"]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": "form-input w-full",
                    "placeholder": "Reply title",
                }
            ),
            "body": forms.Textarea(
                attrs={
                    "class": "form-input w-full",
                    "rows": 4,
                    "placeholder": "Reply body. Use {sender_name}, {account_name}, {post_url} for variables.",
                }
            ),
        }


class LeadConvertForm(forms.Form):
    sender_name = forms.CharField(required=False, max_length=255)
    phone = forms.CharField(required=False, max_length=40)
    email = forms.EmailField(required=False)
    note = forms.CharField(required=False, max_length=1000)

    def clean_phone(self):
        phone = self.cleaned_data.get("phone", "").strip()
        if not phone:
            return ""
        normalized = phone.replace(" ", "").replace(".", "")
        if normalized.startswith("+"):
            digits = normalized[1:]
            if not digits.isdigit():
                raise forms.ValidationError("Phone must contain digits only after '+'.")
            return normalized
        if not normalized.isdigit() or not normalized.startswith("0"):
            raise forms.ValidationError("Phone must start with 0 or + and contain digits.")
        return normalized


class LeadStageForm(forms.Form):
    stage = forms.ChoiceField(choices=InboxLead.Stage.choices)


class LeadAssignForm(forms.Form):
    assigned_to = forms.UUIDField(required=False)


class LeadFilterForm(forms.Form):
    stage = forms.ChoiceField(required=False, choices=[("", "All stages"), *InboxLead.Stage.choices])
    assignee = forms.UUIDField(required=False)
    source_type = forms.ChoiceField(required=False, choices=[("", "All sources"), *InboxLead.SourceType.choices])
    account = forms.UUIDField(required=False)


class SLAConfigForm(forms.ModelForm):
    class Meta:
        model = InboxSLAConfig
        fields = ["target_response_minutes", "is_active", "auto_resolve_on_reply"]
        widgets = {
            "target_response_minutes": forms.NumberInput(
                attrs={
                    "class": "form-input w-full",
                    "min": 1,
                }
            ),
        }
