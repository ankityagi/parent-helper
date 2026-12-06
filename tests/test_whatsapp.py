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


def media_client(file_size: int, body: bytes) -> WhatsAppClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "graph.facebook.com":
            return httpx.Response(
                200,
                json={
                    "url": "https://lookaside.fbsbx.com/media/abc",
                    "mime_type": "application/pdf",
                    "file_size": file_size,
                },
            )
        assert request.headers["authorization"] == "Bearer token"
        return httpx.Response(200, content=body)

    return WhatsAppClient(
        "token", "555", "v23.0", http=httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_download_media_returns_bytes_in_memory() -> None:
    media = media_client(4, b"%PDF").download_media("media-1", max_bytes=10)
    assert media.data == b"%PDF"
    assert media.mime_type == "application/pdf"


def test_download_media_refuses_big_files_up_front_and_mid_stream() -> None:
    import pytest

    from app.whatsapp import MediaTooLarge

    with pytest.raises(MediaTooLarge):
        media_client(11, b"x").download_media("media-1", max_bytes=10)
    with pytest.raises(MediaTooLarge):  # Meta under-reported the size
        media_client(1, b"x" * 11).download_media("media-1", max_bytes=10)


def test_captions_and_filenames_are_parsed() -> None:
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": "919800000001",
                                    "id": "wamid.img",
                                    "type": "image",
                                    "image": {
                                        "id": "m",
                                        "mime_type": "image/jpeg",
                                        "caption": "Mummy ka PAN",
                                    },
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    [message] = parse_messages(payload)
    assert message.caption == "Mummy ka PAN"
    assert message.mime_type == "image/jpeg"


def recording_client(seen: list[httpx.Request]) -> WhatsAppClient:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "up-1"})
        return httpx.Response(200, json={"messages": [{"id": "wamid.out"}]})

    return WhatsAppClient(
        "token", "555", "v23.0", http=httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_send_buttons_builds_reply_buttons() -> None:
    import json

    seen: list[httpx.Request] = []
    recording_client(seen).send_buttons(
        "91", "Remind you?", [("remind:yes:Dates!G2:G2", "Yes, remind me please now")]
    )
    body = json.loads(seen[0].content)
    button = body["interactive"]["action"]["buttons"][0]["reply"]
    assert button == {"id": "remind:yes:Dates!G2:G2", "title": "Yes, remind me pleas"}


def test_send_document_uploads_then_sends() -> None:
    import json

    seen: list[httpx.Request] = []
    recording_client(seen).send_document("91", b"%PDF", "application/pdf", "LIC.pdf")
    assert str(seen[0].url) == "https://graph.facebook.com/v23.0/555/media"
    body = json.loads(seen[1].content)
    assert body["document"] == {"id": "up-1", "filename": "LIC.pdf"}


def test_button_replies_are_parsed() -> None:
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": "91",
                                    "id": "w",
                                    "type": "interactive",
                                    "interactive": {
                                        "type": "button_reply",
                                        "button_reply": {"id": "remind:no:x"},
                                    },
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    [message] = parse_messages(payload)
    assert message.button_id == "remind:no:x"


def test_send_template_body_parameters() -> None:
    import json

    seen: list[httpx.Request] = []
    recording_client(seen).send_template("91", "doc_filed", "hi", ["Ankit", "LIC", "Ramesh"])
    body = json.loads(seen[0].content)
    assert body["template"]["name"] == "doc_filed"
    assert body["template"]["language"] == {"code": "hi"}
    params = body["template"]["components"][0]["parameters"]
    assert [p["text"] for p in params] == ["Ankit", "LIC", "Ramesh"]
