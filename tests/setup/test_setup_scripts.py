"""setup/setup.sh and setup/remove.sh, run for real with the AWS CLI against moto.

Moto has no Bedrock, so a small `aws` stand-in answers the model check and passes every
other command to the real CLI; a `curl` stand-in answers for api.github.com. Everything
else is the scripts exactly as CloudShell runs them. What moto cannot show (that AWS
accepts the trust policy from a real GitHub token, that budgets email) is listed in
docs/PROGRESS.md as not tested live yet.

    make setup-check
"""

import json
import os
import shutil
import subprocess
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto.s3.models import s3_backends
from moto.server import ThreadedMotoServer

ROOT = Path(__file__).resolve().parents[2]
ACCOUNT = "123456789012"  # moto's account
GLOBAL = "aws"  # moto keeps S3 under the partition name
EMAIL = "owner@example.com"
SUBJECT = "repo:Example-Owner@5678/receipt-lens@1234:environment:production"

FAKE_AWS = """#!/usr/bin/env bash
# Bedrock stand-in (moto has none): FAKE_BEDROCK=tool, any or refuse.
if [[ $1 == bedrock-runtime && $2 == converse ]]; then
  case "${FAKE_BEDROCK}:$*" in
    tool:*'"tool":{"name"'*) echo tool_use; exit 0 ;;
    any:*'"any":{}'*) echo tool_use; exit 0 ;;
  esac
  echo "An error occurred (AccessDeniedException) when calling the Converse operation" >&2
  exit 254
fi
exec "$REAL_AWS" "$@"
"""

FAKE_CURL = """#!/usr/bin/env bash
if [[ "$*" == *api.github.com/repos/Example-Owner/receipt-lens* ]]; then
  echo '{"id": 1234, "name": "receipt-lens", "created_at": "2026-12-20T09:00:00Z",
         "owner": {"login": "Example-Owner", "id": 5678}}'
  exit 0
fi
exit 22
"""


def real_aws() -> str:
    found = shutil.which("aws") or str(ROOT / ".tools/awscli/bin/aws")
    if not Path(found).exists():
        pytest.fail("The AWS CLI v2 is needed: it is on GitHub's runners, or see `make tools`.")
    return found


@pytest.fixture
def moto_url() -> Iterator[str]:
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    url = f"http://{host}:{port}"
    # moto keeps one set of accounts per process, whichever server answers: start empty.
    urllib.request.urlopen(urllib.request.Request(f"{url}/moto-api/reset", method="POST"))  # noqa: S310
    yield url
    server.stop()


