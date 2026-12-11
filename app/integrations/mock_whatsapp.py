"""Mock WhatsApp sender. Only logs; never performs network I/O."""
import logging
import uuid
from typing import Literal

from pydantic import BaseModel

logger = logging.getLogger(__name__)


class MockSendResult(BaseModel):
    message_id: str
    status: Literal["mock_sent"] = "mock_sent"


def mask_phone(phone: str) -> str:
    """Keep only the last 4 digits; phone numbers are personal data."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    return "***" + digits[-4:] if digits else "***"


def send_whatsapp_message(phone: str, text: str) -> MockSendResult:
    # MOCK: replaced by the WhatsApp Business Cloud API:
    #   POST https://graph.facebook.com/v{N}/{phone_number_id}/messages
    #   body {"messaging_product": "whatsapp", "to": phone, "type": "text", "text": {"body": text}}
    # This mock only logs (with the phone masked) and returns a fake message id.
    message_id = f"mock-{uuid.uuid4()}"
    logger.info("MOCK WhatsApp send", extra={"to": mask_phone(phone), "chars": len(text),
                                              "message_id": message_id})
    return MockSendResult(message_id=message_id)
