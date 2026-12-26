# Serverless Order Processing with AWS Workflows

SE 4458 Software Architecture & Design of Modern Large Scale Systems, Assignment 3 (Group A).

- Demo video: TODO (unlisted YouTube link)
- Design notes and requirements checklist: [docs/design.md](docs/design.md)

## Where to find each required item

| Required (spec §9.1) | Location |
|----------------------|----------|
| Lambda source code | `src/handlers/<function>.py` (12 functions, Python), shared code in `src/lib/` |
| Step Functions definitions (ASL JSON) | `statemachines/order.asl.json`, `statemachines/report.asl.json` |
| EventBridge event rule | `template.yaml` → `OrderProcessingStateMachine` → `Events.OrderUploaded` |
| EventBridge Scheduler configuration | `template.yaml` → `ReportStateMachine` → `Events.ReportSchedule` |
| DynamoDB data model | `db/data-model.md`, tables in `template.yaml` |
| Database initialization / sample data | `db/seed.py`, `db/seed-data.json` |
| Sample order files and test data | `samples/` |
| Architecture diagram | `docs/architecture.png` |
| Test scenarios and results | `tests/test-results.md` |
| Monitoring (dashboard, alarms) | `template.yaml` → `OrdersDashboard`, `RejectionSpikeAlarm`, `LostOrderEventsAlarm` |

## 1. Application overview

TODO: 1 paragraph. Orders arrive as JSON files in S3; EventBridge starts a Step Functions
workflow that validates, checks, reserves stock, charges, confirms and notifies; a scheduled
workflow writes a summary report to S3.

## 2. System architecture

![Architecture](docs/architecture.png)

All Lambdas are written in Python and run on `python3.14` (arm64). They are deployed from one small
package (`src/`), each as its own function with its own IAM role. Money is stored and passed as
whole cents (2500 = 25.00 USD), because floating-point numbers cannot hold every cent exactly.

TODO: describe each component (S3 orders bucket, EventBridge rule + dead-letter queue,
order workflow, 12 Lambdas, DynamoDB tables, EventBridge Scheduler, report workflow, S3 reports
bucket, CloudWatch / X-Ray). Source: docs/design.md §4.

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
| confirm-order | Write order items and set CONFIRMED, checked against the payment |
| reject-order | Compensation: give stock back, refund, set REJECTED |
| send-notification | Simulated customer notification |
| build-report | Summary for the reporting window |

## 3. Workflows

### 3.1 Order processing (`statemachines/order.asl.json`)

TODO: exported graph image + state-by-state description (docs/design.md §6.1).

### 3.2 Scheduled report (`statemachines/report.asl.json`)

TODO: graph image + description (docs/design.md §6.2).

## 4. Database design and selection

See [db/data-model.md](db/data-model.md). TODO: summary and why DynamoDB (docs/design.md §7.2).

## 5. Business assumptions and design decisions

Each row: scenario or ambiguity → decision → reason → where in the code → limitation.

