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
