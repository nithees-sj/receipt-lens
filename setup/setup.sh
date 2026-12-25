#!/usr/bin/env bash
# Receipt Lens: one-time account setup. Run it in AWS CloudShell in ap-south-1 (Mumbai),
# signed in as the account's administrator:
#
#   git clone https://github.com/OWNER/REPO.git && cd REPO && bash setup/setup.sh
#
# It makes what must exist before the first deploy, and what must outlive a destroy:
#   1. checks that Bedrock answers the worker's exact kind of call (model, tool, toolChoice)
#   2. a private, versioned S3 bucket for Terraform's state
#   3. GitHub's OIDC provider, so workflows sign in without stored keys
#   4. the permissions boundary every app role must carry
#   5. the deploy role, which only this repository's `production` environment can assume
#   6. the alert topic receipt-lens-alerts, with your email subscribed
#   7. a $10 monthly budget, with emails at $5 and $10 of real spend (credits excluded)
# and prints the three values to add to GitHub. Safe to run again: it updates in place.
#
# Your email goes only to AWS (the topic and the budget). It is not printed, not written to
# a file, and never sent to GitHub. Everything made here is tagged Project=receipt-lens-setup,
# so the destroy check (Project=receipt-lens) does not count it; setup/remove.sh removes it.
#
# Non-interactive use: REPO=owner/name ALERT_EMAIL=you@example.com bash setup/setup.sh
# MODEL_ID=... checks a different model (see docs/RUNBOOK.md if Bedrock refuses the default).
set -euo pipefail

REGION=ap-south-1
export AWS_REGION=$REGION AWS_DEFAULT_REGION=$REGION AWS_PAGER=""
MODEL_ID=${MODEL_ID:-global.amazon.nova-2-lite-v1:0}
SETUP_TAG_KEY=Project
SETUP_TAG_VALUE=receipt-lens-setup
DEPLOY_ROLE=receipt-lens-deploy
DEPLOY_POLICY=receipt-lens-deploy
BOUNDARY=receipt-lens-boundary
TOPIC=receipt-lens-alerts
BUDGET=receipt-lens
OIDC_HOST=token.actions.githubusercontent.com
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

say() { printf '\n== %s\n' "$*"; }
ok() { printf '   %s\n' "$*"; }
fail() {
  printf '\nStopped: %s\n' "$*" >&2
  exit 1
}

command -v aws >/dev/null || fail "the AWS CLI is not installed. Run this in AWS CloudShell."
command -v python3 >/dev/null || fail "python3 is not installed. Run this in AWS CloudShell."

# A JSON value from stdin: py_json 'd["owner"]["id"]'
py_json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

# ------------------------------------------------------------------ what we need from you

repo=${REPO:-}
if [[ -z $repo ]]; then
  read -rp "GitHub repository (owner/name): " repo
fi
[[ $repo =~ ^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$ ]] || fail "\"$repo\" is not owner/name."

email=${ALERT_EMAIL:-}
if [[ -z $email ]]; then
  read -rp "Email for cost and alarm alerts (it stays in AWS): " email
