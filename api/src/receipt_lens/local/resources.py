"""The same tables, bucket, queues, user pool and parameters that Terraform creates, made
against moto for tests and for the local dev server. Keep it in step with infra/."""

import json
import secrets
from typing import Any

from receipt_lens.aws import clients

BILLS_TABLE = "receipt-lens-bills"
COUNTERS_TABLE = "receipt-lens-counters"
PHOTO_BUCKET = "receipt-lens-photos-local"
QUEUE = "receipt-lens-bills"
DLQ = "receipt-lens-bills-dlq"
MAX_RECEIVES = 5
VISIBILITY_SECONDS = 360


def _tables() -> None:
    db = clients().dynamodb
    db.create_table(
        TableName=BILLS_TABLE,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": "userId", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
            {"AttributeName": "gsi1sk", "AttributeType": "S"},
            {"AttributeName": "inflight", "AttributeType": "S"},
            {"AttributeName": "inflightSince", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "userId", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "gsi1",
                "KeySchema": [
                    {"AttributeName": "userId", "KeyType": "HASH"},
                    {"AttributeName": "gsi1sk", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            },
            {
                "IndexName": "gsi2",
                "KeySchema": [
                    {"AttributeName": "inflight", "KeyType": "HASH"},
                    {"AttributeName": "inflightSince", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            },
        ],
    )
    db.create_table(
        TableName=COUNTERS_TABLE,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": "key", "AttributeType": "S"}],
        KeySchema=[{"AttributeName": "key", "KeyType": "HASH"}],
    )
    for table in (BILLS_TABLE, COUNTERS_TABLE):
        db.update_time_to_live(
            TableName=table, TimeToLiveSpecification={"Enabled": True, "AttributeName": "expiresAt"}
        )


def _queues() -> tuple[str, str]:
    sqs = clients().sqs
    dlq_url = sqs.create_queue(QueueName=DLQ, Attributes={"MessageRetentionPeriod": "1209600"})[
        "QueueUrl"
    ]
    dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])["Attributes"][
        "QueueArn"
    ]
    queue_url = sqs.create_queue(
        QueueName=QUEUE,
        Attributes={
            "VisibilityTimeout": str(VISIBILITY_SECONDS),
            "RedrivePolicy": json.dumps(
                {"deadLetterTargetArn": dlq_arn, "maxReceiveCount": MAX_RECEIVES}
            ),
        },
    )["QueueUrl"]
    return queue_url, dlq_url


def _bucket(queue_url: str, browser_origin: str | None) -> None:
    s3 = clients().s3
    s3.create_bucket(
        Bucket=PHOTO_BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"}
    )
    queue_arn = clients().sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])[
        "Attributes"
    ]["QueueArn"]
    s3.put_bucket_notification_configuration(
        Bucket=PHOTO_BUCKET,
        NotificationConfiguration={
            "QueueConfigurations": [
                {
                    "QueueArn": queue_arn,
                    "Events": ["s3:ObjectCreated:*"],
                    "Filter": {"Key": {"FilterRules": [{"Name": "prefix", "Value": "photos/"}]}},
                }
            ]
        },
    )
    if browser_origin:
        s3.put_bucket_cors(
            Bucket=PHOTO_BUCKET,
            CORSConfiguration={
                "CORSRules": [
                    {
                        "AllowedOrigins": [browser_origin],
                        "AllowedMethods": ["GET", "POST"],
                        "AllowedHeaders": ["*"],
                        "MaxAgeSeconds": 600,
                    }
                ]
            },
        )


def _user_pool() -> dict[str, str]:
    cognito = clients().cognito
    pool_id = cognito.create_user_pool(
        PoolName="receipt-lens",
        UsernameAttributes=["email"],
        AutoVerifiedAttributes=["email"],
        Policies={
            "PasswordPolicy": {
                "MinimumLength": 10,
                "RequireUppercase": False,
                "RequireLowercase": False,
                "RequireNumbers": False,
                "RequireSymbols": False,
            }
        },
    )["UserPool"]["Id"]
    for group in ("guest", "loadtest"):
        cognito.create_group(UserPoolId=pool_id, GroupName=group)
    guest = cognito.create_user_pool_client(
        UserPoolId=pool_id,
        ClientName="receipt-lens-guest",
        ExplicitAuthFlows=["ALLOW_ADMIN_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
        RefreshTokenValidity=1,
        TokenValidityUnits={"RefreshToken": "days"},
    )["UserPoolClient"]["ClientId"]
    member = cognito.create_user_pool_client(
        UserPoolId=pool_id,
        ClientName="receipt-lens-member",
        ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
        RefreshTokenValidity=30,
        TokenValidityUnits={"RefreshToken": "days"},
    )["UserPoolClient"]["ClientId"]
    return {"USER_POOL_ID": pool_id, "GUEST_CLIENT_ID": guest, "MEMBER_CLIENT_ID": member}


def _parameters(config: dict[str, Any], origin_secret: str) -> None:
    ssm = clients().ssm
    ssm.put_parameter(
        Name="/receipt-lens/config", Type="String", Value=json.dumps(config), Overwrite=True
    )
    ssm.put_parameter(
        Name="/receipt-lens/fault-injection", Type="String", Value="off", Overwrite=True
    )
    ssm.put_parameter(
        Name="/receipt-lens/origin-secret", Type="SecureString", Value=origin_secret, Overwrite=True
    )


def create_all(
    config: dict[str, Any] | None = None,
    origin_secret: str | None = None,
    browser_origin: str | None = None,
) -> dict[str, str]:
    """Make everything and return the environment variables the Lambdas expect."""
    secret = origin_secret or secrets.token_urlsafe(32)
    _tables()
    queue_url, dlq_url = _queues()
    _bucket(queue_url, browser_origin)
    pool = _user_pool()
    _parameters(config or {}, secret)
    return {
        "BILLS_TABLE": BILLS_TABLE,
        "COUNTERS_TABLE": COUNTERS_TABLE,
        "PHOTO_BUCKET": PHOTO_BUCKET,
        "QUEUE_URL": queue_url,
        "DLQ_URL": dlq_url,
        "ORIGIN_SECRET": secret,
        **pool,
    }
