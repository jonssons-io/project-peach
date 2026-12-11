"""VAPID key helpers."""

import pytest

from app.vapid import b64url_decode, generate_key_pair, private_key_from_b64, public_key_b64


def test_generated_pair_is_base64url_raw_keys():
    private_key, public_key = generate_key_pair()

    assert len(b64url_decode(private_key)) == 32
    raw_public = b64url_decode(public_key)
    assert len(raw_public) == 65 and raw_public[0] == 0x04
    assert "=" not in private_key + public_key


def test_public_key_is_derived_from_private_key():
    private_key, public_key = generate_key_pair()

    assert public_key_b64(private_key_from_b64(private_key)) == public_key


@pytest.mark.parametrize("bad", ["", "not base64 at all!", "AAAA", "A" * 60])
def test_private_key_that_is_not_32_bytes_is_refused(bad):
    with pytest.raises(ValueError):
        private_key_from_b64(bad)
