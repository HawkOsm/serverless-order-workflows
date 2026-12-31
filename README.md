# Serverless Order Processing with AWS Workflows

SE 4458 Software Architecture & Design of Modern Large Scale Systems, Assignment 3 (Group A).

- Demo video (7:51): <https://youtu.be/Tju32jMAH2k>
- Design notes and requirements checklist: [docs/design.md](docs/design.md)
- The steps, the undo and every error route, as a drawing: [docs/step_pipeline.md](docs/step_pipeline.md)
- Deployment, click by click: [docs/aws-guide.md](docs/aws-guide.md)

## Where to find each required item

| Required (spec §9.1) | Location |
|----------------------|----------|
| Lambda source code | `src/handlers/<function>.py` (16 functions, Python), shared code in `src/lib/` |
| Step Functions definitions (ASL JSON) | `statemachines/order.asl.json`, `statemachines/report.asl.json` |
| EventBridge event rule | `template.yaml` → `OrderProcessingStateMachine` → `Events.OrderUploaded` |
| EventBridge Scheduler configuration | `template.yaml` → `ReportStateMachine` → `Events.ReportSchedule` |
| DynamoDB data model | `db/data-model.md`, tables in `template.yaml` |
| Database initialization / sample data | `db/seed.py`, `db/seed-data.json` |
| Sample order files and test data | `samples/` |
| Architecture diagram | `docs/architecture.png` |
| Test scenarios and results | `tests/test-results.md` |
| Monitoring (dashboard, alarms) | `template.yaml` → `OrdersDashboard`, `RejectionSpikeAlarm`, `FailedWorkflowAlarm`, `LostOrderEventsAlarm` |

## 1. Application overview

This system processes the orders of an online shop without any server. An order is a JSON file. When
the file is uploaded to Amazon S3, a workflow in AWS Step Functions starts on its own. It checks the
order, the customer and the products, calculates the price, holds the stock, takes the payment,
confirms the order and tells the customer. If a step fails, the steps before it are undone, and the
order is stored as rejected with a reason.

A second workflow runs on a schedule. It counts the orders of the last period and saves a summary
report in S3.

Payment, refund and customer message are simulated. Everything else uses real AWS services.

## 2. System architecture

![Architecture](docs/architecture.png)

All Lambdas are written in Python and run on `python3.14` (arm64). They are deployed from one small
package (`src/`), each as its own function with its own IAM role. Money is stored and passed as
whole cents (2500 = 25.00 USD), because floating-point numbers cannot hold every cent exactly.

| Component | What it does here |
|-----------|-------------------|
| S3 orders bucket | Receives the order files under `incoming/`. It keeps every version of a file, so each upload is read as it was sent, also when two files have the same name |
| EventBridge rule | Starts the order workflow, only for `incoming/*.json` in this bucket |
| SQS dead-letter queue | Keeps upload events that could not be delivered, so no order is lost silently |
| Order workflow (Step Functions) | Decides the order of the steps, the retries and the way back after an error |
| 14 order Lambdas | One business step each. They never call each other; only the workflow calls them |
| DynamoDB | Five tables: `Customers`, `Products`, `Orders`, `OrderItems`, `Payments` |
| EventBridge Scheduler | Starts the report workflow at fixed times |
| Report workflow + 1 Lambda | Builds the summary and saves it |
| S3 reports bucket | Keeps the reports. It is a separate bucket and sends no events, so a report can never start an order workflow |
| CloudWatch and X-Ray | Logs, metrics, dashboard, alarms and traces (section 7) |

| Lambda | Responsibility |
|--------|----------------|
| load-order | Read and parse the uploaded file; refuse any other location |
| validate-order | Structure and value checks |
| claim-order | Take ownership of the order ID (duplicate guard) |
| check-customer | Eligibility from Customers |
| check-product | Stock and price snapshot for one item (Map) |
| calculate-total | Subtotal, discount, delivery charge, total |
| reserve-inventory | Take stock for all items, all or nothing, before payment |
| process-payment | Simulated, idempotent payment |
| confirm-payment | Check the stored payment: is it there, with the right amount? |
| confirm-order | Write order items and set CONFIRMED, only if the payment is there |
| refund-payment | Undo 1: refund the payment, if there is one |
| release-inventory | Undo 2: give held stock back |
| reject-order | Undo 3: set REJECTED and store the reason; also stores unreadable and invalid files |
| send-notification | Simulated customer notification |
| build-report | Summary for the reporting window |

