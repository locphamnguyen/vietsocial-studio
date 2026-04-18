"""Backfill leads from existing inbox messages."""

from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.inbox.models import InboxMessage
from apps.inbox.services import LeadCaptureService


class Command(BaseCommand):
    help = "Backfill CRM-lite leads from historical inbox messages."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7, help="Number of days to inspect (default: 7).")
        parser.add_argument("--workspace-id", type=str, default="", help="Only process one workspace UUID.")
        parser.add_argument("--dry-run", action="store_true", help="Count candidate messages without writing leads.")

    def handle(self, *args, **options):
        days = options["days"]
        workspace_id = (options["workspace_id"] or "").strip()
        dry_run = bool(options["dry_run"])

        if days < 1:
            raise CommandError("--days must be >= 1")

        since = timezone.now() - timedelta(days=days)
        qs = InboxMessage.objects.select_related("social_account", "workspace", "lead").filter(
            social_account__platform="facebook",
            received_at__gte=since,
        )
        if workspace_id:
            qs = qs.filter(workspace_id=workspace_id)

        service = LeadCaptureService()
        created_or_linked = 0
        skipped = 0
        failed = 0

        for message in qs.iterator(chunk_size=200):
            try:
                if dry_run:
                    if message.lead_id:
                        skipped += 1
                    else:
                        candidate = service._should_auto_capture(message)
                        created_or_linked += 1 if candidate else 0
                        skipped += 0 if candidate else 1
                    continue

                lead = service.capture_from_message(message)
                if lead is None:
                    skipped += 1
                else:
                    created_or_linked += 1
            except Exception as exc:
                failed += 1
                self.stderr.write(f"[ERROR] message={message.id}: {exc}")

        mode = "dry-run" if dry_run else "write"
        self.stdout.write(
            self.style.SUCCESS(
                f"Lead backfill complete ({mode}) - candidates_or_linked={created_or_linked} skipped={skipped} failed={failed}"
            )
        )
