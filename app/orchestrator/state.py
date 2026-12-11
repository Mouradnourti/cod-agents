from enum import Enum
from typing import Any, TypedDict


class RequestType(str, Enum):
    new_product = "new_product"
    generate_ad_copy = "generate_ad_copy"
    analyze_campaign = "analyze_campaign"
    handle_whatsapp_message = "handle_whatsapp_message"


# error_type values: refusal | llm_error | validation | no_data | internal | unknown_request
ERROR_TYPES = ("refusal", "llm_error", "validation", "no_data", "internal", "unknown_request")


class OrchestratorState(TypedDict, total=False):
    run_id: str
    # DECISION: kept as the plain string value (not the enum member) so the checkpointer
    # serialises it trivially and unknown values can reach the `reject` node.
    request_type: str
    payload: dict[str, Any]
    result: dict[str, Any] | None
    status: str
    error: str | None
    error_type: str | None