## 3. Workflows

### 3.1 Order processing (`statemachines/order.asl.json`)

| Step | State type | What happens |
|------|------------|--------------|
| `CaptureSource` | Pass | Keeps the file name and version from the S3 event |
| `LoadOrder` | Task | Reads the file |
| `ValidateOrder`, `IsOrderValid` | Task, **Choice** | Checks the fields. An invalid order is stored as rejected and the workflow ends |
| `ClaimOrder`, `IsDuplicate` | Task, **Choice** | Saves the order ID as `PROCESSING`. If the same order was sent before, the workflow ends in `DuplicateIgnored` |
| `RunChecks` | **Parallel** | Checks the customer and the products at the same time |
| `CheckEachItem` | **Map** | Inside `RunChecks`: runs `CheckProduct` once for each product, at most 5 at a time |
| `ChecksPassed` | **Choice** | Rejects the order if the customer is blocked or a product is not available |
| `CalculateTotal` | Task | Subtotal, discount, delivery charge, total |
| `ReserveInventory` | Task | Holds the stock for all products, or for none |
| `ProcessPayment` | Task | Takes the payment. **Retry**: 3 times if the payment service is busy, never if the card is declined |
| `ConfirmPayment` | Task | Reads the stored payment and checks the amount |
| `ConfirmOrder` | Task | Saves the order items and sets the order to `CONFIRMED` |
| `SendNotification` | Task | Tells the customer the result, also after a rejection |
| `RouteOutcome` | **Choice** | Chooses the end state |

**When a step fails.** Every step has a **Catch**. The error enters the undo steps at the point it needs
and goes down from there:

1. `RefundPayment`: gives the money back, if a payment was taken.
2. `ReleaseInventory`: gives the held stock back.
3. `RejectOrder`: sets the order to `REJECTED` and saves the reason.

For example, a declined card starts at step 2, and an error in `ConfirmOrder` starts at step 1. After an
unknown payment error the workflow goes to `ConfirmPayment` first, to find out if the customer was
charged. [docs/step_pipeline.md](docs/step_pipeline.md) has the full drawing and a table of every error.

**How the workflow ends**

| End state | Colour | Meaning |
|-----------|--------|---------|
| `OrderConfirmed` | green | Paid and stored |
| `DuplicateIgnored` | green | The same order came again. Nothing was charged or changed |
| `OrderRejected` | red | Rejected for a business reason, for example a blocked customer |
| `OrderFailed` | red | Rejected because of a technical error. Everything was undone |

### 3.2 Scheduled report (`statemachines/report.asl.json`)

| Step | State type | What happens |
|------|------------|--------------|
| `WaitForLateWrites` | Wait | Waits 60 seconds, so that the last orders of the period are in the index |
| `BuildReport` | Task | Counts the orders of the period and adds up the revenue |
| `HasOrders` | Choice | If there were no orders, `NoOrdersInPeriod` adds a note |
| `StoreReport` | Task | Saves the report in S3, directly from Step Functions, without a Lambda |
| `HasEarlierPeriod`, `BuildEarlierReport`, `StoreEarlierReport` | **Choice**, Task | A scheduled run builds the period before once more and replaces its file, so an order that reached the index late is still counted |

The period ends at the **planned** start time of the schedule, not at "now". So a late start does not
move the period, and every order belongs to exactly one period. A write that reaches the index more than
one whole period late is still missed.

### 3.3 Recovery of unfinished orders

Every 15 minutes `recover-orders` reads the index `byOpenState`, which holds only unfinished orders. For
each one older than 5 minutes whose run is no longer `RUNNING`, it runs the same three undo steps as the
workflow. Their conditions stay in force, so money and stock are never returned twice.

A report contains `totalOrders`, `successfulOrders`, `rejectedOrders`, `totalRevenue` (in cents) and
`generatedAt`. It also lists the rejected orders by reason and counts the technical failures.

## 4. Database design and selection