fi
[[ $email =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || fail "that is not an email address."

account=$(aws sts get-caller-identity --query Account --output text) ||
  fail "AWS did not answer. Are you signed in to the console, in CloudShell?"
ok "AWS account $account, Region $REGION"

# ------------------------------------------------------------------ the repository's ids

say "Reading the repository's ids from GitHub"
# The deploy role trusts the repository by its numeric ids as well as its name, so a
# repository deleted and re-created under the same name cannot use it.
owner="" name="" owner_id="" repo_id="" created=""
if info=$(curl -fsS --max-time 15 -H "Accept: application/vnd.github+json" "https://api.github.com/repos/$repo" 2>/dev/null); then
  owner=$(py_json 'd["owner"]["login"]' <<<"$info")
  name=$(py_json 'd["name"]' <<<"$info")
  owner_id=$(py_json 'd["owner"]["id"]' <<<"$info")
  repo_id=$(py_json 'd["id"]' <<<"$info")
  created=$(py_json 'd["created_at"]' <<<"$info")
else
  ok "GitHub did not answer (or the repository is private). Give the ids by hand:"
  ok "  https://api.github.com/repos/$repo shows them as \"id\" and \"owner\": {\"id\"}"
  owner=${repo%/*} name=${repo#*/}
  read -rp "Repository id: " repo_id
  read -rp "Owner id: " owner_id
  read -rp "Created on (YYYY-MM-DD): " created
fi
[[ $repo_id =~ ^[0-9]+$ && $owner_id =~ ^[0-9]+$ ]] || fail "the ids must be numbers."
# GitHub puts the ids in the token's subject for repositories made from 15 July 2026.
if [[ ${created:0:10} > "2026-07-14" ]]; then
  subject="repo:${owner}@${owner_id}/${name}@${repo_id}:environment:production"
else
  subject="repo:${owner}/${name}:environment:production"
fi
ok "Workflows will sign in as: $subject"

# ------------------------------------------------------------------ 1. Bedrock

say "Checking that Bedrock reads with $MODEL_ID"
# The worker's call in miniature: an image-free message, one tool, and toolChoice naming it.
bedrock_call() {
  aws bedrock-runtime converse --model-id "$MODEL_ID" \
    --messages '[{"role":"user","content":[{"text":"A bill from Test Mart for 120.00 rupees. Record it."}]}]' \
    --tool-config "{\"tools\":[{\"toolSpec\":{\"name\":\"record_bill\",\"description\":\"Record the bill\",\"inputSchema\":{\"json\":{\"type\":\"object\",\"properties\":{\"shop\":{\"type\":\"string\"},\"total\":{\"type\":\"number\"}},\"required\":[\"shop\",\"total\"]}}}}],\"toolChoice\":$1}" \
    --inference-config '{"maxTokens":200,"temperature":0}' \
    --query stopReason --output text 2>&1
}
tool_choice=""
if answer=$(bedrock_call '{"tool":{"name":"record_bill"}}') && [[ $answer == tool_use ]]; then
  tool_choice=tool
  ok "Bedrock answered with the tool, named in toolChoice. Nothing to change."
elif answer2=$(bedrock_call '{"any":{}}') && [[ $answer2 == tool_use ]]; then
  tool_choice=any
  ok "Bedrock refused a named tool but accepts toolChoice \"any\" (the same with one tool)."
  ok "Add the GitHub variable TOOL_CHOICE=any (printed again at the end)."
else
  printf '\nBedrock refused the call:\n  %s\n' "${answer2:-$answer}" >&2
  cat >&2 <<EOF

Nothing has been made in your account. What this usually means:
  - AccessDeniedException mentioning the Region or the inference profile: this account
    cannot use cross-Region inference (the AWS Free plan does not support cross-Region
    features). Choose a model that Mumbai serves itself and check it:
        MODEL_ID=<model id> bash setup/setup.sh
    then add the GitHub variable MODEL_ID with that id, and run the accuracy test again.
    Or move the account to the Paid plan. Either choice is yours (docs/RUNBOOK.md).
  - ValidationException about the model: the model id is wrong or retired.
  - ThrottlingException: try again in a minute.
EOF
  exit 1
fi

# ------------------------------------------------------------------ 2. Terraform state

say "Terraform state bucket"
state_bucket=$(aws s3api list-buckets --query "Buckets[?starts_with(Name, 'receipt-lens-tfstate-')].Name | [0]" --output text)
if [[ $state_bucket == None || -z $state_bucket ]]; then
  state_bucket="receipt-lens-tfstate-$(python3 -c 'import secrets; print(secrets.token_hex(4))')"
  aws s3api create-bucket --bucket "$state_bucket" \
    --create-bucket-configuration "LocationConstraint=$REGION" >/dev/null
  ok "made $state_bucket"
else
  ok "found $state_bucket"
fi
aws s3api put-public-access-block --bucket "$state_bucket" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-versioning --bucket "$state_bucket" --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket "$state_bucket" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-bucket-lifecycle-configuration --bucket "$state_bucket" --lifecycle-configuration \
  '{"Rules":[{"ID":"old-state-versions","Status":"Enabled","Filter":{},"NoncurrentVersionExpiration":{"NoncurrentDays":30},"AbortIncompleteMultipartUpload":{"DaysAfterInitiation":1}}]}'
aws s3api put-bucket-policy --bucket "$state_bucket" --policy \
  "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Sid\":\"TlsOnly\",\"Effect\":\"Deny\",\"Principal\":\"*\",\"Action\":\"s3:*\",\"Resource\":[\"arn:aws:s3:::$state_bucket\",\"arn:aws:s3:::$state_bucket/*\"],\"Condition\":{\"Bool\":{\"aws:SecureTransport\":\"false\"}}}]}"
aws s3api put-bucket-tagging --bucket "$state_bucket" \
  --tagging "TagSet=[{Key=$SETUP_TAG_KEY,Value=$SETUP_TAG_VALUE}]"
ok "private, versioned, encrypted, TLS only"

# ------------------------------------------------------------------ 3. GitHub OIDC

say "GitHub's sign-in provider"
oidc_arn="arn:aws:iam::$account:oidc-provider/$OIDC_HOST"
if aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$oidc_arn" >/dev/null 2>&1; then
  ok "found"
else
  # No thumbprint: AWS trusts GitHub's certificate through its own store of root CAs.
  aws iam create-open-id-connect-provider --url "https://$OIDC_HOST" \
    --client-id-list sts.amazonaws.com \
    --tags "Key=$SETUP_TAG_KEY,Value=$SETUP_TAG_VALUE" >/dev/null
  ok "made"
fi

# ------------------------------------------------------------------ 4 and 5. IAM

# A policy document from setup/policies, with this account's names filled in.
policy_doc() {
  sed -e "s/ACCOUNT_ID/$account/g" -e "s/REGION/$REGION/g" -e "s/STATE_BUCKET/$state_bucket/g" \
    "$here/policies/$1.json"
}

# Make a managed policy from setup/policies/<file>.json, or give it a new default version
# (IAM keeps 5; the oldest goes). The deploy policy is near IAM's 6,144-character limit.
put_policy() {
  local name=$1 arn="arn:aws:iam::$account:policy/$1" doc
  doc=$(policy_doc "$2")
  if aws iam get-policy --policy-arn "$arn" >/dev/null 2>&1; then
    local old
    old=$(aws iam list-policy-versions --policy-arn "$arn" \
      --query 'Versions[?!IsDefaultVersion].VersionId' --output text)
    if [[ $(wc -w <<<"$old") -ge 4 ]]; then
      aws iam delete-policy-version --policy-arn "$arn" --version-id "$(tr '\t' '\n' <<<"$old" | sort -V | head -1)"
    fi
    aws iam create-policy-version --policy-arn "$arn" --policy-document "$doc" --set-as-default >/dev/null
    ok "$name: updated"
  else
    aws iam create-policy --policy-name "$name" --policy-document "$doc" \
      --tags "Key=$SETUP_TAG_KEY,Value=$SETUP_TAG_VALUE" >/dev/null
    ok "$name: made"
  fi
}

say "Permissions boundary and deploy policy"
put_policy "$BOUNDARY" boundary
put_policy "$DEPLOY_POLICY" deploy

say "Deploy role"
trust=$(
  cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Federated": "$oidc_arn"},
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": {
        "$OIDC_HOST:aud": "sts.amazonaws.com",
        "$OIDC_HOST:sub": "$subject"
      }
    }
  }]
}
EOF
)
role_arn="arn:aws:iam::$account:role/$DEPLOY_ROLE"
if aws iam get-role --role-name "$DEPLOY_ROLE" >/dev/null 2>&1; then
  aws iam update-assume-role-policy --role-name "$DEPLOY_ROLE" --policy-document "$trust"
  ok "found; trust updated"
