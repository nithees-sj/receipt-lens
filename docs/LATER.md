# Later

Ideas that are outside the brief. None of these are built.

- A custom domain with its own certificate. Needs a paid domain and a Route 53 hosted zone.
- Turning a guest session into a member account without losing the guest's bills.
- A dark theme.
- An offline app shell with a service worker, so the app opens with no network.
- Keeping monthly totals up to date with DynamoDB Streams, once one person has more than about 2,000 bills a month (see PLAN.md, data model).
- Sign-in with the secure remote password (SRP) method instead of sending the password to Cognito over TLS.
- Email one-time codes for sign-in. Needs Amazon SES production access.
- Splitting a photo that holds two bills into two bills automatically.
- Budgets: the newer `FilterExpression` and `Metrics` form of a budget. setup.sh uses `CostTypes` with `IncludeCredit: false`, which the Budgets API marks as deprecated but still accepts; the AWS docs read on 25 Dec 2026 showed no way to exclude credits with the newer form. Move over when the docs show one.
- A custom KMS key for logs, tables, Lambda settings and the secret parameter, and a WAF web ACL in front of CloudFront. Both cost money every month whether used or not (infra/.checkov.yaml lists every such choice).
- CloudFront and S3 access logs, kept short and without addresses. They cost money and store visitors' IP addresses.
- Code signing for the Lambda zip with AWS Signer.
- A second Region for the buckets and CloudFront origin failover. The Free plan allows one Region.
- The arm64 Lambda zip checked inside the arm64 Lambda image (needs an arm64 machine or an emulator). `make lambda-check` runs the same code and dependency versions on x86_64.
- From the Stage 6 security review (see TEST-REPORT.md):
  - A per-visitor request limit. Today one stage throttle (20 a second) is shared by everyone; a per-visitor limit needs WAF, which this kind of account cannot attach to CloudFront.
  - Photo links that point to the checked copy the model saw (a `checked/` prefix no upload form can write to), so reusing an upload form within its 5 minutes cannot change the photo the owner sees.
  - Give the read back when a bill fails before reaching the model (a file that is not a photo, a photo that never arrived), so starting bills without photos cannot use up the day's pool. It needs care: a retry after such a refund must count a read again.
  - IAM Access Analyzer for external access (free), to flag any role that trusts another account.
  - Remove the data of a member who deletes their sign-in straight through Cognito instead of the app (an hourly check of users that no longer exist).
