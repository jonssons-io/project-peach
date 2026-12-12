"""The Svix signature on Clerk webhooks (app/clerk_webhook.py)."""

import pytest

from app.clerk_webhook import TOLERANCE_SECONDS, WebhookSignatureError, sign, signing_key, verify

# Svix's own test vector (docs.svix.com, "Verifying payloads manually"), also checked against the svix package.
SVIX_SECRET = "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw"
SVIX_ID = "msg_p5jXN8AQM9LWM0D4loKWxJek"
SVIX_TIMESTAMP = "1614265330"
SVIX_BODY = b'{"test": 2432232314}'
SVIX_SIGNATURE = "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE="

KEY = signing_key(SVIX_SECRET)
NOW = int(SVIX_TIMESTAMP)


def _headers(signature: str = SVIX_SIGNATURE, **changes: str) -> dict[str, str]:
    return {"svix-id": SVIX_ID, "svix-timestamp": SVIX_TIMESTAMP, "svix-signature": signature} | changes


def test_svix_test_vector_is_signed_and_verified():
    assert f"v1,{sign(KEY, SVIX_ID, SVIX_TIMESTAMP, SVIX_BODY)}" == SVIX_SIGNATURE
    verify(KEY, _headers(), SVIX_BODY, now=NOW)


def test_any_one_of_several_signatures_may_match():
    # While a secret is rotated, Svix sends a signature for each, space-separated.
    verify(KEY, _headers(f"v1,bm90IGl0 v2,whatever {SVIX_SIGNATURE}"), SVIX_BODY, now=NOW)


@pytest.mark.parametrize(
    "headers",
    [
        _headers("v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OF="),
        _headers(SVIX_SIGNATURE.replace("v1,", "v2,")),
        _headers(SVIX_SIGNATURE.removeprefix("v1,")),
        _headers(**{"svix-id": "msg_another"}),
    ],
)
def test_a_signature_that_doesnt_match_is_refused(headers):
    with pytest.raises(WebhookSignatureError, match="Invalid webhook signature."):
        verify(KEY, headers, SVIX_BODY, now=NOW)


def test_a_changed_body_is_refused():
    with pytest.raises(WebhookSignatureError, match="Invalid webhook signature."):
        verify(KEY, _headers(), b'{"test": 2432232315}', now=NOW)


def test_another_secret_is_refused():
    other = signing_key("whsec_dW5pdC10ZXN0LXdlYmhvb2stc2VjcmV0")
    with pytest.raises(WebhookSignatureError, match="Invalid webhook signature."):
        verify(other, _headers(), SVIX_BODY, now=NOW)


@pytest.mark.parametrize("missing", ["svix-id", "svix-timestamp", "svix-signature"])
def test_missing_headers_are_refused(missing):
    headers = {k: v for k, v in _headers().items() if k != missing}
    with pytest.raises(WebhookSignatureError, match="Missing webhook signature headers."):
        verify(KEY, headers, SVIX_BODY, now=NOW)


@pytest.mark.parametrize("offset", [-TOLERANCE_SECONDS - 1, TOLERANCE_SECONDS + 1])
def test_a_timestamp_more_than_five_minutes_away_is_refused(offset):
    with pytest.raises(WebhookSignatureError, match="too far"):
        verify(KEY, _headers(), SVIX_BODY, now=NOW + offset)


@pytest.mark.parametrize("offset", [-TOLERANCE_SECONDS, TOLERANCE_SECONDS])
def test_a_timestamp_within_five_minutes_is_accepted(offset):
    verify(KEY, _headers(), SVIX_BODY, now=NOW + offset)


def test_a_timestamp_that_isnt_a_number_is_refused():
    with pytest.raises(WebhookSignatureError, match="Invalid webhook timestamp."):
        verify(KEY, _headers(**{"svix-timestamp": "yesterday"}), SVIX_BODY, now=NOW)