else
  aws iam create-role --role-name "$DEPLOY_ROLE" --assume-role-policy-document "$trust" \
    --description "GitHub Actions deploys Receipt Lens (production environment only)" \
    --max-session-duration 3600 \
    --tags "Key=$SETUP_TAG_KEY,Value=$SETUP_TAG_VALUE" >/dev/null
  ok "made"
fi
aws iam attach-role-policy --role-name "$DEPLOY_ROLE" \
  --policy-arn "arn:aws:iam::$account:policy/$DEPLOY_POLICY"

# ------------------------------------------------------------------ 6. Alerts

say "Alert topic"
topic_arn=$(aws sns create-topic --name "$TOPIC" \
  --tags "Key=$SETUP_TAG_KEY,Value=$SETUP_TAG_VALUE" --query TopicArn --output text)
aws sns set-topic-attributes --topic-arn "$topic_arn" --attribute-name Policy --attribute-value \
  "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Sid\":\"AlarmsPublish\",\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"cloudwatch.amazonaws.com\"},\"Action\":\"sns:Publish\",\"Resource\":\"$topic_arn\",\"Condition\":{\"StringEquals\":{\"aws:SourceAccount\":\"$account\"}}}]}"
subscribed=$(aws sns list-subscriptions-by-topic --topic-arn "$topic_arn" \
  --query "length(Subscriptions[?Protocol=='email'])" --output text)