| # | Scenario / ambiguity | Decision | Reason | In the implementation | Limitation |
|---|----------------------|----------|--------|-----------------------|------------|
| A1 | What is a valid order? | `orderId`: only capital letters, digits and `-` (max 64 chars, no `-` first). `customerId`: non-empty string (max 64 chars). 1–20 items. Each item: `productId` string, `quantity` integer 1–100. No repeated `productId`. `paymentMethod` in `CREDIT_CARD`, `DEBIT_CARD`, `PAYPAL`. `deliveryType` in `STANDARD`, `EXPRESS`. File is a JSON object without repeated field names, at most 100 KB (also after parsing: `1e15` becomes `1000000000000000.0`) | Reject bad data before any database work. One way to write an ID: with `ord-1` or an extra space, the same order would look new and be charged again. No repeated product: a transaction cannot update one item twice | `validate-order`, `load-order` | Lists and limits are fixed in code |
| A2 | When is inventory updated? | Stock is taken before payment and given back if the order is not confirmed. Only confirmed orders change stock permanently | A customer is never charged for a unit that is gone | `reserve-inventory`, `reject-order` | A crashed execution can leave stock held (L3) |
| A3 | Temporary vs permanent payment failure | Temporary = timeout or throttling → retry 3× with backoff. Permanent = declined → no retry. Retries used up → rejected | Retrying a declined card cannot succeed; retrying a timeout often does | `process-payment`, Retry and Catch on `ProcessPayment` | Simulated through the `simulate` field |
| A4 | Payment succeeds, later step fails | Refund, give stock back, reject: one transaction. If the order was in fact confirmed, keep it | Saga compensation. The customer never pays for an unconfirmed order | `reject-order`, Catch on `ConfirmOrder` | Refund is simulated; a real one is an external call (docs/design.md §7.4) |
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
| A17 | Unreadable file, or a file that was replaced before it was read | Stored as rejected under `FILE#<s3 key>#<sequencer>`, reason `UNREADABLE_FILE`. S3 gives every upload its own `sequencer`, so one upload is one row, even if its event arrives twice | Every result must be in the database, even without an order ID | `load-order`, `reject-order` | The row has no real order ID. The content of a replaced file is lost (L12) |
| A18 | Under which key is an invalid order stored? | Always under a `FILE#…` key (as in A17), never under its order ID. The ID is kept in `orderIdInFile` | An invalid file must not damage a real order or use up its ID: the customer can correct the file and send it again with the same ID | `reject-order` | To find the row by order ID, search in `orderIdInFile` |
| A19 | Technical error in the middle | Compensate and reject with `PROCESSING_ERROR` | The order must not stay `PROCESSING` | Catch `States.ALL` → `RejectOrder` (`RecordInvalidOrder` if `claim-order` failed) | Customer must re-order with a new ID |
| A20 | Test hooks in the order file | The optional `simulate` field triggers failures, only when the stack parameter `EnableSimulation` is `true` (default `false`) | Tests must be repeatable | `process-payment`, `confirm-order`, `send-notification`, `reserve-inventory` | Must be off in production |
| A21 | Currency and time | One currency (USD). All timestamps in UTC | Spec uses `$`; UTC avoids daylight-saving problems | all | No multi-currency |

## 6. Deployment and configuration

