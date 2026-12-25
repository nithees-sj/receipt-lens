"""Read a bill with Amazon Bedrock's Converse API, forcing the record_bill tool."""

import time
from typing import Any

from botocore.exceptions import ClientError
from pydantic import ValidationError

from receipt_lens.aws import clients
from receipt_lens.config import AppConfig
from receipt_lens.photo_check import ModelPhoto
from receipt_lens.reader.base import ReaderBroken, ReaderBusy, ReaderFailed, ReadResult
from receipt_lens.reader.prompt import SYSTEM, TOOL_NAME, USER_TEXT, tool_config
from receipt_lens.reader.schema import ReadAnswer

BUSY = {
    "ThrottlingException",
    "ServiceUnavailableException",
    "ModelNotReadyException",
    "InternalServerException",
    "ModelTimeoutException",
    "ServiceQuotaExceededException",
}


def _tool_use(response: dict[str, Any]) -> dict[str, Any] | None:
    for block in response["output"]["message"]["content"]:
        if "toolUse" in block and block["toolUse"].get("name") == TOOL_NAME:
            tool_use: dict[str, Any] = block["toolUse"]
            return tool_use
    return None


class BedrockReader:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def _converse(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        try:
            response: dict[str, Any] = clients().bedrock.converse(  # type: ignore[assignment]
                modelId=self.config.model_id,
                system=[{"text": SYSTEM}],
                messages=messages,  # type: ignore[arg-type]
                toolConfig=tool_config(self.config.tool_choice),  # type: ignore[arg-type]
                inferenceConfig={"maxTokens": self.config.max_output_tokens, "temperature": 0},
            )
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "")
            if code in BUSY:
                raise ReaderBusy(code) from error
            raise ReaderBroken(code) from error
        return response

    def read(self, original: bytes, photo: ModelPhoto) -> ReadResult:
        started = time.monotonic()
        messages: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": [
                    {"image": {"format": photo.format, "source": {"bytes": photo.data}}},
                    {"text": USER_TEXT},
                ],
            }
        ]
        input_tokens = output_tokens = 0
        problem = "no tool call"
        for attempt in (1, 2):
            response = self._converse(messages)
            usage = response.get("usage", {})
            input_tokens += int(usage.get("inputTokens", 0))
            output_tokens += int(usage.get("outputTokens", 0))
            tool_use = _tool_use(response)
            if tool_use is not None:
                try:
                    answer = ReadAnswer.model_validate(tool_use.get("input", {}))
                except ValidationError as error:
                    problem = "; ".join(
                        f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:10]
                    )
                else:
                    return ReadResult(
                        answer=answer,
                        model_id=self.config.model_id,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        latency_ms=round((time.monotonic() - started) * 1000),
                        attempts=attempt,
                    )
            if attempt == 2:
                break
            # One re-ask: show the model what was wrong with its form.
            messages.append(response["output"]["message"])
            if tool_use is not None:
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "toolResult": {
                                    "toolUseId": tool_use["toolUseId"],
                                    "content": [
                                        {
                                            "text": f"The form was not valid: {problem}. Call record_bill again."
                                        }
                                    ],
                                    "status": "error",
                                }
                            }
                        ],
                    }
                )
            else:
                messages.append(
                    {"role": "user", "content": [{"text": "Call the record_bill tool."}]}
                )
        raise ReaderFailed(problem)
