# AWS guide: deploy, test, clean up

Everything happens in the AWS console, in the browser. The few commands are pasted into **CloudShell**, a
terminal inside the console that is already signed in. So no key or password is typed or stored anywhere.

Use one region for everything: **Europe (Stockholm) eu-north-1**, at the top right of the console.

## 1. Before you start

1. Open **Service Quotas → AWS services → AWS Lambda → Concurrent executions**. Write down the number.
   New accounts can have only 10. That is enough for the tests, because one order checks at most 5
   products at a time and every step retries. But do not upload all files at the same moment.
2. On your computer, commit your work first, then make a zip file of the project. Only committed files
   go in, so the `private/` folder stays out:

   ```bash
   git archive --format=zip -o assignment3.zip HEAD
   ```

## 2. Deploy

1. In the console, click the **CloudShell** icon (`>_`, in the top bar or at the bottom left).
2. In CloudShell: **Actions → Upload file** → choose `assignment3.zip`.
3. Paste these commands one after another:

   ```bash
   unzip -q assignment3.zip -d assignment3 && cd assignment3
   ```

   ```bash
   BUCKET=se4458-deploy-$(aws sts get-caller-identity --query Account --output text)
   ```

   ```bash
   aws s3 mb s3://$BUCKET
   ```

   ```bash
   aws cloudformation package --template-file template.yaml --s3-bucket $BUCKET --output-template-file packaged.yaml
   ```

   ```bash
   aws cloudformation deploy --template-file packaged.yaml --stack-name se4458-demo --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND
   ```

4. Open **CloudFormation → Stacks → se4458-demo**. Wait for the green `CREATE_COMPLETE`. The **Outputs**
   tab shows the names of both buckets.
5. Fill the Customers and Products tables:

   ```bash
   python3 db/seed.py --stage demo --region eu-north-1 --reset
   ```

6. Wait **15 minutes** before the first upload. The orders bucket keeps every version of a file, and AWS
   needs up to 15 minutes to switch this on.

If the stack turns red: open the **Events** tab, find the **first** line with `CREATE_FAILED`, and read its
reason. Delete the stack before you try again.

From now on a report runs every 5 minutes. Do not forget section 5.

## 3. Run the tests

The order of the tests matters, because the expected stock depends on it. The expected results are in
[tests/test-results.md](../tests/test-results.md).

1. **S3** → the bucket `se4458-orders-…` → **Create folder** → `incoming`.
2. Open `incoming`, click **Upload**, and choose **one** file from `samples/`. Start with `t1_valid.json`.
3. **Step Functions → State machines → se4458-demo-order-processing**. A new execution is there after a few
   seconds. Click it and look at the graph.
4. **DynamoDB → Explore items**: look at `Orders`, `OrderItems`, `Payments` and `Products`.
5. Write the result and the execution **name** into `tests/test-results.md`, and take a screenshot. Hide
   the account number at the top right.
6. Take the next file.

Tests that need more than an upload:

| Test | What to do |
|------|------------|
| T8 | Upload `t8_duplicate.json`. Then rename a copy to `t8_copy.json` and upload it too |
| T10 | Upload `t10_price_change.json`. Then open **DynamoDB → Explore items → Products → P200**, change `unitPrice` to `15000` and save. Then upload `t10b_after_price_change.json` |
| T11 | Wait 6 to 7 minutes. **Step Functions → se4458-demo-order-report** shows runs you did not start. The files are in the bucket `se4458-reports-…` under `reports/` |
| X2 | Choose `extra_race_a.json` and `extra_race_b.json` together, in one upload |
| X3 | Before it, open **CloudWatch → All alarms**: `se4458-demo-workflow-failed` must not be red after T2, T3, T4 and T7. Then upload `extra_confirm_failure.json`: the alarm turns red after a few minutes, and goes back by itself |
| X6 | Two copies of `extra_same_order_twice.json` with different names, in one upload |

Red does not always mean broken: `OrderRejected` and `OrderFailed` are red on purpose. The reason is under
**Cause** and in the `Orders` table.

To run everything again, first empty the tables with the command from step 2.5. Order IDs work only once.

## 4. For the video

[docs/video-script.md](video-script.md) lists what to show. Good places:

- **Lambda → Functions**: filter by `se4458`, 15 functions.
- **EventBridge → Rules**: `se4458-demo-order-uploaded`. **EventBridge → Schedules**: `se4458-demo-order-report`.
- **CloudWatch → Dashboards**: `se4458-demo-orders`.

## 5. After the demo: stop the costs

Stop the reports, but keep everything else:

1. **CloudFormation → se4458-demo → Update → Use existing template → Next**.
2. Change `ReportScheduleState` to `DISABLED`. Click **Next** until the end, tick the boxes, **Submit**.

Delete everything (only when the teacher no longer needs it; this cannot be undone):

1. **S3**: select each `se4458-…` bucket → **Empty**.
2. **CloudFormation → se4458-demo → Delete**.
3. **S3**: delete the bucket `se4458-deploy-…`.
