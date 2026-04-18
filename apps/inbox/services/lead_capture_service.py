"""Lead capture service for Inbox CRM-lite."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import unicodedata

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.inbox.models import InboxLead, InboxMessage

logger = logging.getLogger(__name__)

DEFAULT_VI_KEYWORDS = [
    "ib",
    "inbox",
    "gia",
    "bao nhieu",
    "tu van",
    "mua",
    "dang ky",
    "lien he",
    "sdt",
]


class LeadCaptureService:
    """Capture and dedupe inbox messages into CRM-lite leads."""

    def _feature_enabled(self) -> bool:
        setting_flag = getattr(settings, "FEATURE_FACEBOOK_CRM_LITE", None)
        if setting_flag is not None:
            return bool(setting_flag)
        return os.getenv("FEATURE_FACEBOOK_CRM_LITE", "false").strip().lower() in {"1", "true", "yes", "on"}

    def _normalize_text(self, value: str) -> str:
        stripped = (value or "").strip().lower()
        normalized = unicodedata.normalize("NFD", stripped)
        no_diacritics = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
        return re.sub(r"\s+", " ", no_diacritics)

    def _keywords_vi(self) -> list[str]:
        raw = getattr(settings, "FACEBOOK_LEAD_KEYWORDS_VI", None)
        if raw is None:
            raw = os.getenv("FACEBOOK_LEAD_KEYWORDS_VI", "")
        if isinstance(raw, str):
            items = [self._normalize_text(item) for item in raw.split(",") if item.strip()]
            return items or DEFAULT_VI_KEYWORDS
        if isinstance(raw, (list, tuple)):
            items = [self._normalize_text(str(item)) for item in raw if str(item).strip()]
            return items or DEFAULT_VI_KEYWORDS
        return DEFAULT_VI_KEYWORDS

    def is_buyer_intent_comment(self, body: str) -> bool:
        text = self._normalize_text(body)
        if not text:
            return False
        return any(keyword in text for keyword in self._keywords_vi())

    def build_lead_key(self, message: InboxMessage, override_sender_id: str = "") -> str:
        sender_platform_id = (override_sender_id or "").strip() or (message.sender_handle or "").strip()
        platform = message.social_account.platform
        if sender_platform_id:
            return f"{platform}:{sender_platform_id}"

        fallback_payload = "|".join(
            [
                self._normalize_text(message.sender_name),
                self._normalize_text(message.sender_handle),
                str(message.social_account_id),
            ]
        )
        fallback_hash = hashlib.sha256(fallback_payload.encode("utf-8")).hexdigest()[:24]
        return f"{platform}:fallback:{fallback_hash}"

    def _should_auto_capture(self, message: InboxMessage) -> bool:
        if message.social_account.platform != "facebook":
            return False
        if message.message_type == InboxMessage.MessageType.DM:
            return True
        if message.message_type == InboxMessage.MessageType.COMMENT:
            return self.is_buyer_intent_comment(message.body)
        return False

    def _upsert_lead(self, message: InboxMessage, source_type: str, payload: dict | None = None) -> InboxLead:
        payload = payload or {}
        lead_key = self.build_lead_key(message)
        sender_platform_id = (message.sender_handle or "").strip()
        sender_name = (payload.get("sender_name") or message.sender_name or "").strip()
        sender_handle = (message.sender_handle or "").strip()
        now = timezone.now()

        defaults = {
            "social_account": message.social_account,
            "platform": message.social_account.platform,
            "sender_platform_id": sender_platform_id,
            "sender_name": sender_name,
            "sender_handle": sender_handle,
            "source_type": source_type,
            "first_message_at": message.received_at,
            "last_activity_at": message.received_at,
            "message_count": 1,
            "extra": {},
        }

        if "fallback" in lead_key:
            defaults["extra"] = {"fallback_key": True}

        for key in ("phone", "email"):
            if payload.get(key):
                defaults[key] = str(payload[key]).strip()

        note = str(payload.get("note") or "").strip()
        if note:
            defaults["extra"] = {
                **defaults["extra"],
                "last_manual_note": note,
                "last_manual_note_at": now.isoformat(),
            }

        try:
            with transaction.atomic():
                lead, created = InboxLead.objects.get_or_create(
                    workspace=message.workspace,
                    lead_key=lead_key,
                    defaults=defaults,
                )
        except IntegrityError:
            logger.info("lead_capture_collision workspace=%s lead_key=%s", message.workspace_id, lead_key)
            lead = InboxLead.objects.get(workspace=message.workspace, lead_key=lead_key)
            created = False

        update_fields: list[str] = []
        if not created:
            if not lead.social_account_id:
                lead.social_account = message.social_account
                update_fields.append("social_account")
            if not lead.sender_platform_id and sender_platform_id:
                lead.sender_platform_id = sender_platform_id
                update_fields.append("sender_platform_id")
            if sender_name and not lead.sender_name:
                lead.sender_name = sender_name
                update_fields.append("sender_name")
            if sender_handle and not lead.sender_handle:
                lead.sender_handle = sender_handle
                update_fields.append("sender_handle")
            if payload.get("phone") and not lead.phone:
                lead.phone = str(payload["phone"]).strip()
                update_fields.append("phone")
            if payload.get("email") and not lead.email:
                lead.email = str(payload["email"]).strip()
                update_fields.append("email")
            if message.received_at > lead.last_activity_at:
                lead.last_activity_at = message.received_at
                update_fields.append("last_activity_at")
            if message.received_at < lead.first_message_at:
                lead.first_message_at = message.received_at
                update_fields.append("first_message_at")

        if message.lead_id != lead.id:
            if not created:
                linked_count = InboxMessage.objects.filter(lead=lead).count()
                lead.message_count = linked_count + 1
                update_fields.append("message_count")
            message.lead = lead
            message.save(update_fields=["lead"])

        if update_fields:
            lead.save(update_fields=list(set(update_fields + ["updated_at"])))

        if created:
            logger.info("lead_capture_created message=%s lead=%s", message.id, lead.id)
        else:
            logger.info("lead_capture_updated message=%s lead=%s", message.id, lead.id)

        if message.lead_id == lead.id and not created:
            linked_count = InboxMessage.objects.filter(lead=lead).count()
            if lead.message_count != linked_count:
                lead.message_count = linked_count
                lead.save(update_fields=["message_count", "updated_at"])

        return lead

    def capture_from_message(self, message: InboxMessage) -> InboxLead | None:
        if not self._feature_enabled():
            logger.debug("lead_capture_skipped reason=feature_disabled message=%s", message.id)
            return None
        if message.lead_id:
            logger.debug("lead_capture_skipped reason=already_linked message=%s", message.id)
            return message.lead
        if not self._should_auto_capture(message):
            logger.debug("lead_capture_skipped reason=rule_not_matched message=%s", message.id)
            return None

        source_type = (
            InboxLead.SourceType.DM if message.message_type == InboxMessage.MessageType.DM else InboxLead.SourceType.COMMENT
        )
        return self._upsert_lead(message=message, source_type=source_type)

    def manual_convert(self, message: InboxMessage, payload: dict, actor=None) -> InboxLead:
        if not self._feature_enabled():
            raise ValueError("CRM-lite feature is disabled.")
        if message.social_account.platform != "facebook":
            raise ValueError("Manual lead conversion is currently supported only for Facebook messages.")

        lead = self._upsert_lead(message=message, source_type=InboxLead.SourceType.MANUAL, payload=payload)
        if actor:
            extra = dict(lead.extra or {})
            extra["last_manual_actor_id"] = str(getattr(actor, "id", ""))
            lead.extra = extra
            lead.save(update_fields=["extra", "updated_at"])
        return lead
