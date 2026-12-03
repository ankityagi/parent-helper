import hashlib
import hmac

import httpx

from app.whatsapp import WhatsAppClient, parse_messages, verify_signature


def test_signature_check() -> None:
    body = b'{"a":1}'
    good = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
    assert verify_signature("s", body, good)
    assert not verify_signature("s", body + b" ", good)
    assert not verify_signature("s", body, None)
    assert not verify_signature("s", body, "md5=abc")


def test_document_messages_carry_their_media_id() -> None:
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": "919800000001",
                                    "id": "wamid.doc",
                                    "type": "document",
                                    "document": {"id": "media-9", "mime_type": "application/pdf"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    [message] = parse_messages(payload)
    assert message.type == "document"
    assert message.media_id == "media-9"
    assert message.text is None


def test_send_text_posts_to_the_cloud_api() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"messages": [{"id": "wamid.out"}]})

    client = WhatsAppClient(
        "token", "555", "v23.0", http=httpx.Client(transport=httpx.MockTransport(handler))
    )
    client.send_text("919800000001", "hello")
    assert str(seen[0].url) == "https://graph.facebook.com/v23.0/555/messages"
    assert seen[0].headers["authorization"] == "Bearer token"
