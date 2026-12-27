"""Sending a household's reminders, the part that thaw reminders and freezer reminders share: who gets them, the
sending, and removing devices that are gone. What a reminder says, and that it is sent once, is up to each kind."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Sequence

from app.clerk import ClerkClientProtocol, ClerkError
from app.repositories.protocols import PushSubscriptionRepositoryProtocol, ReminderPreferenceRepositoryProtocol
from app.services.web_push import PushMessage, PushOutcome, PushSenderProtocol

logger = logging.getLogger(__name__)

# A word with two capitals in a row (BBQ-sås) keeps its capitals; other names are written in lower case, mid-sentence.
_ACRONYM = re.compile(r"[A-ZÅÄÖ]{2}")


def spoken_name(name: str) -> str:
    """An ingredient's name as a push writes it in a sentence."""
    return " ".join(word if _ACRONYM.search(word) else word.lower() for word in name.split())


class ReminderPush:
    def __init__(
        self,
        kind: str,
        preferences: ReminderPreferenceRepositoryProtocol,
        push_repo: PushSubscriptionRepositoryProtocol,
        clerk: ClerkClientProtocol,
        sender: PushSenderProtocol,
    ) -> None:
        """`kind` is what the log calls these reminders, such as `Thaw reminders`."""
        self._kind = kind
        self._preferences = preferences
        self._push = push_repo
        self._clerk = clerk
        self._sender = sender

    async def deliver(self, household_id: str, messages: Sequence[PushMessage]) -> None:
        """Push each message to every device of every member who hasn't switched these reminders off. Devices the push
        service says are gone are deleted. The sends run at the same time, each with its own timeout, so a slow push
        service holds up no other."""
        if not messages:
            return
        by_user = await self._push.list_by_user(household_id)
        saved = await self._preferences.preferences(list(by_user))
        recipients = [user for user in by_user if saved.get(user, True) and await self._is_member(household_id, user)]
        subscriptions = [subscription for user in recipients for subscription in by_user[user]]
        if not subscriptions:
            logger.info("%s have no devices | household=%s reminders=%d", self._kind, household_id, len(messages))
            return
        results = await asyncio.gather(*(self._sender.send_many(subscriptions, message) for message in messages))
        gone = {
            subscription.id
            for outcomes in results
            for subscription, outcome in zip(subscriptions, outcomes, strict=True)
            if outcome is PushOutcome.GONE
        }
        await self._push.delete(sorted(gone))
        logger.info(
            "%s sent | household=%s reminders=%d devices=%d sent=%d removed=%d failed=%d",
            self._kind,
            household_id,
            len(messages),
            len(subscriptions),
            sum(outcomes.count(PushOutcome.SENT) for outcomes in results),
            len(gone),
            sum(outcomes.count(PushOutcome.FAILED) for outcomes in results),
        )

    async def _is_member(self, household_id: str, user_id: str) -> bool:
        """Whether the subscribed user is still in the household. If Clerk can't say, they are: a missed reminder is
        worse than one to someone who just left."""
        try:
            return await self._clerk.is_member(household_id, user_id)
        except ClerkError:
            logger.warning("%s: Clerk couldn't say if a recipient is a member | household=%s", self._kind, household_id)
            return True
