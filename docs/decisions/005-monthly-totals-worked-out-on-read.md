# 5. Monthly totals worked out on read

## The question

The Spending screen shows a month's total, the change from last month, totals by category and by day, and the five biggest shops. Should these be stored and updated as bills change, or worked out when asked for?

## Options

| Option | Good | Bad |
|---|---|---|
| Keep running totals (DynamoDB Streams and a Lambda) | Reading a month is one item. | Every correction, deletion, accept and currency change must update totals exactly once, in order. Another Lambda, another failure path, and totals that can drift. |
| **Work them out on read** | Always right: the totals come from the bills themselves. No extra moving parts. | Each request reads all of a month's bills. |

## Choice

Work them out on read. `GET /api/spending?month=` runs two queries on index 1 (this month and last month) and adds up done bills in Python, per currency, in whole paise.

## What it costs us

- Read cost grows with the number of bills in a month. One person adds a few dozen bills a month, so this is a few kilobytes.
- **When to change it:** when one person passes about 2,000 bills in a month, or the spending request's p95 passes 300 ms. Then keep monthly totals with DynamoDB Streams (listed in LATER.md).
