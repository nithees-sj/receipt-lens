# 2. DynamoDB, not a relational database

## The question

Where do bills, limits and daily counts live?

## Options

| Option | Good | Bad |
|---|---|---|
| RDS (PostgreSQL) | SQL, joins, sums in the database. | Charged by the hour even when idle. Needs a VPC, and Lambda in a VPC needs a NAT gateway or endpoints to reach Bedrock and S3, which also cost by the hour. The brief rules out anything charged by the hour. |
| Aurora Serverless v2 | Scales with load. | Still has a minimum capacity charged by the hour, and the same VPC cost. |
| **DynamoDB on demand** | No charge when idle. No VPC. Conditional writes and transactions make limits exact. TTL removes expired guests' data for free. | No joins or SQL sums. Every way of reading data must be planned up front. |

## Choice

DynamoDB, two tables, on demand.

- **Bills table.** Partition key: the user's id from the sign-in token. Sort key: what the item is (`BILL#<id>`, `PHOTO#<sha256>`, `SHOP#<name>`, `PROFILE`). Every read is inside one person's partition, so another person's bill is simply not found.
- **Index 1** (user, `<date>#<id>`) lists a month's bills in date order.
- **Index 2** is sparse: only bills still being read have its key. It gives the live counts on the "Behind the scenes" page and the janitor's list of stuck bills, without scanning.
- **Counters table.** Read limits and daily counts. Every limit is a conditional update inside the same transaction that creates the bill, so two requests at once cannot both pass a limit.

## What it costs us

- Each access pattern was designed in advance (see PLAN.md, data model). A new kind of question may need a new index.
- Monthly totals are worked out by the code (decision 5).
- Transactions cost twice a normal write. Still within the free tier here.
