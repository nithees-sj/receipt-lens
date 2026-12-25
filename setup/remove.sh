#!/usr/bin/env bash
# Removes what setup/setup.sh made: the budget, the alert topic, the deploy role and its
# policies, the permissions boundary, the GitHub sign-in provider and the state bucket.
# Run it in AWS CloudShell AFTER the destroy workflow has removed the app itself:
#
#   bash setup/remove.sh
#
# It refuses while anything tagged Project=receipt-lens is left, because the state bucket
# is the only record of what Terraform made. FORCE=1 skips that check.
set -euo pipefail

REGION=ap-south-1
export AWS_REGION=$REGION AWS_DEFAULT_REGION=$REGION AWS_PAGER=""
OIDC_HOST=token.actions.githubusercontent.com

say() { printf '\n== %s\n' "$*"; }
ok() { printf '   %s\n' "$*"; }
fail() {
  printf '\nStopped: %s\n' "$*" >&2
  exit 1
}

account=$(aws sts get-caller-identity --query Account --output text) || fail "AWS did not answer."

say "Checking that the app is gone"
left=$(aws resourcegroupstaggingapi get-resources --tag-filters Key=Project,Values=receipt-lens \
  --query 'ResourceTagMappingList[].ResourceARN' --output text)
if [[ -n $left && ${FORCE:-} != 1 ]]; then
  printf '%s\n' "$left" | tr '\t' '\n' | sed 's/^/   still here: /'
  fail "run the destroy workflow first (or FORCE=1 bash setup/remove.sh)."
fi
ok "nothing tagged Project=receipt-lens is left"

# Only resources this setup made (tagged Project=receipt-lens-setup) are removed.
tagged_by_setup() {
  [[ $(aws iam "$1" "${@:2}" --query "Tags[?Key=='Project'].Value | [0]" --output text 2>/dev/null) == receipt-lens-setup ]]
}

say "Budget"
if aws budgets delete-budget --account-id "$account" --budget-name receipt-lens 2>/dev/null; then
  ok "removed"
else
  ok "not found"
fi

say "Alert topic"
topic_arn="arn:aws:sns:$REGION:$account:receipt-lens-alerts"
if aws sns get-topic-attributes --topic-arn "$topic_arn" >/dev/null 2>&1; then
  aws sns delete-topic --topic-arn "$topic_arn"
  ok "removed, with its subscriptions"
else
  ok "not found"
fi

say "Deploy role and policies"
if tagged_by_setup list-role-tags --role-name receipt-lens-deploy; then
  aws iam detach-role-policy --role-name receipt-lens-deploy \
    --policy-arn "arn:aws:iam::$account:policy/receipt-lens-deploy" 2>/dev/null || true
  aws iam delete-role --role-name receipt-lens-deploy
  ok "role removed"
fi
for policy in receipt-lens-deploy receipt-lens-boundary; do
  arn="arn:aws:iam::$account:policy/$policy"
  if tagged_by_setup list-policy-tags --policy-arn "$arn"; then
    for version in $(aws iam list-policy-versions --policy-arn "$arn" \
      --query 'Versions[?!IsDefaultVersion].VersionId' --output text); do
      aws iam delete-policy-version --policy-arn "$arn" --version-id "$version"
    done
    aws iam delete-policy --policy-arn "$arn"
    ok "$policy removed"
  fi
done

say "GitHub sign-in provider"
oidc_arn="arn:aws:iam::$account:oidc-provider/$OIDC_HOST"
if tagged_by_setup list-open-id-connect-provider-tags --open-id-connect-provider-arn "$oidc_arn"; then
  aws iam delete-open-id-connect-provider --open-id-connect-provider-arn "$oidc_arn"
  ok "removed"
else
  ok "not made by this setup, or not found: left alone"
fi

say "Terraform state bucket"
for bucket in $(aws s3api list-buckets --query "Buckets[?starts_with(Name, 'receipt-lens-tfstate-')].Name" --output text); do
  # Every version and delete marker goes first: a versioned bucket cannot be removed until empty.
  while :; do
    # shellcheck disable=SC2016 # the backticks are a JMESPath literal, not a shell command
    batch=$(aws s3api list-object-versions --bucket "$bucket" --max-items 500 --output json \
      --query '{Objects: [Versions, DeleteMarkers][][].{Key: Key, VersionId: VersionId}, Quiet: `true`}')
    [[ $batch == *'"Key"'* ]] || break
    aws s3api delete-objects --bucket "$bucket" --delete "$batch" >/dev/null
  done
  aws s3api delete-bucket --bucket "$bucket"
  ok "$bucket removed"
done

say "Done"
