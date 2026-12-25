"""The Bedrock reader against botocore's Stubber: the exact Converse requests it sends, and
what it does with each kind of answer. No AWS account is used."""

from collections.abc import Iterator
from typing import Any

import pytest
from botocore.stub import ANY, Stubber

from receipt_lens import aws
from receipt_lens.config import AppConfig
from receipt_lens.photo_check import ModelPhoto
from receipt_lens.reader.base import ReaderBroken, ReaderBusy, ReaderFailed
from receipt_lens.reader.bedrock import BedrockReader
from receipt_lens.reader.prompt import TOOL_NAME

PHOTO = ModelPhoto(data=b"\xff\xd8\xffphoto", format="jpeg", width=10, height=10)
GOOD = {
    "is_bill": True,
    "bill_count": 1,
    "shop_name": "Nandini Fruits",
    "date_text": "22/12/2026",
    "currency": "INR",
    "currency_sure": True,
    "items": [{"description": "Bananas", "quantity": "1 dozen", "amount": "60.00"}],
    "adjustments": [],
    "total_text": "60.00",
    "category": "Groceries",
    "quality": [],
}


def reply(content: list[dict[str, Any]], tokens: tuple[int, int] = (1000, 200)) -> dict[str, Any]:
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": "tool_use",
        "usage": {"inputTokens": tokens[0], "outputTokens": tokens[1], "totalTokens": sum(tokens)},
        "metrics": {"latencyMs": 900},
    }


def tool(answer: dict[str, Any], use_id: str = "t1") -> dict[str, Any]:
    return {"toolUse": {"toolUseId": use_id, "name": TOOL_NAME, "input": answer}}


def expected(config: AppConfig) -> dict[str, Any]:
    return {
        "modelId": config.model_id,
        "system": ANY,
        "messages": ANY,
        "toolConfig": {
            "tools": [
                {"toolSpec": {"name": TOOL_NAME, "description": ANY, "inputSchema": {"json": ANY}}}
            ],
            "toolChoice": {"tool": {"name": TOOL_NAME}}
            if config.tool_choice == "tool"
            else {"any": {}},
        },
        "inferenceConfig": {"maxTokens": config.max_output_tokens, "temperature": 0},
    }


@pytest.fixture
def stub() -> Iterator[Stubber]:
    aws.reset()
    stubber = Stubber(aws.clients().bedrock)
    with stubber:
        yield stubber
    stubber.assert_no_pending_responses()
    aws.reset()


def test_a_valid_form_first_time(stub: Stubber) -> None:
    config = AppConfig()
    stub.add_response("converse", reply([tool(GOOD)]), expected(config))
    result = BedrockReader(config).read(b"original", PHOTO)
    assert result.answer.shop_name == "Nandini Fruits"
    assert (result.input_tokens, result.output_tokens, result.attempts) == (1000, 200, 1)
    assert result.model_id == "global.amazon.nova-2-lite-v1:0"


def test_tool_choice_any_is_a_setting(stub: Stubber) -> None:
    config = AppConfig(tool_choice="any")
    stub.add_response("converse", reply([tool(GOOD)]), expected(config))
    assert BedrockReader(config).read(b"original", PHOTO).attempts == 1


def test_an_invalid_form_is_sent_back_once_with_what_was_wrong(stub: Stubber) -> None:
    config = AppConfig()
    stub.add_response("converse", reply([tool({**GOOD, "total_text": "sixty"})]), expected(config))
    stub.add_response("converse", reply([tool(GOOD, "t2")], (1100, 210)), expected(config))
    result = BedrockReader(config).read(b"original", PHOTO)
    assert result.attempts == 2
    assert (result.input_tokens, result.output_tokens) == (2100, 410)


def test_the_re_ask_carries_a_tool_result_marked_as_an_error() -> None:
    config = AppConfig()
    aws.reset()
    client = aws.clients().bedrock
    sent: list[dict[str, Any]] = []

    def capture(**kwargs: Any) -> None:
        sent.append(kwargs["params"])

    client.meta.events.register("provide-client-params.bedrock-runtime.Converse", capture)
    with Stubber(client) as stubber:
        stubber.add_response("converse", reply([tool({**GOOD, "items": "none"})]))
        stubber.add_response("converse", reply([tool(GOOD, "t2")]))
        BedrockReader(config).read(b"original", PHOTO)
    second = sent[1]["messages"]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    result = second[2]["content"][0]["toolResult"]
    assert (result["toolUseId"], result["status"]) == ("t1", "error")
    assert "items" in result["content"][0]["text"]
    assert second[0]["content"][0]["image"] == {"format": "jpeg", "source": {"bytes": PHOTO.data}}
    aws.reset()


def test_no_tool_call_is_asked_for_again(stub: Stubber) -> None:
    config = AppConfig()
    stub.add_response("converse", reply([{"text": "Here is the bill..."}]), expected(config))
    stub.add_response("converse", reply([tool(GOOD)]), expected(config))
    assert BedrockReader(config).read(b"original", PHOTO).attempts == 2


def test_two_invalid_forms_fail(stub: Stubber) -> None:
    config = AppConfig()
    bad = {**GOOD, "bill_count": -1}
    stub.add_response("converse", reply([tool(bad)]), expected(config))
    stub.add_response("converse", reply([tool(bad, "t2")]), expected(config))
    with pytest.raises(ReaderFailed, match="bill_count"):
        BedrockReader(config).read(b"original", PHOTO)


@pytest.mark.parametrize(
    "code", ["ThrottlingException", "ServiceUnavailableException", "ModelNotReadyException"]
)
def test_a_busy_service_is_waited_for(stub: Stubber, code: str) -> None:
    stub.add_client_error("converse", service_error_code=code, http_status_code=429)
    with pytest.raises(ReaderBusy):
        BedrockReader(AppConfig()).read(b"original", PHOTO)


@pytest.mark.parametrize(
    "code", ["AccessDeniedException", "ValidationException", "ResourceNotFoundException"]
)
def test_a_model_that_cannot_be_called_needs_a_person(stub: Stubber, code: str) -> None:
    stub.add_client_error("converse", service_error_code=code, http_status_code=400)
    with pytest.raises(ReaderBroken):
        BedrockReader(AppConfig()).read(b"original", PHOTO)