| Table | Key | Content |
|-------|-----|---------|
| `Customers` | `customerId` | Name, `ACTIVE` or `BLOCKED` |
| `Products` | `productId` | Name, price, available quantity |
| `Orders` | `orderId` | Status, amounts, reason of a rejection, notification status |
| `OrderItems` | `orderId` + `productId` | Quantity and the price at the time of purchase |
| `Payments` | `orderId` | Amount, `CAPTURED` or `REFUNDED`. One order can have only one payment |

The report reads an index on `Orders` (`byProcessedDate`) and never the whole table. All attributes,
conditions and access patterns are in [db/data-model.md](db/data-model.md).

**Why DynamoDB and not RDS**

- We almost always read and write by a known key: this order, this product, this customer.
- Many Lambdas can use it at the same time, because there are no connections to manage.
- A write can have a condition, for example "only if enough stock is left". One transaction can change
  several tables: all of it happens, or nothing.
- There is no network to set up and no database password to protect.

**What we give up:** SQL. The report would be one simple query in RDS. Here it needs an index and some
code that adds the numbers up.

## 5. Business assumptions and design decisions

Each row: scenario or ambiguity → decision → reason → where in the code → limitation.

| # | Scenario / ambiguity | Decision | Reason | In the implementation | Limitation |
|---|----------------------|----------|--------|-----------------------|------------|
| A1 | What is a valid order? | `orderId`: only capital letters, digits and `-` (max 64 chars, no `-` first). `customerId`: non-empty string (max 64 chars). 1–20 items. Each item: `productId` non-empty string (max 64 chars), `quantity` integer 1–100. No repeated `productId`. `paymentMethod` in `CREDIT_CARD`, `DEBIT_CARD`, `PAYPAL`. `deliveryType` in `STANDARD`, `EXPRESS`. File is a JSON object without repeated field names, at most 100 KB (also after parsing: `1e15` becomes `1000000000000000.0`) | Reject bad data before any database work. One way to write an ID: with `ord-1` or an extra space, the same order would look new and be charged again. No repeated product: a transaction cannot update one item twice | `validate-order`, `load-order` | Lists and limits are fixed in code |
| A2 | When is inventory updated? | Stock is taken before payment and given back if the order is not confirmed. Only confirmed orders change stock permanently | A customer is never charged for a unit that is gone | `reserve-inventory`, `release-inventory` | A crashed execution can leave stock held (L3) |
| A3 | Temporary vs permanent payment failure | Temporary = timeout or throttling → retry 3× with backoff. Permanent = declined → no retry. Retries used up → rejected | Retrying a declined card cannot succeed; retrying a timeout often does | `process-payment`, Retry and Catch on `ProcessPayment` | Simulated through the `simulate` field |
| A4 | Payment succeeds, later step fails | Refund, then give the stock back, then reject: three steps, each one transaction. If the order was in fact confirmed, keep it | Saga compensation. The customer never pays for an unconfirmed order, and each undo step is visible in the graph | `refund-payment`, `release-inventory`, `reject-order` | Refund is simulated; a real one is an external call (docs/design.md §7.4) |
| A5 | How are duplicates identified? | By `orderId`. The first valid order with an ID owns it, even after rejection. The same content again is a duplicate and is ignored. Other content with a used ID is another order: stored as rejected, `ORDER_ID_CONFLICT` | The order ID is the business key. Without the content check, another customer's order would be ignored as a duplicate | `contentHash` from `validate-order`, `claim-order`, `IsDuplicate` | A customer who retries after rejection needs a new ID (not after `INVALID_ORDER`, see A18) |
| A6 | Notification fails | Order result is unchanged. `notificationStatus = FAILED`, unless it is already `SENT`. No automatic re-send | The purchase is complete without the message | Catch on `SendNotification`, `RecordNotificationFailure` | Someone must re-send by hand. In a rare case the customer gets the message twice (L11) |
| A7 | Who gets a notification? | Confirmed and rejected orders that were claimed. Not unreadable or invalid files | The customer should hear about a rejection; an invalid file has no trusted customer | `send-notification` | Unknown customers are only logged. No message when `claim-order` itself failed or the order ID was already used |
| A8 | Reporting period | Window `[scheduledTime − period, scheduledTime)`. Demo: every 5 min. Production: daily 23:00 Europe/Istanbul, 24 h | Windows match the schedule, so no order is counted twice or missed | `build-report`, `ReportSchedule` | An order is reported in the window where it **finished**. Schedule and period are two parameters and must be changed together |
| A9 | No orders in the period | A report with zeros and a note is still written | Shows that the schedule ran | `HasOrders`, `NoOrdersInPeriod` | Many small empty files in the demo |
| A10 | What is "processed" and "revenue"? | Processed = reached `CONFIRMED` or `REJECTED` in the window. Revenue = sum of stored totals of confirmed orders, after discount, with delivery. Duplicates are not counted | Stored totals do not change with prices | `build-report` | Refund amounts are not listed separately. A rejected order is stored with total 0 |
| A11 | Two executions want the same product | Conditional decrement in one transaction. The one whose condition fails is rejected with `INSUFFICIENT_STOCK`, before payment | No overselling, no locks, no charge for the loser | `reserve-inventory` | Many orders for one product at once cause conflicts and retries |
| A12 | Product price changes | Price is read once per order and copied into `OrderItems` and `Orders` | Old amounts must stay | `check-product` → `confirm-order` | The price is fixed a few seconds before payment |
| A13 | Discount rule | 10% when the item subtotal is strictly above 500.00. Delivery charge is not discounted and does not count toward 500 | "Above" read as `>`. Delivery is a service fee | `calculate-total` | – |
| A14 | Delivery charge | `EXPRESS` +15.00, `STANDARD` 0.00 | Spec names only the express charge | `calculate-total` | – |
| A15 | Unknown customer or product | Customer not found → not eligible. Product not found → unavailable | Safer than accepting | `check-customer`, `check-product` | – |
| A16 | End state of a rejected order | Stored as `REJECTED`, then the workflow ends in a Fail state | Rejections are visible as unsuccessful executions | `OrderRejected` | "Failed" includes business rejections |
| A17 | Unreadable file | Stored as rejected under `FILE#<s3 key>#<sequencer>`, reason `UNREADABLE_FILE`. S3 gives every upload its own `sequencer`, so one upload is one row, even if its event arrives twice | Every result must be in the database, even without an order ID | `load-order`, `reject-order` | The row has no real order ID |
| A18 | Under which key is an invalid order stored? | Always under a `FILE#…` key (as in A17), never under its order ID. The ID is kept in `orderIdInFile` | An invalid file must not damage a real order or use up its ID: the customer can correct the file and send it again with the same ID | `reject-order` | To find the row by order ID, search in `orderIdInFile` |
| A19 | Technical error in the middle | Undo and reject with `PROCESSING_ERROR`. After an unknown payment error, first look if the customer was charged (`ConfirmPayment`). The workflow ends in `OrderFailed`, not `OrderRejected` | The order must not stay `PROCESSING`, and a paid order should not be thrown away | Catch `States.ALL` on every step | Customer must re-order with a new ID |
| A20 | Test hooks in the order file | The optional `simulate` field triggers failures, while the stack parameter `EnableSimulation` is `true` (the default) | Tests must be repeatable | `process-payment`, `confirm-order`, `send-notification`, `reserve-inventory` | Whoever can upload a file can make that order fail or wait, but cannot get it without paying. A real shop must switch it off |
| A21 | Currency and time | One currency (USD). All timestamps in UTC | Spec uses `$`; UTC avoids daylight-saving problems | all | No multi-currency |

