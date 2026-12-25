"""Logs, traces and metrics. Logs carry ids, states and timings: never bill contents,
email addresses, tokens or photos."""

import functools
import traceback
from collections.abc import Callable
from typing import Any

from aws_lambda_powertools import Logger, Metrics, Tracer
from aws_lambda_powertools.utilities.typing import LambdaContext

SERVICE = "receipt-lens"

logger = Logger(service=SERVICE)
tracer = Tracer(service=SERVICE)
metrics = Metrics(namespace="ReceiptLens", service=SERVICE)

Handler = Callable[[dict[str, Any], LambdaContext], Any]


def publish_metrics(handler: Handler) -> Handler:
    """Write the invocation's metrics, if it recorded any. (Powertools' own decorator warns on
    every call that records none, which is most API calls.)"""

    @functools.wraps(handler)
    def wrapper(event: dict[str, Any], context: LambdaContext) -> Any:
        try:
            return handler(event, context)
        finally:
            if metrics.metric_set:
                metrics.flush_metrics()

    return wrapper


def log_failure(message: str, error: BaseException, **ids: str) -> None:
    """Log an unexpected error by its type and where it happened, but never its message:
    a message can quote the data that caused it, such as a shop name or a line item."""
    frames = [
        f"{f.filename.rsplit('/', 1)[-1]}:{f.lineno} {f.name}"
        for f in traceback.extract_tb(error.__traceback__)
    ]
    logger.error(message, extra={"error": type(error).__name__, "where": frames[-8:], **ids})
