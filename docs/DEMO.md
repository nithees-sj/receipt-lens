# Demo video script (2 minutes)

Record on a phone, on the live site, after the live tests have run (so "Behind the scenes" shows a real last test). Use the phone's own screen recorder, portrait, with notifications off. About 270 words of voice-over; read it slowly.

Before recording:
- Have one paper bill ready that you don't mind showing (cover any card or phone number), or plan to use **Use a sample photo**.
- Open the site in a private tab, so a fresh guest session starts.
- Check the app's daily reads aren't used up (Behind the scenes, or the account screen's "reads left").

| Time | On screen | Say |
|---|---|---|
| 0:00 to 0:10 | A crumpled shop bill on a desk, then the phone. | "This is a bill from a shop. Receipt Lens reads it, and checks that the numbers on it actually add up." |
| 0:10 to 0:25 | The start page. Tap **Try it now**. The bills list fills with eight sample bills on white and pink paper. | "No sign-up: try it now gives you a guest session with eight sample bills. White paper means done; pink means it needs your check." |
| 0:25 to 0:55 | Tap **Add bills**, take the photo (or **Use a sample photo**). The row turns yellow, "waiting", then "reading". Open it when it finishes: the clean copy prints line by line and the stamp lands. | "I take a photo. It goes straight to private storage, waits in a queue, and an AI model on Amazon Bedrock copies it into a fixed form. The model only copies. My code does the maths, in whole paise, and here's the result: it adds up." |
| 0:55 to 1:15 | Back to the list, open Lakeview Stationers (pink). Show "Off by ₹12.00" and the marked difference. Tap **Accept as it is** or **Correct details**. | "This one doesn't. The lines come to 920, the printed total is 932, so it's off by twelve rupees, and it asks me to look. I can correct it, or accept it as printed." |
| 1:15 to 1:30 | **Spending**: the month's total, change from last month, by category, top shops. Tap **Download CSV**. | "Spending shows where the money went this month, per currency, and exports a CSV that's safe to open in a spreadsheet." |
| 1:30 to 1:50 | **Behind the scenes**: bills waiting and being read, done today, average reading time, the last live test. Then the README's architecture picture on GitHub. | "Behind the scenes shows the live system: what's waiting, what's being read, and the last live test. It's all serverless on AWS in Mumbai: CloudFront, Lambda, SQS, DynamoDB and Bedrock, and nothing is charged by the hour." |
| 1:50 to 2:00 | The GitHub repo page. | "Limits are enforced in database transactions, there are 388 Python tests, and the whole thing deploys and tears down from one button. The link is below." |

After recording:
- Watch it once with the sound off: every step should make sense from the screen alone.
- If a number on screen differs from the script (reading time, bills done today), say what's on screen, not what's written here.
- Delete the guest session from **Account → Delete my account**, or let it expire in 24 hours.
