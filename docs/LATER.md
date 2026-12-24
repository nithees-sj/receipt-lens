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
