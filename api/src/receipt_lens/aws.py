"""One set of AWS clients per Lambda container. Tests and the local server reset them."""

import os
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

import boto3
from botocore.config import Config

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient
    from mypy_boto3_cognito_idp import CognitoIdentityProviderClient
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_s3 import S3Client
    from mypy_boto3_sqs import SQSClient
    from mypy_boto3_ssm import SSMClient

# Two attempts at most: waiting for a busy service happens in the queue, not in a billed Lambda.
_RETRIES = Config(
    retries={"max_attempts": 2, "mode": "standard"}, connect_timeout=5, read_timeout=55
)


@dataclass(frozen=True)
class Clients:
    dynamodb: DynamoDBClient
    s3: S3Client
    sqs: SQSClient
    ssm: SSMClient
    cognito: CognitoIdentityProviderClient
    bedrock: BedrockRuntimeClient


def s3_endpoint() -> str | None:
    """Signed links and upload forms must name the bucket's regional host
    (bucket.s3.ap-south-1.amazonaws.com), which the site's CSP allows. Left alone, boto3 names
    the global host, which can redirect for up to a day after a bucket is made, and a browser
    upload cannot follow that. Locally, boto3 reads moto's address from the environment."""
    if os.environ.get("AWS_ENDPOINT_URL_S3") or os.environ.get("AWS_ENDPOINT_URL"):
        return None
    return f"https://s3.{os.environ.get('AWS_REGION', 'ap-south-1')}.amazonaws.com"


@cache
def clients() -> Clients:
    session = boto3.session.Session()
    return Clients(
        dynamodb=session.client("dynamodb", config=_RETRIES),
        s3=session.client(
            "s3",
            endpoint_url=s3_endpoint(),
            config=Config(
                signature_version="s3v4",
                # Virtual-host addresses in AWS; the local server uses paths (moto has no DNS).
                s3={
                    "addressing_style": "path"
                    if os.environ.get("S3_ADDRESSING_STYLE") == "path"
                    else "virtual"
                },
            ),
        ),
        sqs=session.client("sqs", config=_RETRIES),
        ssm=session.client("ssm", config=_RETRIES),
        cognito=session.client("cognito-idp", config=_RETRIES),
        bedrock=session.client("bedrock-runtime", config=_RETRIES),
    )


def reset() -> None:
    clients.cache_clear()
