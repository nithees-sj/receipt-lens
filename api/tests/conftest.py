"""Settings every backend test shares: a fake AWS account in Mumbai, no tracing, the fake reader."""

import os

os.environ.update(
    {
        "AWS_DEFAULT_REGION": "ap-south-1",
        "AWS_REGION": "ap-south-1",
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",  # moto only; not a real key
        "AWS_SESSION_TOKEN": "testing",
        "POWERTOOLS_TRACE_DISABLED": "true",
        "POWERTOOLS_SERVICE_NAME": "receipt-lens",
        "POWERTOOLS_LOG_LEVEL": "WARNING",
        "READER": "fake",
    }
)