@pytest.fixture
def env(moto_url: str, tmp_path: Path) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("aws", FAKE_AWS), ("curl", FAKE_CURL)):
        (bin_dir / name).write_text(body, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    return {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "REAL_AWS": real_aws(),
        "AWS_ENDPOINT_URL": moto_url,
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",  # moto only; not a real key
        "REPO": "Example-Owner/receipt-lens",
        "ALERT_EMAIL": EMAIL,
        "FAKE_BEDROCK": "tool",
    }


def run(script: str, env: dict[str, str], **changes: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - our own scripts
        ["bash", str(ROOT / "setup" / script)],  # noqa: S607
        env={**env, **changes},
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def client(name: str, moto_url: str) -> Any:
    return boto3.client(  # type: ignore[call-overload]  # the service name is a plain str here
        name,
        endpoint_url=moto_url,
        region_name="ap-south-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",  # moto only; not a real key
    )


def state_buckets(moto_url: str) -> list[str]:
    names = [b["Name"] for b in client("s3", moto_url).list_buckets()["Buckets"]]
    return [n for n in names if n.startswith("receipt-lens-tfstate-")]


def test_setup_makes_everything_once_and_again(env: dict[str, str], moto_url: str) -> None:
    first = run("setup.sh", env)
    assert first.returncode == 0, first.stderr + first.stdout
    out = first.stdout + first.stderr
    assert EMAIL not in out, "the email must never be printed"
    assert f"AWS_ROLE_ARN    = arn:aws:iam::{ACCOUNT}:role/receipt-lens-deploy" in out
    assert "AWS_REGION      = ap-south-1" in out
    assert "TOOL_CHOICE" not in out

    iam = client("iam", moto_url)
    role = iam.get_role(RoleName="receipt-lens-deploy")["Role"]
    trust = role["AssumeRolePolicyDocument"]
    condition = trust["Statement"][0]["Condition"]["StringEquals"]
    assert condition == {
        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
        "token.actions.githubusercontent.com:sub": SUBJECT,
    }
    attached = iam.list_attached_role_policies(RoleName="receipt-lens-deploy")["AttachedPolicies"]
    assert [p["PolicyName"] for p in attached] == ["receipt-lens-deploy"]

    for name in ("receipt-lens-boundary", "receipt-lens-deploy"):
        arn = f"arn:aws:iam::{ACCOUNT}:policy/{name}"
        version = iam.get_policy(PolicyArn=arn)["Policy"]["DefaultVersionId"]
        document = json.dumps(
            iam.get_policy_version(PolicyArn=arn, VersionId=version)["PolicyVersion"]["Document"]
        )
        for placeholder in ("ACCOUNT_ID", "REGION", "STATE_BUCKET"):
            assert placeholder not in document.replace("RequestedRegion", "")
        assert ACCOUNT in document

    [bucket] = state_buckets(moto_url)
    assert f"TF_STATE_BUCKET = {bucket}" in out
    s3 = client("s3", moto_url)
    assert s3.get_bucket_versioning(Bucket=bucket)["Status"] == "Enabled"
    blocked = s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"]
    assert all(blocked.values())
    tags = s3.get_bucket_tagging(Bucket=bucket)["TagSet"]
    assert {"Key": "Project", "Value": "receipt-lens-setup"} in tags

    oidc = iam.list_open_id_connect_providers()["OpenIDConnectProviderList"]
    assert [p["Arn"].rsplit("/", 1)[1] for p in oidc] == ["token.actions.githubusercontent.com"]

    sns = client("sns", moto_url)
    topic = f"arn:aws:sns:ap-south-1:{ACCOUNT}:receipt-lens-alerts"
    subscriptions = sns.list_subscriptions_by_topic(TopicArn=topic)["Subscriptions"]
    assert [(s["Protocol"], s["Endpoint"]) for s in subscriptions] == [("email", EMAIL)]

    budget = client("budgets", moto_url).describe_budget(
        AccountId=ACCOUNT, BudgetName="receipt-lens"
    )["Budget"]
    assert budget["BudgetLimit"] == {"Amount": "10", "Unit": "USD"}
    assert budget["TimeUnit"] == "MONTHLY"

    second = run("setup.sh", env)
    assert second.returncode == 0, second.stderr + second.stdout
    assert f"found {bucket}" in second.stdout
    assert state_buckets(moto_url) == [bucket]
    assert len(sns.list_subscriptions_by_topic(TopicArn=topic)["Subscriptions"]) == 1
    versions = iam.list_policy_versions(
        PolicyArn=f"arn:aws:iam::{ACCOUNT}:policy/receipt-lens-deploy"
    )
    assert len(versions["Versions"]) == 2


def test_a_named_tool_refused_falls_back_to_any(env: dict[str, str]) -> None:
    result = run("setup.sh", env, FAKE_BEDROCK="any")
    assert result.returncode == 0, result.stderr + result.stdout
    assert "TOOL_CHOICE     = any" in result.stdout


def test_a_refused_model_stops_before_anything_is_made(env: dict[str, str], moto_url: str) -> None:
    result = run("setup.sh", env, FAKE_BEDROCK="refuse")
    assert result.returncode == 1
    assert "Nothing has been made in your account" in result.stderr
    assert "AccessDeniedException" in result.stderr
    assert state_buckets(moto_url) == []
    assert client("iam", moto_url).list_roles()["Roles"] == []


def test_remove_waits_for_the_app_then_removes_everything(
    env: dict[str, str], moto_url: str
) -> None:
    assert run("setup.sh", env).returncode == 0
    s3 = client("s3", moto_url)
    [bucket] = state_buckets(moto_url)
    # The state bucket refuses plain HTTP, which is all this test speaks to moto. That is
    # the TLS-only policy working; it is then lifted inside moto so the test can go on.
    with pytest.raises(ClientError, match="403"):
        s3.put_object(Bucket=bucket, Key="receipt-lens/terraform.tfstate", Body=b"{}")
    s3_backends[ACCOUNT][GLOBAL].buckets[bucket].policy = None
    s3.put_object(Bucket=bucket, Key="receipt-lens/terraform.tfstate", Body=b"{}")
    s3.put_object(Bucket=bucket, Key="receipt-lens/terraform.tfstate", Body=b"{ }")
    s3.create_bucket(
        Bucket="receipt-lens-site-0a1b2c3d",
        CreateBucketConfiguration={"LocationConstraint": "ap-south-1"},
    )
    s3.put_bucket_tagging(
        Bucket="receipt-lens-site-0a1b2c3d",
        Tagging={"TagSet": [{"Key": "Project", "Value": "receipt-lens"}]},
    )

    refused = run("remove.sh", env)
    assert refused.returncode == 1
    assert "run the destroy workflow first" in refused.stderr
    assert state_buckets(moto_url) == [bucket]

    s3.delete_bucket(Bucket="receipt-lens-site-0a1b2c3d")
    removed = run("remove.sh", env)
    assert removed.returncode == 0, removed.stderr + removed.stdout
    assert state_buckets(moto_url) == []
    iam = client("iam", moto_url)
    assert iam.list_roles()["Roles"] == []
    assert iam.list_policies(Scope="Local")["Policies"] == []
    assert iam.list_open_id_connect_providers()["OpenIDConnectProviderList"] == []
    assert client("sns", moto_url).list_topics()["Topics"] == []
    budgets = client("budgets", moto_url).describe_budgets(AccountId=ACCOUNT)
    assert budgets.get("Budgets", []) == []