TODO: prerequisites (AWS CLI logged in, SAM CLI, Python 3.14: `sam build` needs the same version
as the Lambdas), then:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
sam build
sam deploy --guided
python db/seed.py --stage demo --reset
aws s3 cp samples/t1_valid.json s3://<OrdersBucketName>/incoming/t1_valid.json
```

All commands use the login and the region of your AWS profile. For a named profile, run
`export AWS_PROFILE=<profile>` first.

`sam deploy --guided` asks for these stack parameters:

- `EnableSimulation`: answer `true` for the test run. Otherwise the order files that simulate a
  failure or a delay (T6, T7, X1, X2, X3, X5) are processed as normal orders. The default is `false`, as in
  production.
- `ReportScheduleExpression` and `ReportPeriodMinutes`: always change them together. Demo:
  `rate(5 minutes)` and `5`. Production: `cron(0 23 * * ? *)` and `1440`.
- `ReportScheduleState`: `DISABLED` stops the reports.

Clean-up after the demo. First stop the schedule:

```bash
sam deploy --parameter-overrides ReportScheduleState=DISABLED
```

Wait two minutes so that a running report can finish. Then empty both buckets, because AWS does not
delete a bucket that still has files, and delete the stack:

```bash
aws s3 rm s3://<OrdersBucketName> --recursive
aws s3 rm s3://<ReportsBucketName> --recursive
sam delete
```

No credentials are stored in this repository; every Lambda uses its own IAM execution role with
access only to the tables and buckets it needs.

## 7. Monitoring

- Step Functions execution history: failed state in red, caught errors and retries in the event list.
- CloudWatch dashboard `se4458-demo-orders`: executions, p50/p95 duration, confirmed vs rejected
  orders, revenue, Lambda errors, report runs.
- Business metrics written by the Lambdas (Embedded Metric Format): `OrdersConfirmed`,
  `OrdersRejected` (also per `Reason`), `Revenue`, `DuplicateOrders`.
- Alarms: more than 20 rejections in 5 minutes; any event in the dead-letter queue.
- X-Ray traces for both workflows and all Lambdas.
- Everything about one order: in CloudWatch Logs Insights, select the log groups
  `/se4458/demo/lambdas` (all 12 Lambdas) and `/aws/vendedlogs/states/se4458-demo-order-processing`
  (the workflow), then run:

  ```
  fields @timestamp, @logStream, @message
  | filter @message like /ORD-1007/
  | sort @timestamp asc
  ```

## 8. Tests

See [tests/test-results.md](tests/test-results.md).

## 9. Architecture and scalability questions

TODO: answer each from this implementation (notes in docs/design.md §9).

1. **Workflow selection (Standard vs Express).** Address the lecture's argument directly
   (week 6, slides 20–21: Express for thousands of short file validations, priced per
   execution instead of per transition). Count our transitions per order and price both.
2. **Database selection (RDS vs DynamoDB), concurrent Lambdas.**
3. **Parallel processing: what runs in parallel, what is sequential and why.**
4. **100,000 order files in one hour: bottlenecks, and how SQS would help.** Use the lecture's
   upload pipeline (week 6, slide 22): presigned upload URL → raw storage → queue / event bus →
   workflow engine, with the queue levelling the load.
5. **Data consistency: last unit bought twice; payment succeeds but a later step fails.**

## 10. Known limitations

TODO: copy from docs/design.md §9.1.

## 11. Cost analysis

Every service we use is paid per use: when no order arrives and the schedule is off, there is almost
nothing to pay. The numbers below are estimates, made before deployment.

- **Prices:** AWS public price list for eu-north-1 (Stockholm), December 2026, in USD without tax.
- **Usage:** one confirmed order with two items, counted in a local run of the workflow file.
- **Assumed:** 0.1 s per Lambda call (256 MB) and 100 KB of logs per order.

TODO after the demo: compare with the real cost in AWS Billing.

### 11.1 Cost of orders

| Service | One order uses | Price | 100,000 orders |
|---------|----------------|-------|----------------|
| Step Functions (Standard) | 20 state transitions | $0.025 per 1,000 | $50.00 |
| CloudWatch Logs | about 100 KB | $0.54 per GB | $5.40 |
| DynamoDB (on-demand) | 21 write units, 5 read units | $0.67 and $0.1345 per million | $1.47 |
| Lambda (arm64) | 11 calls | $0.20 per million calls + $0.0000133 per GB-second | $0.59 |
| S3 | 1 upload, 1 read | $0.005 per 1,000 and $0.0004 per 1,000 | $0.54 |
| EventBridge | 1 event | $1.00 per million | $0.10 |
| **Total** | | | **about $58** |

- One order costs about **$0.0006**. A peak hour of 100,000 orders costs about **$58**.
- A normal month with 5,000 orders a day (150,000 orders) costs about **$87**.
- Free tiers are not subtracted here. Each retry adds one transition, and each extra product adds one
  transition, one Lambda call and a few database units.
- Orders that stop early are cheaper: a duplicate uses 8 transitions and an invalid order 7.

### 11.2 Cost of the demo

| Part | State transitions |
|------|-------------------|
| 50 test orders (all tests, run twice) | 1,000 |
| Reports every 5 minutes for one day (288 × 7) | 2,016 |
| **Total** | **about 3,000** |

The first 4,000 transitions of a month are free, so the demo should cost **about $0**. Without the
free tier, these transitions would cost $0.08. The other services add only a few cents.

**The schedule is the part to watch.** It runs even when there are no orders. After two days it has
used the whole free amount, and a full month costs about $1.40. So it is switched off after the demo
(section 6).

### 11.3 What the cost means for the design

- **Standard or Express.** Step Functions is 86% of the cost. Express would cost about $0.60 instead of
  $50 per 100,000 orders. We pay more for a full history of every step and for steps that are not
  repeated unless we ask for it, because this workflow takes payments (section 9, question 1).
- **DynamoDB or RDS.** On-demand tables cost nothing per hour. An RDS instance is paid for every hour
  it runs, also without orders.
- **How to save more** (not implemented): move the checks and the price calculation, which only read,
  into an Express workflow; and log only errors in production instead of every step.

### 11.4 AWS or Azure

The same system could be built with Azure Logic Apps, Azure Functions and Event Grid.

| | AWS (used here) | Azure (Consumption plan) |
|---|-----------------|--------------------------|
| One workflow step | $0.000025 | $0.000025 for a built-in action, $0.000125 for a standard connector |
| Free steps per month | 4,000 | 4,000 |
| One million function calls | $0.20 | $0.20 |

The steps cost the same, or more where a connector is needed, so Azure would not be cheaper. Its
advantage is only that student credit can pay the bill. The demo costs almost nothing on AWS, so we
stayed with AWS, which the assignment describes.

Sources: AWS price list (`pricing.us-east-1.amazonaws.com`), pricing pages of
[Step Functions](https://aws.amazon.com/step-functions/pricing/) and
[EventBridge](https://aws.amazon.com/eventbridge/pricing/),
[Azure retail prices](https://prices.azure.com/api/retail/prices) (region Sweden Central), and
[how Logic Apps counts steps](https://learn.microsoft.com/en-us/azure/logic-apps/logic-apps-pricing).