if [[ $subscribed == 0 ]]; then
  aws sns subscribe --topic-arn "$topic_arn" --protocol email \
    --notification-endpoint "$email" >/dev/null
  ok "subscribed your email: AWS sends a confirmation link; open it to get alarms"
else
  ok "an email is already subscribed"
fi

# ------------------------------------------------------------------ 7. Budget

say "Budget"
budget=$(
  cat <<EOF
{
  "BudgetName": "$BUDGET",
  "BudgetType": "COST",
  "TimeUnit": "MONTHLY",
  "BudgetLimit": {"Amount": "10", "Unit": "USD"},
  "CostTypes": {"IncludeCredit": false, "IncludeRefund": false}
}
EOF
)
# Credits are excluded, so the alerts fire on what the usage would really cost: an early
# warning while credits still pay. (CostTypes is the way the Budgets API takes this; see
# docs/LATER.md for its newer filter form.)
notifications=$(
  cat <<EOF
[
  {"Notification": {"NotificationType": "ACTUAL", "ComparisonOperator": "GREATER_THAN", "Threshold": 50, "ThresholdType": "PERCENTAGE"},
   "Subscribers": [{"SubscriptionType": "EMAIL", "Address": "$email"}]},
  {"Notification": {"NotificationType": "ACTUAL", "ComparisonOperator": "GREATER_THAN", "Threshold": 100, "ThresholdType": "PERCENTAGE"},
   "Subscribers": [{"SubscriptionType": "EMAIL", "Address": "$email"}]}
]
EOF
)
if aws budgets describe-budget --account-id "$account" --budget-name "$BUDGET" >/dev/null 2>&1; then
  ok "found; left as it is (delete it in the Billing console and run again to remake it)"
else
  aws budgets create-budget --account-id "$account" --budget "$budget" \
    --notifications-with-subscribers "$notifications"
  ok "made: \$10 a month, emails at \$5 and \$10 of real spend"
fi

# ------------------------------------------------------------------ done

say "Done. Add these to GitHub"
cat <<EOF

In https://github.com/$owner/$name/settings/environments make an environment named
production, then add these as environment variables (not secrets: none is secret):

  AWS_ROLE_ARN    = $role_arn
  AWS_REGION      = $REGION
  TF_STATE_BUCKET = $state_bucket
EOF
if [[ $tool_choice == any ]]; then
  printf '  TOOL_CHOICE     = any\n'
fi
if [[ $MODEL_ID != global.amazon.nova-2-lite-v1:0 ]]; then
  printf '  MODEL_ID        = %s\n' "$MODEL_ID"
fi
cat <<EOF

Then open the confirmation email from AWS Notifications, and run the deploy workflow.
EOF