## 6. Deployment and configuration

Needed: an AWS account. Nothing has to be installed, because the commands run in AWS CloudShell, a
terminal inside the AWS console. [docs/aws-guide.md](docs/aws-guide.md) shows every click. In short:

```bash
BUCKET=se4458-deploy-$(aws sts get-caller-identity --query Account --output text)
aws s3 mb s3://$BUCKET
aws cloudformation package --template-file template.yaml --s3-bucket $BUCKET --output-template-file packaged.yaml
aws cloudformation deploy --template-file packaged.yaml --stack-name se4458-demo \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND
python3 db/seed.py --stage demo --region eu-north-1 --reset
aws s3 cp samples/t1_valid.json s3://<OrdersBucketName>/incoming/t1_valid.json
```

Local tests (no AWS account needed):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
```

Stack parameters:

- `EnableSimulation`: `true` by default, so the order files that simulate a failure or a delay (T6, T7,
  X1, X2, X3, X5) work. With `false` they are processed as normal orders. A real shop must use `false`.
- `ReportScheduleExpression` and `ReportPeriodMinutes`: always change them together. Demo:
  `rate(5 minutes)` and `5`. Production: `cron(0 23 * * ? *)` and `1440`.
- `ReportScheduleState`: `DISABLED` stops the reports. Set it after the demo.

Wait 15 minutes after the first deployment before you upload a file: AWS needs this time to switch on
file versions in the bucket.

To delete everything, first empty the buckets, because AWS does not delete a bucket that still has
files. Then delete the stack.

No credentials are stored in this repository; every Lambda uses its own IAM execution role with
access only to the tables and buckets it needs.

## 7. Monitoring

- Step Functions execution history: failed state in red, caught errors and retries in the event list.
- CloudWatch dashboard `se4458-demo-orders`: executions, p50/p95 duration, confirmed vs rejected
  orders, revenue, Lambda errors, report runs.
- Business metrics written by the Lambdas (Embedded Metric Format): `OrdersConfirmed`,
  `OrdersRejected` (also per `Reason`), `Revenue`, `DuplicateOrders`.
- Alarms: more than 20 rejections in 5 minutes; any workflow that failed for a technical reason (normal
  rejections do not count); any event in the dead-letter queue.
- X-Ray traces for both workflows and all Lambdas.
- Everything about one order: in CloudWatch Logs Insights, select the log groups
  `/se4458/demo/lambdas` (all 16 Lambdas) and `/aws/vendedlogs/states/se4458-demo-order-processing`
  (the workflow), then run:

  ```
  fields @timestamp, @logStream, @message
  | filter @message like /ORD-1007/
  | sort @timestamp asc
  ```

## 8. Tests

See [tests/test-results.md](tests/test-results.md).

## 9. Architecture and scalability questions

### 9.1 Workflow selection: why Standard and not Express?

We use **Standard** for both workflows.

| | Standard | Express | Our system |
|---|----------|---------|------------|
| **Reliability** | A step runs again only through our own Retry rules | The whole workflow can run twice | We take payments, so we want no hidden second run |
| **Duration** | Up to 1 year | Up to 5 minutes | A normal order is short. With every retry and time limit used, it can take about 88 minutes |
| **History** | Every step is kept for 90 days in the console | Only in the logs | We must see which step failed |
| **Volume** | Limited number of starts and steps per second | Much higher limits | Enough for normal days; section 9.4 looks at a peak |
| **Cost** | Per state transition | Per run and duration | 21 transitions per order |

Express is a good choice for thousands of short, simple jobs, such as checking a file. For example,
10,000 files with 3 states are 30,000 transitions, about $0.75 in Standard. Our order is different: it is
longer, it takes money and it can be undone.

**What this costs us:** 100,000 orders use 2,100,000 transitions, about **$53**. With Express it would be
about **$0.60** (section 11). We accept this: it is $0.0005 per order.

**Could Express work?** Yes. Every step can already run twice without damage. A mixed design would be
the best way to save money: the checks and the price calculation in an Express workflow, the payment
part in Standard. This is not implemented.

### 9.2 Database selection: DynamoDB and many Lambdas at once

Section 4 explains why we chose DynamoDB. When more Lambdas run at the same time:

- **Connections:** each Lambda sends normal HTTPS requests. With RDS, each running Lambda would hold a
  database connection, and the connections could run out. RDS would need RDS Proxy in between.
- **Capacity:** the tables are on-demand and grow with the load. If DynamoDB is too busy for a moment,
  the request is repeated: first by the AWS library, then by the Retry rules of the workflow.
- **Correct data:** this does not depend on the load. Every write that changes stock, money or the
  status of an order has a condition, so a late or repeated write changes nothing.
- **Weak point:** one very popular product is one row. If many orders change this row at the same
  moment, some transactions conflict and must try again.

### 9.3 Parallel processing: what runs in parallel, what does not?

**In parallel**

- The customer check and the product checks (`RunChecks`). They read different tables, and neither needs
  the result of the other.
- The products of one order (`CheckEachItem`, 5 at a time). Each check reads only its own product.
- Different orders. Each file has its own workflow run.

**One after another**

| Step | Must wait for | Because |
|------|---------------|---------|
| `ValidateOrder` | `LoadOrder` | It needs the content of the file |
| `ClaimOrder` | `ValidateOrder` | An invalid file must not use up an order ID |
| `RunChecks` | `ClaimOrder` | A duplicate should stop before any more work is done |
| `CalculateTotal` | `RunChecks` | It needs the prices |
| `ReserveInventory` | `RunChecks` | No stock should be held for a blocked customer |
| `ProcessPayment` | `CalculateTotal`, `ReserveInventory` | It needs the total, and nobody should pay for a product that is gone |
| `ConfirmOrder` | `ConfirmPayment` | Only a paid order can be confirmed |
| `SendNotification` | `ConfirmOrder` or `RejectOrder` | It needs the result |

The stock is **not** taken inside the Map. The Map could take product 1 and then fail on product 2. One
transaction takes all products or none.

### 9.4 Scalability: 100,000 order files in one hour

This is about 28 orders per second on average: about 590 state transitions and 330 Lambda calls per
second. We did no load test; these numbers are calculated.

**The average would fit, a burst would not.** The default limits in our region (eu-north-1, December
2026) are 150 new workflow runs and 800 transitions per second. A new AWS account can have lower limits.
If all files arrived within a few minutes, these would be the bottlenecks:

1. **Step Functions.** Above the limit, workflows start later and run more slowly. EventBridge tries to
   start them again for up to 24 hours. After that, the event goes to the dead-letter queue.
2. **Lambda.** An account can run 1,000 Lambdas at once by default, and all functions share this number.
   A call above the limit is refused, and our Retry rules repeat it.
3. **One popular product.** All its orders change the same row in `Products`. After too many conflicts an
   order is rejected with `PROCESSING_ERROR`.
4. **The payment provider.** Ours is simulated. A real one has its own limit.
5. **The report index.** All orders of one day have the same partition key.

**How Amazon SQS would help** (not implemented; we use SQS only for the dead-letter queue):

```
S3 -> EventBridge -> SQS queue -> small Lambda that starts workflows at a limited rate -> Step Functions
```

- The queue takes the whole burst at once. The workflow, the database and the payment provider then get
  a steady number of orders that we choose.
- Orders wait in the queue and are not lost. A message that fails several times goes to a dead-letter
  queue, where we can look at it.
- The length of the queue shows how far behind we are, and an alarm can watch it.
- **The price:** in a peak, an order may wait some minutes. SQS can also deliver a message twice, but
  `ClaimOrder` already ignores the same order the second time.

With a real shop, customers would not write to the bucket directly. The shop would give each upload a
short-lived, signed S3 link.

### 9.5 Data consistency and reliability

**Two customers want the last unit.** Both orders can pass the first check, because both see one unit.
Then `ReserveInventory` decides: it takes one unit **only if** at least one is left. DynamoDB does the two
writes one after the other. The first order gets the unit. The second one fails the condition and is
rejected with `INSUFFICIENT_STOCK`, **before** its payment. The stock can never go below zero (test X2).

In RDS we would lock the row instead. A FIFO queue would also work, because it handles the orders one by
one, but it is slower.

**The payment works, but a later step fails.** The workflow undoes its steps, the last one first (saga
pattern): `RefundPayment`, `ReleaseInventory`, `RejectOrder`. The customer gets the money back, the stock
is available again, and the order is stored as rejected (test X3). Two special cases:

- **Only the answer was lost.** Before anything is undone, the undo step reads the order again. If it is
  already `CONFIRMED`, it stays confirmed.
- **Only the notification failed.** The order stays confirmed and nothing is refunded (test X1).

**No double payment.** `Payments` has one row per order ID. If `ProcessPayment` runs again, it finds the
payment that is already there and returns it.

**Stopped runs.** If a workflow stops inside the undo, or is stopped by hand, `recover-orders` finds the order
in the sparse index `byOpenState` (partition `openState`, sort `createdAt`) and finishes the undo. Orders
written before this index existed have no `openState` and are not found.

## 10. Known limitations

| # | Limitation |
|---|------------|
| L1 | Payment, refund and customer message are simulated |
| L2 | An order ID cannot be used again after a rejection, except when the file was invalid (A18) |
| L3 | If a workflow is stopped by hand, or an undo step fails 9 times, the order stays `PROCESSING` or `CANCELLING` until `recover-orders` finishes the undo (every 15 minutes, only for runs that are no longer running). The customer is not notified then. An order it cannot undo raises the alarm `order-recovery-failed` and needs a person |
| L4 | Many orders for one product at the same moment can conflict. After the retries, an order can be rejected with `PROCESSING_ERROR` |
| L5 | A failed notification is recorded but not sent again |
| L6 | The report index has one partition per day. A very high load would need several |
| L7 | The price is fixed at the product check, shortly before the payment |
| L8 | There is no SQS queue in front of the workflow. A large burst can reach the AWS limits (section 9.4) |
| L9 | Normal rejections are also red in Step Functions (A16). Our alarm for failed workflows ignores them |
| L10 | There was no load test |
| L11 | If `send-notification` stops after sending and before saving `SENT`, the customer gets the message twice |
| L12 | The orders bucket keeps every version of every file. Old versions are never deleted, so storage grows |

## 11. Cost analysis

**Short answer:** the demo costs a few cents. We sent the same orders through AWS and through a small copy on
Azure. For this design AWS is cheaper: about $61 against at least $76 for 100,000 orders. Section 11.4 has the
comparison and the reasons for AWS.

Almost every service we use is paid per use: when no order arrives and the schedule is off, there is almost
nothing to pay. The numbers below are calculated from list prices, not taken from a bill.

- **Prices:** AWS public price list for eu-north-1 (Stockholm), December 2026, in USD without tax.
- **Usage:** one confirmed order with two items, counted in a local run of the workflow file.
- **Assumed:** 0.1 s per Lambda call (256 MB) and 100 KB of logs per order.
- **Checked on AWS** (27 December 2026): a normal order with two items wrote about 100 KB of logs, and most
  Lambda calls took 0.04 to 0.09 s. So the assumptions fit.
- **Not in the table:** X-Ray traces, at most $0.50 per 100,000 orders; and 3 alarms and 12 metrics, together
  about $4 a month at any number of orders. The free amounts cover most of this for a small shop.

### 11.1 Cost of orders

| Service | One order uses | Price | 100,000 orders |
|---------|----------------|-------|----------------|
| Step Functions (Standard) | 21 state transitions | $0.025 per 1,000 | $52.50 |
| CloudWatch Logs | about 100 KB | $0.54 per GB | $5.40 |
| DynamoDB (on-demand) | 21 write units, 6 read units | $0.67 and $0.1345 per million | $1.49 |
| Lambda (arm64) | 12 calls | $0.20 per million calls + $0.0000133 per GB-second | $0.64 |
| S3 | 1 upload, 1 read | $0.005 per 1,000 and $0.0004 per 1,000 | $0.54 |
| EventBridge | 1 event | $1.00 per million | $0.10 |
| **Total** | | | **about $61** |

- One order costs about **$0.0006**. A peak hour of 100,000 orders costs about **$61**.
- A normal month with 5,000 orders a day (150,000 orders) costs about **$91**.
- Free tiers are not subtracted here. Each retry adds one transition, and each extra product adds one
  transition, one Lambda call and a few database units.
- Orders that stop early are cheaper: a duplicate and an invalid order use 8 transitions.

### 11.2 Cost of the demo

| Part | State transitions |
|------|-------------------|
| 50 test orders (all tests, run twice) | 1,050 |
| Reports every 5 minutes for one day (288 × 7) | 2,016 |
| **Total** | **about 3,100** |

These transitions cost **$0.08**, and the other services add only a few cents. The first 4,000 transitions of
a month are free, and new AWS accounts also have credits, so we expect to pay **nothing**.

**Measured so far:** the complete test run on AWS (19 workflow runs and 8 reports) used about 390
transitions, 1.6 MB of logs and 241 write units. At list price that is **about 1 cent**.

**The schedule is the part to watch.** It runs even when there are no orders. After two days it has
used the whole free amount, and a full month costs about $1.40. So it is switched off after the demo
(section 6).

### 11.3 What the cost means for the design

- **Standard or Express.** Step Functions is 87% of the cost. Express would cost about $0.60 instead of
  $53 per 100,000 orders. We pay more for a full history of every step and for steps that are not
  repeated unless we ask for it, because this workflow takes payments (section 9.1).
- **DynamoDB or RDS.** On-demand tables cost nothing per hour. An RDS instance is paid for every hour
  it runs, also without orders.
- **How to save more** (not implemented): move the checks and the price calculation, which only read,
  into an Express workflow; and log only errors in production instead of every step.

### 11.4 AWS or Azure

The course allows Azure too, so we tested both. We built a small copy of the order workflow on Azure and sent
the same orders to both clouds on 27 December 2026: 5 valid orders, 5 without enough stock and 5 with a declined
payment. All 15 orders ended the same way on both. The copy was only a price test: it has no reports, no
alarms and no duplicate-event queue, and it is not part of this repository.

The table shows the measured use of one **valid order** with two items, multiplied by the list price, for
100,000 orders and without free amounts. It is not taken from a bill.

| Part | AWS (Stockholm) | | Azure (Poland Central) | |
|------|-----------------|---:|------------------------|---:|
| Workflow | Step Functions, 21 transitions | $52.50 | Logic Apps, 19 steps | $47.50 |
| Functions | Lambda, 12 calls | $1.19 | Azure Functions (Flex Consumption), 12 calls | $5.69 |
| Database | DynamoDB, 21.2 write and 6 read units | $1.50 | Cosmos DB serverless, 106 request units | $3.23 |
| Logs | CloudWatch Logs, 103 KB | $5.57 | Log Analytics, at least 65 KB | $19.38 |
| Files | S3 | $0.54 | Blob Storage | $0.58 |
| Events | EventBridge | $0.10 | Event Grid | $0.06 |
| **Total** | | **$61.40** | | **at least $76.44** |

The other two order types, calculated in the same way:

| 100,000 orders of one type | AWS | Azure |
|----------------------------|----:|------:|
| Valid order | $61 | at least $76 |
| Not enough stock | $47 | at least $52 |
| Payment declined, stock given back | $57 | at least $72 |

- **The workflow is a little cheaper on Azure.** One step costs $0.000025 on both. Logic Apps counted only 19,
  because its choices and endings are built a little differently.
- **The logs make the difference.** Azure asks $2.99 per GB and AWS $0.54.
- **Functions cost more on Azure.** Flex Consumption counts at least 1 second for a call, and most of our calls
  need less than 0.1 s. The older, cheaper plan was refused for Linux in the region we used.
- **The AWS Lambda price is on the high side.** The valid orders were the first after a break, so many Lambdas
  had to start first. With warm Lambdas it is about $0.64 (section 11.1).

**What we could not measure:** the Logic Apps workflow logs had not arrived when we calculated this, and
the saved run history of Logic Apps is not included. Both would make Azure more expensive, so we write "at least".
The Azure function time is an average over all calls of the test, 16 orders in total. With many orders at the same
time it can be lower, because calls that run together share the time.

**Azure can be cheaper with another design:** with Durable Functions the workflow is Python code inside Azure
Functions. We did not test this. Our rough estimate for the workflow part is about $10 instead of $53. AWS has
a similar cheap option, Express, and we did not choose it for the reasons in section 9.1.

**Why AWS**

1. The assignment describes Step Functions, Lambda and EventBridge and asks for the workflow in Amazon States
   Language. On Azure the workflow would have to be written again.
2. Every step of an order is visible and saved. That is what we need when a payment goes wrong.
3. One DynamoDB transaction changes the stock, the order and the payment together, or nothing. Cosmos DB has no
   transaction across containers, so our Azure copy had to write one after another and undo by hand.
4. In our test this design was cheaper on AWS. For the demo the price does not decide: it is a few cents on
   both. Azure's advantage would be the student credit, and we do not need it for this amount.
5. For a real shop with 100,000 orders an hour the price would matter. Then we would first move the read-only
   checks into an Express workflow (section 11.3) and not change the cloud.

Sources: AWS price list (`pricing.us-east-1.amazonaws.com`), pricing pages of
[Step Functions](https://aws.amazon.com/step-functions/pricing/) and
[EventBridge](https://aws.amazon.com/eventbridge/pricing/),
[Azure retail prices](https://prices.azure.com/api/retail/prices) (region Poland Central),
[how Logic Apps counts steps](https://learn.microsoft.com/en-us/azure/logic-apps/logic-apps-pricing),
[how Flex Consumption is billed](https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-plan), and
[how Durable Functions is billed](https://learn.microsoft.com/en-us/azure/azure-functions/durable/durable-functions-billing).
All prices were checked on 27 December 2026.
