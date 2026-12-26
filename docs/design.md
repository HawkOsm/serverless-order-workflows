# Design: Serverless Order Processing (SE 4458 Assignment 3, Group A)

This file holds the design decisions, the reasons for them, and the checklist of required features.
The README gives the overview and refers to the sections of this file.

## 1. Goals

1. Every requirement is easy to find: in a file, in the README, and in the video (§2).
2. The system stays correct when a step fails, runs twice, or meets another order. This is solved in
   code, not only described (§3).

## 2. Requirements checklist

"Where" is the file or state that satisfies the item. "Shown by" is the test or video moment
that proves it. Tick the last column while building.

### 2.1 Business rules (spec §4)

| # | Rule | Where | Shown by | Done |
|---|------|-------|----------|------|
| B1 | Invalid order information → reject | `validate-order`, Choice `IsOrderValid`, `RecordInvalidOrder` | T2, X4 | ☐ |
| B2 | Insufficient availability → reject | `check-product` (Map) + Choice `ChecksPassed`; `reserve-inventory` condition | T3, X2 | ☐ |
| B3 | Blocked customer → reject | `check-customer` + Choice `ChecksPassed` | T4 | ☐ |
| B4 | Amount above $500 → 10% discount | `calculate-total` | T5, unit test | ☐ |
| B5 | Express delivery → +$15 | `calculate-total` | T1 | ☐ |
| B6 | Successful payment → confirm | `process-payment` → `confirm-order` | T1 | ☐ |
| B7 | Temporary payment failure → retry | Retry on `ProcessPayment` for `PaymentTemporaryError` | T6 | ☐ |
| B8 | Permanent payment failure → reject | Catch on `ProcessPayment` → `RejectOrder` | T7 | ☐ |
| B9 | Duplicate → no second payment, no second stock deduction | `claim-order` conditional put, Choice `IsDuplicate` | T8, X6 | ☐ |
| B10 | Notification failure → handled, payment not repeated | Catch on `SendNotification` → `RecordNotificationFailure` | X1 | ☐ |
| B11 | Completed order → inventory updated | `reserve-inventory` (takes stock), `confirm-order` (makes it final) | T9 | ☐ |
| B12 | Price change → old order amounts unchanged | `OrderItems.unitPrice`, `Orders.totalAmount` are stored copies | T10 | ☐ |
| B13 | Availability, prices, eligibility come from the database | `check-customer`, `check-product` read DynamoDB; nothing hardcoded | T1, video | ☐ |

### 2.2 Technical requirements (spec §5)

| # | Requirement | Where | Shown by | Done |
|---|-------------|-------|----------|------|
| C1 | At least 5 independent Lambdas, one responsibility each | `src/` (12 functions, table in §4.2) | Lambda console in video | ☐ |
| C2 | Not one big Lambda | Orchestration is only in `statemachines/order.asl.json` | Graph view | ☐ |
| C3 | Two Step Functions workflows | `statemachines/order.asl.json`, `statemachines/report.asl.json` | Video | ☐ |
| C4 | Task states call Lambdas | 12 Lambda Task states in the order workflow (11 functions; `reject-order` is used by two states) | Graph view | ☐ |
| C5 | Choice state | `IsOrderValid`, `IsDuplicate`, `ChecksPassed`, `RouteOutcome` | T2, T4, T8 | ☐ |
| C6 | Parallel state | `RunChecks` (customer check ∥ product checks) | T1 graph | ☐ |
| C7 | Map state over order items | `CheckEachItem` inside `RunChecks` | T5 (3 iterations) | ☐ |
| C8 | Retry for temporary failures | `ProcessPayment` (payment); every Lambda Task (service errors and timeouts); every step before the notification that uses the database or S3 (any error that may pass); `ReserveInventory`, `ProcessPayment`, `ConfirmOrder` (transaction conflicts) | T6 | ☐ |
| C9 | Catch for error handling | `LoadOrder`, `ValidateOrder`, `ClaimOrder`, `RunChecks`, `CalculateTotal`, `ReserveInventory`, `ProcessPayment`, `ConfirmOrder`, `SendNotification`, `RecordNotificationFailure` | T7, X1, X3 | ☐ |
| C10 | Termination states | `OrderConfirmed` (Succeed), `DuplicateIgnored` (Succeed), `OrderRejected` (Fail), `OrderStuck` (Fail); report: `ReportStored` (Succeed), `ReportFailed` (Fail) | Executions list | ☐ |
| C11 | Standard or Express, justified | §7.1, README §9 Q1 | README | ☐ |
| C12 | Order arrives as a JSON file in S3 | `OrdersBucket`, prefix `incoming/` | T1 | ☐ |
| C13 | S3 generates an event | `EventBridgeConfiguration: EventBridgeEnabled: true` on `OrdersBucket` in `template.yaml` | Video | ☐ |
| C14 | EventBridge picks the relevant event | rule `se4458-<stage>-order-uploaded` in `template.yaml` | EventBridge console | ☐ |
| C15 | Workflow starts automatically (no manual start) | rule target = order state machine | T1 in video: upload, then the execution appears | ☐ |
| C16 | Order is read and processed | `load-order` reads the file from S3 | T1 | ☐ |
| C17 | Result persisted in the database | `Orders` row for **every** outcome, including rejections | T1–T4 | ☐ |
| C18 | Rule filters events; no unnecessary or recursive runs | Pattern: source, detail-type, bucket name, key `incoming/*.json`. Reports go to another bucket. No role can write to the orders bucket (§6.1) | X8 | ☐ |
| C19 | EventBridge Scheduler runs the report workflow | `ReportSchedule` (`ScheduleV2`) in `template.yaml` | T11 | ☐ |
| C20 | Report: total processed, successful, rejected, revenue, generation timestamp | `build-report` output (§6.3) | T11 | ☐ |
| C21 | Report reads orders from the database | `build-report` queries the `byProcessedDate` index | T11 | ☐ |
| C22 | Report stored in S3 | `StoreReport` writes to `ReportsBucket` | T11 | ☐ |
| C23 | Reporting period chosen and documented | A8, §6.2 | README | ☐ |
| C24 | Report runs without manual action | schedule `rate(5 minutes)` for the demo | T11 | ☐ |
| C25 | RDS or DynamoDB | DynamoDB, 5 tables (§5) | DynamoDB console | ☐ |
| C26 | Customers: id, name, eligibility status | `Customers` table | Video | ☐ |
| C27 | Products: id, name, unit price, available quantity | `Products` table | Video | ☐ |
| C28 | Orders: id, customer id, status, total amount, processing timestamp | `Orders` table (`status`, `totalAmount`, `processedAt`) | Video | ☐ |
| C29 | Order items: order id, product id, quantity, unit price at purchase | `OrderItems` table | T10 | ☐ |
| C30 | S3 only for order files and reports, not as a database | All state is in DynamoDB | – | ☐ |
| C31 | No in-memory, hardcoded or local-file data as primary storage | `db/seed.py` loads DynamoDB; Lambdas keep no data | Code review | ☐ |
| C32 | Monitoring: Step Functions history + CloudWatch | State machine logging level ALL, JSON Lambda logs with `orderId`, X-Ray (§6.4) | Video | ☐ |
| C33 | Can say which step failed and how it was handled | Graph view + stored `rejectionReason` | T7, X3 | ☐ |

### 2.3 Repository contents (spec §9.1)

| # | Must be in the repository | Path | Done |
|---|---------------------------|------|------|
| R1 | All Lambda source code | `src/handlers/<function>.py` | ☐ |
| R2 | Workflow definitions in ASL (JSON) | `statemachines/order.asl.json`, `statemachines/report.asl.json` | ☐ |
| R3 | EventBridge rule configuration | `template.yaml` → `OrderProcessingStateMachine.Events.OrderUploaded` | ☐ |
| R4 | EventBridge Scheduler configuration | `template.yaml` → `ReportStateMachine.Events.ReportSchedule` | ☐ |
| R5 | Database schema / data model | `db/data-model.md` | ☐ |
| R6 | Initialization script or sample data | `db/seed.py`, `db/seed-data.json` | ☐ |
| R7 | Sample order files and test data | `samples/*.json` | ☐ |
| R8 | Architecture diagram **made by the student** | `docs/architecture.png` (+ editable source file) | ☐ |
| R9 | Test scenarios and results | `tests/test-results.md`, `docs/screenshots/` | ☐ |
| R10 | README | `README.md` | ☐ |
| R11 | No credentials, keys or passwords in the repository | §3, row "Committed secret" | ☐ |
| R12 | Repository is accessible to the instructor | GitHub repository settings | ☐ |

R3 and R4 live inside `template.yaml`. The README has a table "Where to find each required item"
with these exact paths.

### 2.4 README sections (spec §9.1)

| # | Section | README heading | Done |
|---|---------|----------------|------|
| D1 | Application overview | §1 | ☐ |
| D2 | System architecture description | §2 | ☐ |
| D3 | Workflow descriptions | §3 | ☐ |
| D4 | Database design and selection | §4 | ☐ |
| D5 | Business assumptions and design decisions (5 fields each) | §5 | ☐ |
| D6 | Deployment and configuration instructions | §6 | ☐ |
| D7 | Answers to the 5 architecture questions | §9 | ☐ |
| D8 | Known limitations | §10 | ☐ |
| D9 | Cost analysis (asked for by the instructor later) | §11 | ☐ |

### 2.5 Mandatory tests (spec §7)

T1–T11 must each have input, expected result and actual result in `tests/test-results.md`.
The full plan is in §10.

### 2.6 Video (spec §9.2), 5–10 minutes

| # | Must be shown | Planned moment |
|---|---------------|----------------|
| V1 | Overall architecture | Diagram, first 45 s |
| V2 | Deployed Lambda functions | Lambda console list |
| V3 | Database structure and stored data | DynamoDB tables + seed rows |
| V4 | Both workflows in Step Functions | Two graphs |
| V5 | Automatic start after S3 upload | Upload T1, execution appears by itself |
| V6 | Choice, Parallel and Map execution | T1 or T5 execution graph |
| V7 | Successful and unsuccessful processing | T1 (green), T4 and T7 (red) |
| V8 | Database updates after success | `Orders`, `OrderItems`, `Products` stock |
| V9 | Retry and error handling | T6 history (retries), X3 (refund path) |
| V10 | Duplicate handling | T8 second upload → `DuplicateIgnored` |
| V11 | Automatic run by EventBridge Scheduler | Schedule + executions it started |
| V12 | Report stored in S3 | Open the JSON |
| V13 | Short explanation of main decisions and assumptions | Spoken during V1 and V7–V10 |

A slide show without the working system does not count. After recording: disable the schedule
and delete the stack.

## 3. Robustness: risks and our answer

Each row is a typical weak point of such a system, what it would look like here, and the mechanism
in code that closes it.

| Risk | Here it would be | Mechanism | Proof |
|------|------------------|-----------|-------|
| Billing snapshot inconsistency | Order total computed from prices that later change, or from two different reads | `check-product` reads each price **once**. That value flows to `calculate-total`, to the payment amount, to `OrderItems.unitPrice` and to `Orders.totalAmount`. After that step nobody reads `Products.unitPrice` again. The report sums the stored `totalAmount`. | T10 |
| Concurrent bill calculation | Two executions work on the same order, or two orders take the same last unit | One execution owns an order: `claim-order` writes the row with `attribute_not_exists(orderId)`. Stock is taken with a condition `availableQuantity >= :q` in one transaction for all items. | T8, X2, X6 |
| Unsafe payment confirmation matching | An order is confirmed without checking that the payment belongs to it and has the right amount | The `confirm-order` transaction contains a condition check on `Payments`: `status = CAPTURED AND amount = :total` for this `orderId`. It also requires `Orders.executionId` to be the current execution. | Code, X3 |
| Concurrent payment confirmations | Two payments or two confirmations for one order | `Payments` has `orderId` as key and is written with `attribute_not_exists(orderId)`. `Orders.status` moves `PROCESSING → CONFIRMED` only under the condition `status = PROCESSING`. | T8, X6 |
| Uncertain payment recovery | Payment call timed out: was the customer charged? Or payment succeeded and a later step failed | `process-payment` is idempotent on `orderId`: a retry returns the stored payment. Every error from `ClaimOrder` on goes to `reject-order`, which is tried up to 9 times. It decides from the **database**, not from the error: it gives stock back if stock was taken, refunds if a captured payment exists, and sets `REJECTED`, all in one transaction. If the order turns out to be `CONFIRMED` already, it does nothing and the workflow continues as confirmed. | T6, X3, X5 |
| Notification failure repeats payment | Retry of the whole flow after a notification error | Notification is the last step and has its own Catch. The Catch only records `notificationStatus = FAILED`. Nothing before it runs again. | X1 |
| Potential gateway bypass | A path into the system that skips the intended checks, or a trigger that fires itself | Only way in: a `.json` file under `incoming/` in the orders bucket. `load-order` refuses any other bucket or prefix and a file over 100 KB (it checks the real size, not the one in the event), so a manually started execution cannot inject data. No Lambda or workflow role may write to the orders bucket, so recursion is impossible by IAM, not only by the filter. Reports go to a second bucket that sends no events. Lambdas have no URL or API. Test hooks (`simulate`) only work when the stack parameter `EnableSimulation` is `true`; the default is `false`. | X8 |
| Committed secret | AWS keys, passwords, account details in Git | No secrets exist: Lambdas use IAM roles, DynamoDB needs no password, names come from environment variables. `.gitignore` covers `.env`, `samconfig.toml`, `.aws/`. Test evidence uses execution **names**, not full ARNs (ARNs contain the account ID). A secret scan runs before the first push. | `git log` clean from first commit |

### 3.1 The five invariants

An invariant is a statement that must be true at all times. These five are the contract of the
order flow. `tests/check_invariants.py` (extra, §10.3) checks them after the test run.

1. Every order ID from a valid file has exactly one `Orders` row. Its status changes
   `PROCESSING → CONFIRMED` or `PROCESSING → REJECTED` once, and never again.
2. `CONFIRMED` means: one `Payments` row with `status = CAPTURED` and `amount = totalAmount`;
   stock reduced exactly once; `OrderItems` rows written.
3. `REJECTED` means: net stock change is zero; payment is absent or `REFUNDED`.
4. `availableQuantity` is never negative.
5. There is at most one `Payments` row per order.

The rule that makes them hold: **every write that changes stock, money or the status of an order is
conditional on the `Orders` row** (`status = PROCESSING` and `executionId` = the current execution).
The `Orders` row acts as the lock and the state record of the order. A late or repeated write always
fails its condition and changes nothing.

## 4. Architecture

```
                aws s3 cp order.json s3://orders/incoming/
 Tester ─────────────────────────────────────▶ S3 orders bucket (EventBridge notifications ON)
                                                     │  "Object Created" event
                                                     ▼
                                    EventBridge default bus
                                    rule: source aws.s3 + Object Created
                                          + this bucket + key incoming/*.json
                                          (failed deliveries → SQS dead-letter queue)
                                                     │ StartExecution
                                                     ▼
                       Step Functions  "order-processing"  (Standard)
                       ┌───────────────────────────────────────────────────────────┐
                       │ LoadOrder → ValidateOrder → ClaimOrder                    │
                       │ → Parallel[ CheckCustomer ∥ Map(CheckProduct per item) ]  │
                       │ → CalculateTotal → ReserveInventory → ProcessPayment      │
                       │ → ConfirmOrder → SendNotification                         │
                       │ any failure → RejectOrder (give stock back, refund)       │
                       └───────────────────────────────────────────────────────────┘
                              │ 11 Lambdas                       │ read / conditional write
                              ▼                                  ▼
                       CloudWatch Logs, X-Ray        DynamoDB: Customers, Products, Orders,
                                                               OrderItems, Payments

 EventBridge Scheduler ──(rate 5 min in demo; cron 23:00 in production)──▶
                       Step Functions "order-report" (Standard)
                       Wait 60 s → BuildReport (Lambda, Query on Orders index)
                       → StoreReport (S3 PutObject) ──▶ S3 reports bucket
```

### 4.1 Components

| Component | Purpose | Defined in |
|-----------|---------|-----------|
| S3 orders bucket | Receives order files under `incoming/` | `template.yaml` `OrdersBucket` |
| EventBridge rule | Starts the order workflow for matching uploads only | `template.yaml` `OrderUploaded` |
| SQS dead-letter queue | Keeps events that EventBridge could not deliver | `template.yaml` (`DeadLetterConfig` on the rule) |
| Order workflow | Orchestration: order of steps, retries, error routes | `statemachines/order.asl.json` |
| 11 order Lambdas | One business step each | `src/handlers/*.py` |
| DynamoDB (5 tables) | All persistent data | `template.yaml`, `db/data-model.md` |
| EventBridge Scheduler | Starts the report workflow on a schedule | `template.yaml` `ReportSchedule` |
| Report workflow + 1 Lambda | Builds and stores the summary | `statemachines/report.asl.json`, `src/handlers/build_report.py` |
| S3 reports bucket | Stores report files. Sends no events. | `template.yaml` `ReportsBucket` |
| CloudWatch Logs, X-Ray | Monitoring | `template.yaml` |

### 4.2 Lambda functions (12)

| Function | Single responsibility | Database access |
|----------|-----------------------|-----------------|
| `load-order` | Read and parse the uploaded file | none (S3 read) |
| `validate-order` | Check structure and values | none |
| `claim-order` | Take ownership of the order ID (duplicate guard) | conditional put on `Orders` |
| `check-customer` | Eligibility of the customer | read `Customers` |
| `check-product` | One item: exists, enough stock, read price | read `Products` |
| `calculate-total` | Subtotal, discount, delivery charge, total | none |
| `reserve-inventory` | Take stock for all items, all or nothing | transaction on `Products` + `Orders` |
| `process-payment` | Simulated payment, idempotent | transaction on `Payments` + check on `Orders` |
| `confirm-order` | Write order items and set `CONFIRMED` | transaction on `OrderItems` + `Orders` + check on `Payments` |
| `reject-order` | Undo what was done and set `REJECTED` (compensation) | transaction on `Orders` + `Products` + `Payments`; put on `Orders` for a file that was never claimed |
| `send-notification` | Simulated customer message | read `Orders`, update `Orders.notificationStatus` |
| `build-report` | Summary of a time window | query `Orders` index |

The Lambdas are written in Python 3.14 (`python3.14`, arm64). Each function is one file in
`src/handlers/` (`claim-order` → `claim_order.py`); code they share (error classes, money and
time helpers, logging, metrics, data shapes) is in `src/lib/`. All functions are deployed from
the same small package (`CodeUri: src/`), and `Handler` picks the entry point, so no Lambda layer
is needed. They are still separate functions, each with its own IAM role. There is nothing to
install: boto3 is part of the runtime.

## 5. Data model (DynamoDB)

All tables use on-demand capacity. Money is a whole number of cents (2500 = 25.00 USD) in
every table and between workflow states. Whole numbers are exact and floating-point numbers are
not, so amounts never pick up rounding errors. Amounts become `"185.00"` text only for people (the
report's `totalRevenueText`).

| Table | Key | Attributes |
|-------|-----|------------|
| `Customers` | `customerId` | `name`, `eligibilityStatus` (`ACTIVE` / `BLOCKED`) |
| `Products` | `productId` | `name`, `unitPrice`, `availableQuantity` |
| `Orders` | `orderId` | `customerId`, `contentHash`, `status` (`PROCESSING` / `CONFIRMED` / `REJECTED`), `executionId`, `sourceKey`, `orderIdInFile`, `createdAt`, `stockReserved` (bool), `reservedItems` (list of `{productId, quantity}`), `subtotal`, `discount`, `deliveryCharge`, `totalAmount`, `paymentId`, `rejectionReason`, `rejectionDetail`, `notificationStatus` (`PENDING` / `SENT` / `FAILED`), `notifiedAt`, `notificationError`, `duplicateAttempts`, `processedAt`, `processedDate` |
| `OrderItems` | `orderId` + `productId` | `name`, `quantity`, `unitPrice` (price at purchase), `lineTotal` |
| `Payments` | `orderId` | `paymentId`, `amount`, `method`, `status` (`CAPTURED` / `REFUNDED`), `executionId`, `createdAt`, `refundedAt` |

Notes:

- `processedAt` is the processing timestamp required by the spec. It is written once, in the
  same write that sets the final status. Format: ISO-8601 in UTC.
- `totalAmount` of a rejected order is `0`. Nothing was kept from the customer.
- `OrderItems` rows exist only for confirmed orders. They are written in the same transaction
  that confirms the order, so an order can never be confirmed without its items.
- `Payments` is our stand-in for the payment provider's ledger. The key is `orderId`, so a second
  payment for one order cannot exist.
- `reservedItems` is stored on the order so that `reject-order` knows what to give back from the
  database, without trusting the workflow input.
- `stockReserved` means that stock was taken for this order. It stays `true` on a rejected order:
  the write that set `REJECTED` also gave the stock back.
- `status`, `name` and `method` are reserved words in DynamoDB. Expressions must use a placeholder
  for them, for example `#s` with `ExpressionAttributeNames={"#s": "status"}`.

**Index** `Orders.byProcessedDate`: partition key `processedDate` (`YYYY-MM-DD`, UTC), sort key
`processedAt`. It projects `status`, `totalAmount`, `customerId`, `rejectionReason`. Orders that
are still `PROCESSING` have no `processedDate`, so they are not in the index (a "sparse index").
The report queries one partition per day in its window. It never scans the table.

### 5.1 Access patterns

| Step | Operation | Condition |
|------|-----------|-----------|
| `claim-order` | `PutItem Orders` (`status=PROCESSING`, `stockReserved=false`) | `attribute_not_exists(orderId)` |
| `check-customer` | `GetItem Customers`, strongly consistent | – |
| `check-product` | `GetItem Products`, strongly consistent | – |
| `reserve-inventory` | Transaction: `Update Products` per item (`availableQuantity − q`); `Update Orders` (`stockReserved=true`, `reservedItems`) | each product: `availableQuantity >= :q`; order: `status=PROCESSING AND executionId=:me AND stockReserved=false` |
| `process-payment` | `GetItem Payments`; transaction: `Put Payments`; `ConditionCheck Orders` | payment: `attribute_not_exists(orderId)`; order: `status=PROCESSING AND executionId=:me` |
| `confirm-order` | Transaction: `Put OrderItems` per item; `Update Orders` (`status=CONFIRMED`, amounts, `processedAt`); `ConditionCheck Payments` | order: `status=PROCESSING AND executionId=:me AND stockReserved=true`; payment: `status=CAPTURED AND amount=:total` |
| `reject-order` | `GetItem Orders`, `GetItem Payments`; transaction: `Update Orders` (`status=REJECTED`); `Update Products` per reserved item (`+ q`); `Update Payments` (`REFUNDED`) or `ConditionCheck` that no payment exists | order: `status=PROCESSING AND executionId=:me AND stockReserved=<value just read>`; payment: `status=CAPTURED`, or `attribute_not_exists(orderId)` |
| `reject-order`, order not claimed by this execution | `PutItem Orders` (`status=REJECTED`), under the order ID or a `FILE#…` key | `attribute_not_exists(orderId)` |
| `send-notification` | `GetItem Orders`; `Update Orders` (`notificationStatus=SENT`) | `executionId=:me` |
| `RecordNotificationFailure` (no Lambda) | `Update Orders` (`notificationStatus=FAILED`) | `executionId=:me`, and `notificationStatus` is not `SENT` |
| `build-report` | `Query byProcessedDate`, follow `LastEvaluatedKey` until the end | – |

A DynamoDB transaction holds at most 100 items and cannot touch the same item twice. The
largest transaction here has `n + 2` items for `n` products. Validation allows at most 20
products and forbids a repeated `productId`, so both limits are respected.

"Strongly consistent" read: DynamoDB returns the latest written value, not a value that may be
a moment old. The checks before payment need this, and so do all reads of `Orders` and `Payments`
that decide whether something is undone.

## 6. Workflows

### 6.1 Order workflow, state by state

File: `statemachines/order.asl.json`. JSONPath style. Each Task calls one Lambda.

The workflow document grows as it moves. Every Task stores its result under its own key
(`ResultPath`), so later states can read earlier results:

```
$.source        {bucket, key, size, etag, sequencer}        from the S3 event (CaptureSource)
$.order         the parsed order file                       LoadOrder
$.validation    {valid, reasons[], contentHash}             ValidateOrder
$.claim         {claimed, existingStatus, stuck}            ClaimOrder
$.checks        {customer{customerId,eligible,status},      RunChecks (Parallel)
                 products{items[], anyUnavailable}}
$.pricing       {items[{productId,name,quantity,unitPrice,  CalculateTotal
                 lineTotal}], subtotal, discount,
                 deliveryCharge, total, currency}
$.reservation   {reserved}                                  ReserveInventory
$.payment       {paymentId, status, amount}                 ProcessPayment
$.rejection     {reason, detail}                            a Pass state before rejection
$.error         {Error, Cause}                              any Catch
$.outcome       {status, reason, total, processedAt}        ConfirmOrder or RejectOrder (also: detail)
$.notification  {status, channel, sentAt}                   SendNotification
```

| # | State | Type | What it does | Next |
|---|-------|------|--------------|------|
| 1 | `CaptureSource` | Pass | Keeps only bucket, key, size, etag (which content) and sequencer (which upload) from the event | 2 |
| 2 | `LoadOrder` | Task | Reads the file. Refuses a wrong bucket/prefix, a file over 100 KB (also after parsing), or a file that was replaced after the upload (`IfMatch` with the etag). Bad JSON raises `OrderParseError` | 3; Catch → 16 |
| 3 | `ValidateOrder` | Task | Returns `{valid, reasons, contentHash}`. No database | 4; Catch → 16 |
| 4 | `IsOrderValid` | **Choice** | `valid = false` → 16 | 5 |
| 5 | `ClaimOrder` | Task | Conditional put of the `Orders` row, `status = PROCESSING`. `OrderIdConflictError` if the ID belongs to an order with other content. Retry 6× on any other error | 6; Catch → 16 |
| 6 | `IsDuplicate` | **Choice** | `stuck = true` → `OrderStuck`. `claimed = false` → `DuplicateIgnored` | 7 |
| 7 | `RunChecks` | **Parallel** | Branch A: `CheckCustomer`. Branch B: `CheckEachItem` | 8; Catch → 14 |
| 7a | `CheckCustomer` | Task | `{eligible, status}` from `Customers` | – |
| 7b | `CheckEachItem` | **Map** | One `CheckProduct` per item, up to 10 at once | – |
| 7c | `CheckProduct` | Task | `{productId, name, quantity, unitPrice, availableQuantity, available}` from `Products` | – |
| 8 | `ChecksPassed` | **Choice** | Customer not eligible → `RejectBlockedCustomer` (Pass) → 14. Any item unavailable → `RejectUnavailable` (Pass) → 14 | 9 |
| 9 | `CalculateTotal` | Task | Totals from the price snapshot. No database | 10; Catch → 14 |
| 10 | `ReserveInventory` | Task | One transaction takes stock for all items. `OutOfStockError` if any condition fails | 11; Catch → 14 |
| 11 | `ProcessPayment` | Task | Simulated, idempotent payment. **Retry** on `PaymentTemporaryError` | 12; Catch → 14 |
| 12 | `ConfirmOrder` | Task | One transaction: order items + `CONFIRMED`, with the payment check | 13; Catch → 14 |
| 13 | `SendNotification` | Task | Simulated message for the confirmed or rejected order. Retry 2× | 15; Catch → `RecordNotificationFailure` → 15 (also when that step fails) |
| 14 | `RejectOrder` | Task | `reject-order`: give stock back, refund, set `REJECTED`. Writes `$.outcome`. Retry 8× on any error | 13; no Catch (see below) |
| 15 | `RouteOutcome` | **Choice** | `$.outcome.status = CONFIRMED` → `OrderConfirmed`, else `OrderRejected` | end |
| 16 | `RecordInvalidOrder` | Task | Same Lambda `reject-order`, for files without a claim: unreadable, invalid, order ID used by another order, or `ClaimOrder` itself failed. No notification. Retry 8× on any error | `OrderRejected`; no Catch |

Terminal states:

| State | Type | Meaning |
|-------|------|---------|
| `OrderConfirmed` | Succeed | Order paid, stock updated, result stored |
| `DuplicateIgnored` | Succeed | The same order came again. Nothing was charged or changed |
| `OrderStuck` | Fail | The same order came again, but the first one is still `PROCESSING` after more than 2 hours, the time limit of the workflow. Its execution has stopped halfway; somebody must continue it with Redrive |
| `OrderRejected` | Fail (`Error: OrderRejected`, `Cause:` the reason code) | Business rejection, stored in the database first |

There is no Fail state behind `RejectOrder` and `RecordInvalidOrder`, on purpose. If one of them
fails 9 times, the execution stops **in** that step. A stopped execution can be continued from the
failed step for 14 days (**Redrive** in the console). With a Fail state behind it, a redrive would
only fail again.

**How each required state type is used**

- **Choice.** Four decisions that depend on data: valid or not, duplicate or not, checks passed
  or not, final outcome.
- **Parallel.** The customer check and the product checks read different tables and do not need
  each other's result. Running them together shortens the order.
- **Map.** The number of items is not known in advance. The Map runs `CheckProduct` once per
  item. Its `ResultSelector` adds
  `anyUnavailable = States.ArrayContains($[*].available, false)` for the Choice.
- **Why stock is not taken inside the Map.** Taking stock must be all or nothing for the whole
  order. A Map would take item 1, fail on item 2, and then need an undo step. One transaction
  in `reserve-inventory` does it atomically ("atomic": all the writes happen, or none).
- **Retry.** Four kinds. The wait doubles each time, and `JitterStrategy: FULL` makes it random, so
  that many orders do not retry at the same moment:
  1. Every Lambda Task retries technical errors 6 times, starting at 1 s. These are Lambda service
     errors (`Lambda.ServiceException`, `Lambda.AWSLambdaException`, `Lambda.SdkClientException`,
     `Lambda.TooManyRequestsException`, `Lambda.ClientExecutionTimeoutException`) and timeouts:
     `Sandbox.Timedout` means that the Lambda reached its own limit (older runtimes report
     `Lambda.Unknown`), `States.Timeout` that the Task reached its limit. Calling again is safe
     because every Lambda gives the same result when it is called twice (see the table below).
     A short DynamoDB or S3 error arrives under its own name, for example `InternalServerError`. So
     `LoadOrder`, `ClaimOrder`, `CheckCustomer`, `CheckProduct`, `ReserveInventory`,
     `ProcessPayment` and `ConfirmOrder` retry **every** error 6 times (`States.ALL`). Without
     this, one short error after the payment would reject and refund a good order. Errors that stay
     the same however often we try (`OutOfStockError`, `PaymentPermanentError`, a broken file, a
     used order ID) stand before it with `MaxAttempts: 0`.
  2. `ProcessPayment` retries `PaymentTemporaryError` 3 times, starting at 2 s.
  3. `ReserveInventory`, `ProcessPayment` and `ConfirmOrder` retry `TransientConflictError` 6 times:
     two transactions touched the same item at the same time, or DynamoDB was throttled.
  4. `RejectOrder` and `RecordInvalidOrder` retry **every** error 8 times, with up to 60 s between
     two tries. They are the last line of defence: if they give up, an order stays half done.
- **Catch.** An error that is left after the retries leads to `RecordInvalidOrder` (up to and
  including `ClaimOrder`) or to `RejectOrder` (from `RunChecks` on). Both call `reject-order`. After a
  failed `ClaimOrder` nobody is notified, because the ID may belong to somebody else's order.
  The Catch stores the error in `$.error`. `reject-order` turns it into a reason code:

  | Source | Reason code stored |
  |--------|--------------------|
  | `OrderParseError`, wrong location, file too large, file replaced before it was read | `UNREADABLE_FILE` |
  | `validation.valid = false` | `INVALID_ORDER` |
  | `OrderIdConflictError` | `ORDER_ID_CONFLICT` |
  | Customer blocked or unknown | `CUSTOMER_NOT_ELIGIBLE` |
  | Item unavailable, or `OutOfStockError` at reservation | `INSUFFICIENT_STOCK` |
  | `PaymentPermanentError` | `PAYMENT_DECLINED` |
  | `PaymentTemporaryError` after all retries | `PAYMENT_UNAVAILABLE` |
  | Anything else | `PROCESSING_ERROR` |

- **Size limit.** The data of a state may have at most 256 KB. Above that, Step Functions stops with
  `States.DataLimitExceeded`, and `States.ALL` does not catch this error: a paid order could stay
  half done. So `load-order` checks the size of the file and, after parsing, the size of the order.
- **Timeouts.** Each Task has `TimeoutSeconds` a little above its Lambda timeout. The whole
  workflow has `TimeoutSeconds: 7200`. That limit cannot be caught, so it must be above the longest
  possible run: about 62 minutes, when every call reaches its time limit and all retries are used.

`RejectOrder` and `RecordInvalidOrder` receive the **whole** workflow document (`"state.$": "$"`)
plus the execution ID. Reason: after an early failure many fields do not exist, and a JSONPath
that points to a missing field would itself fail.

**What each Lambda that writes does when it is called twice.** Step Functions can call a
Lambda again when the first answer was lost. Each one must then return the same result, not
fail and not act twice.

| Lambda | On a repeated call |
|--------|--------------------|
| `claim-order` | The put fails. It reads the row: same `executionId` → `claimed = true` (it is our own retry). Other execution, same content → `claimed = false`, and `duplicateAttempts` is increased by 1 (if that fails, only the counter is wrong) |
| `reserve-inventory` | A condition fails. It reads the `Orders` row **first**: `stockReserved = true` and ours → return success, take nothing more. Only after that a failed stock condition means `OutOfStockError`: when we took the last unit ourselves, that condition fails too |
| `process-payment` | Step 1 finds our own stored payment (same `executionId`, same amount) → return it. The failure hooks come **after** this check. If the transaction fails, it looks for the payment once more |
| `confirm-order` | The order condition fails. It reads the row: `CONFIRMED` and ours → return the stored result |
| `reject-order` | It finds the row by order ID and `executionId`, not by `$.claim`, because the answer of `claim-order` can be lost too. `REJECTED` → return it. `CONFIRMED` → return `CONFIRMED` (the confirmation had succeeded; do not undo it) |
| `send-notification` | It reads the row first: `SENT` and ours → return the stored result and send nothing |

**Entry path and recursion** (the "gateway bypass" question)

- Rule pattern: `source = aws.s3`, `detail-type = Object Created`, `detail.bucket.name` = the
  orders bucket, `detail.object.key` matches `incoming/*.json`.
- A file outside `incoming/`, or without `.json`, starts nothing (test X8).
- Reports are written to a different bucket. That bucket has EventBridge notifications off.
- No role in the stack has `s3:PutObject` on the orders bucket. So no workflow step can create
  a new order event. Recursion is impossible even if someone edits the filter badly.
- EventBridge may deliver one event twice. Then two executions start. For a valid order the second
  stops at `DuplicateIgnored`. An invalid file is stored once: both events carry the same
  `sequencer`, so both executions write to the same `FILE#…` key.
- The object key arrives as plain text, and `load-order` uses it unchanged. Decoding it would break
  file names with `+` or `%`.
- If EventBridge cannot start the workflow (throttling), it retries for up to 24 hours (its
  default: 185 tries). After that the event goes to an SQS dead-letter queue and is not lost silently.

### 6.2 Report workflow

File: `statemachines/report.asl.json`.

| # | State | Type | What it does |
|---|-------|------|--------------|
| 1 | `WaitForLateWrites` | Wait (60 s) | Lets orders that finished just before the window end reach the index |
| 2 | `BuildReport` | Task | `build-report`: query, count, sum. Retry 6× on any error (it only reads). Catch → `ReportFailed` |
| 3 | `HasOrders` | Choice | `totalOrders = 0` → `NoOrdersInPeriod` |
| 4 | `NoOrdersInPeriod` | Pass | Adds `"note": "No orders were processed in this period."` |
| 5 | `StoreReport` | Task | S3 `PutObject` straight from Step Functions (no Lambda). `Body` is the report object itself; Step Functions writes it as JSON. (`States.JsonToString` here would store one quoted text.) Retry 3×. Catch → `ReportFailed` |
| 6 | `ReportStored` / `ReportFailed` | Succeed / Fail | End |

**Window.** The scheduler passes its planned time: `{"scheduledTime": "<aws.scheduler.scheduled-time>"}`.
The report covers `[scheduledTime − REPORT_PERIOD_MINUTES, scheduledTime)`: start included, end
excluded. Consecutive windows touch but never overlap. So every order is counted in exactly one
report. The window uses the **planned** time, not "now", so a late start does not move it.
DynamoDB's `BETWEEN` includes both ends, so the query ends 1 ms before the window end.

**Why the 60 s wait.** The index is updated a short moment after the table. Without the wait,
an order that finished 50 ms before the window end could be missing from this report, and it
would not be in the next one either.

**What is counted.** Orders whose `processedAt` is inside the window.
`totalOrders = successfulOrders + rejectedOrders`. Orders still `PROCESSING` are not counted;
they appear in the window in which they finish. Duplicate uploads are not orders and are not
counted. `totalRevenue` is the sum of the stored `totalAmount` of confirmed orders (after
discount, including delivery charge).

**Empty period.** A report is still written, with zeros and the note. An empty file proves the
schedule ran; a missing file could also mean a failure.

**Repeated run.** The file name contains the start and the end of the window
(`reports/2026/12/24/report-20261224T195500Z-20261224T200000Z.json` for the five minutes before
23:00 in Istanbul). If the scheduler fires twice for the same time, the second run writes the same
content to the same key. A manual run with another window cannot overwrite a scheduled report.

**Schedule.** Demo: `rate(5 minutes)`, period 5. Production: `cron(0 23 * * ? *)`, time zone
`Europe/Istanbul`, period 1440. Schedule and period are two stack parameters and must be changed
together. `ReportScheduleState=DISABLED` switches the schedule off after the demo.

**Manual test run.** Input `{"periodStart": "...", "periodEnd": "..."}` overrides the window.
This is for testing only; T11 must be shown with the automatic run.

### 6.3 Report file

```json
{
  "periodStart": "2026-12-24T19:55:00.000Z",
  "periodEnd": "2026-12-24T20:00:00.000Z",
  "generatedAt": "2026-12-24T20:01:02.345Z",
  "totalOrders": 7,
  "successfulOrders": 4,
  "rejectedOrders": 3,
  "totalRevenue": 100350,
  "totalRevenueText": "1003.50",
  "currency": "USD",
  "rejectedByReason": {"INVALID_ORDER": 1, "CUSTOMER_NOT_ELIGIBLE": 1, "PAYMENT_DECLINED": 1},
  "s3Key": "reports/2026/12/24/report-20261224T195500Z-20261224T200000Z.json"
}
```

The first five required fields are `totalOrders`, `successfulOrders`, `rejectedOrders`,
`totalRevenue`, `generatedAt`. The rest is extra.

### 6.4 Monitoring

- **Step Functions console.** Standard workflows keep the full history. The graph shows the
  failed state in red and a caught error in orange. The event list shows each retry.
- **CloudWatch Logs.** Both state machines log at level `ALL`. Every Lambda logs its input as one
  JSON line, and the workflow gives every Lambda the order ID and the execution ID (`load-order`
  reads the order ID from the file and logs it). All Lambdas share one log group,
  `/se4458/<stage>/lambdas`, kept for 14 days. One Logs Insights query (README §7) shows the whole
  story of an order.
- **CloudWatch metrics.** `ExecutionsSucceeded`, `ExecutionsFailed` per state machine; `Errors`
  per Lambda.
- **X-Ray.** Tracing is on for the workflows and the Lambdas.
- **Database.** `rejectionReason` and `rejectionDetail` say why an order was rejected.
- **Business metrics** ("custom business metrics" in the week-6 lecture). The Lambdas write
  CloudWatch Embedded Metric Format lines: `OrdersConfirmed` and `Revenue` (`confirm-order`),
  `OrdersRejected` with and without a `Reason` dimension (`reject-order`), `DuplicateOrders`
  (`claim-order`). No extra IAM permission is needed: the metrics come from the log lines.
- **Dashboard** `se4458-<stage>-orders` (`template.yaml`): executions, p50/p95 duration,
  confirmed vs rejected, revenue, errors of all 12 Lambdas, report runs. With the logs and the X-Ray
  traces, all three pillars of observability are covered: metrics, logs and traces.
- **Alarms.** `rejection-spike`: more than 20 rejections in 5 minutes. A broken upstream system that
  sends bad files usually shows up this way.
  `order-events-in-dlq`: any upload event EventBridge could not deliver.

## 7. Key decisions and trade-offs

### 7.1 Standard workflow (not Express)

| | Standard | Express |
|---|----------|---------|
| Execution guarantee | exactly once: a step only runs again through our own Retry rules | at least once: the workflow may run twice |
| Max duration | 1 year | 5 minutes |
| History | 90 days, in the console, per state | only through CloudWatch Logs |
| Price | per state transition | per request + duration |

Decision: **Standard**, for three reasons.

1. The flow charges money. Exactly-once per state is the safer base. Our steps are idempotent
   too, but that is a second line of defence, not the first.
2. Monitoring is a requirement (spec §5.6). The Standard history shows which state failed, each
   retry, and the input and output of every state.
3. Payment retries with backoff can take 15–30 s. That fits both types, so duration does not
   decide.

Cost at 100,000 orders/hour (rough; AWS price list of December 2026, the same prices in us-east-1
and eu-north-1):

- A two-item order passes about 20 states. Standard costs $0.025 per 1,000 transitions.
  100,000 × 20 = 2,000,000 transitions/hour ≈ **$50/hour**, or $0.0005 per order.
- Express costs $1 per million requests plus a charge for memory and time, about $0.50 for this
  load: together under **$1/hour**. So Express is roughly 50–100 times cheaper.
- Lambda and DynamoDB together are a few dollars per hour. The transitions are the main cost.

$50 per peak hour is small against the value of 100,000 orders. If cost mattered more, the
read-only part (`RunChecks`, `CalculateTotal`) could move into a nested Express workflow, and
the payment part would stay Standard. We do not implement this.

### 7.2 DynamoDB (not RDS)

| | DynamoDB | RDS |
|---|----------|-----|
| Many Lambdas at once | HTTP requests, no connections | each Lambda holds a connection; needs RDS Proxy |
| Setup | no network setup, no password | VPC, subnets, security groups, a password to store safely |
| Last-unit safety | conditional write | `SELECT … FOR UPDATE` row lock |
| Multi-row atomic change | `TransactWriteItems`, up to 100 items | normal SQL transaction |
| Report | needs an index and a loop in code | one `SELECT COUNT, SUM … GROUP BY` |
| Cost for a demo | pay per request, near zero | an instance that runs all day |

Decision: **DynamoDB**. Our access is by key (order, product, customer), the load comes in
bursts, and every guarantee we need can be written as a condition. RDS would be the better
choice if we needed free-form queries and joins. A database password would also be one more
secret to protect.

Trade-off we accept: the report needs an index and code to sum; and a very popular product is
one item, so many orders for it at the same moment cause transaction conflicts (§9, Q4).

### 7.3 Inventory: take stock before payment, give it back on failure

The simplest design reduces stock **after** payment. We take it before payment instead.

| | A: decrement after payment | B: reserve before payment (chosen) |
|---|-----------------------------------|------------------------------------|
| Two buyers, last unit | Both are charged. The loser is refunded | The loser is rejected **before** payment. No charge |
| Undo step when something fails | Refund money (slow, costs fees with a real provider) | Give stock back (our own table, instant) |
| Crash in the middle leaves | A charged customer without an order | Stock held without an order |
| States | one fewer | one more (`ReserveInventory`) |

Decision: **B**. This is the "temporary reservation / hold" solution from the lecture. It also
follows the usual saga rule: put the steps that are easy to undo first, and the step that is
hard to undo (payment) as late as possible.

How it stays true to the spec ("update inventory for successfully processed orders"):
a failed order always gives its stock back in the same transaction that rejects it. So only
successful orders change the stock permanently. T7 shows stock unchanged after a failed
payment; T9 shows it reduced after a success.

The early check in the Map is kept. It gives a fast rejection with the product name, and it is
where the price is read. But it is only a first look. The condition in `reserve-inventory` is
what guarantees the stock.

Limitation: we do not keep a separate "reserved" counter on the product. The hold is recorded
on the order (`stockReserved`, `reservedItems`). If an execution dies without reaching
`RejectOrder`, that stock stays held (§9.1, L3).

### 7.4 Saga with orchestration

A saga is a chain of local steps where each step has an undo step ("compensating
transaction"). There is no single big transaction across services.

- **Orchestration** (chosen): one coordinator, the Step Functions workflow, calls each step and
  decides what to undo. The whole flow is visible in one graph.
- **Choreography** (not chosen): each service reacts to events from the others. Nothing is
  central, but the flow is hard to see and to debug. The assignment asks for Step Functions,
  which is orchestration.

| Step | Compensation |
|------|--------------|
| `ClaimOrder` (row `PROCESSING`) | set `REJECTED` |
| `ReserveInventory` (stock taken) | give stock back |
| `ProcessPayment` (payment captured) | refund |
| `ConfirmOrder` | none: this is the point of no return |
| `SendNotification` | none: failure is only recorded |

All three compensations are done by one Lambda, `reject-order`, in **one transaction**. So the
order status, the stock and the payment can never disagree. It looks at the database to see
what was done; it does not trust the error message. This matters after a timeout, when the
workflow does not know if the step finished.

Limitation: with a real payment provider the refund is an external call and cannot be inside
our database transaction. Then the transaction would set `REFUND_PENDING`, and a separate step
would call the provider with the order ID as idempotency key.

### 7.5 Duplicate identity is the order ID

- An ID can be written in only one way: capital letters, digits and `-`. `ord-1`, or an ID with a
  space, is refused. As a new ID it would pass the duplicate check, and the same order would be
  charged twice.
- The first execution that writes the `Orders` row owns the order. `executionId` is stored.
- Same `orderId` and same content = the same order again. It stops at `DuplicateIgnored`: no
  payment, no stock change. The counter `duplicateAttempts` on the row shows that it happened.
- Same `orderId` and other content = another order, maybe from another customer. It is not
  processed, but it must not disappear either: it is stored as rejected, `ORDER_ID_CONFLICT`.
- "Content" is the customer, the items, the payment method and the delivery type. `validate-order`
  makes a hash of them (`contentHash`) and `claim-order` stores it with the order. The file name and
  the layout of the file do not matter.
- If the first order is still `PROCESSING` after more than 2 hours (the time limit of the workflow),
  its execution has stopped halfway. The same order again then ends in the Fail state `OrderStuck`,
  so that somebody sees it and continues the first execution with Redrive.
- An order ID is used once, whatever the result. After a rejection the customer needs a new ID.
  Only an invalid file does not use up its ID: the corrected file can have the same one (A18).
- Two uploads at the same moment: DynamoDB lets exactly one conditional put succeed.

Not chosen: the content alone as identity (a customer may order the same things twice);
using the S3 key (the same order uploaded under two names would be paid twice).

### 7.6 Payment: temporary vs permanent, and how tests trigger them

| Kind | Real meaning | Error class | Workflow reaction |
|------|--------------|-------------|-------------------|
| Temporary | Provider timeout, throttling, 5xx. Trying again may work | `PaymentTemporaryError` | Retry 3× with backoff. Still failing → `REJECTED`, `PAYMENT_UNAVAILABLE` |
| Permanent | Declined: no funds, invalid card. Trying again cannot work | `PaymentPermanentError` | No retry. `REJECTED`, `PAYMENT_DECLINED` |

Step Functions matches errors by the name Lambda reports, which for Python is the name of the
exception class. The classes are in `src/lib/errors.py`; `tests/unit/test_errors.py` checks every
name against the workflow definition.

Retrying a payment is only safe because it is idempotent: the order ID is the idempotency key.
A retry after an unclear result finds the stored payment and returns it.

**Deterministic tests.** The order file may contain an optional `simulate` object. This is a
documented extension of the sample order (the spec allows extensions).

| Field | Effect |
|-------|--------|
| `"payment": "TEMPORARY_FAILURE"` | `process-payment` raises `PaymentTemporaryError` while the retry count is below 2, then succeeds |
| `"payment": "TEMPORARY_FAILURE_ALWAYS"` | always raises `PaymentTemporaryError` (retries run out) |
| `"payment": "PERMANENT_FAILURE"` | raises `PaymentPermanentError` |
| `"confirm": "FAILURE"` | `confirm-order` raises an error before its transaction (payment succeeded, later step failed) |
| `"notification": "FAILURE"` | `send-notification` raises `NotificationError` |
| `"reserveDelaySeconds": n` | `reserve-inventory` sleeps `n` seconds (max 10) before its transaction, to make the last-unit race repeatable |

The retry count comes from Step Functions (`$$.State.RetryCount`), so the test needs no extra
table and gives the same result every time. The hooks are read only when the environment
variable `SIMULATION_ENABLED` is `true` (stack parameter `EnableSimulation`). The default is
`false`, and only a test stack sets it to `true`, so a customer cannot trigger failures or delays.

### 7.7 Prices and amounts

- Discount: 10% when the item subtotal is **strictly above** 500.00. Delivery is not part of
  the subtotal.
- Delivery: `EXPRESS` adds 15.00 after the discount. `STANDARD` is free.
- Rounding: all amounts are whole cents. The only division is the 10% discount, rounded half up
  to a whole cent (`percent_of` in `src/lib/money.py`). No fractional amounts anywhere.
- Example T5: 25 + 2×120 + 450 = 715.00; discount 71.50; total 643.50.

### 7.8 Rejected orders end the workflow as "Failed"

A rejection is stored in the database first; then the workflow ends in a Fail state.

Reason: the spec asks to show unsuccessful executions in Step Functions and CloudWatch. A red
execution in the list is the clearest evidence, and the `ExecutionsFailed` metric counts it.
The error name keeps the kinds apart: `OrderRejected` is a business rejection; `OrderStuck` means
that an earlier execution of the same order has stopped (§7.5); any other name is a technical
failure that stopped this workflow.

Trade-off: in production an alarm on "failed executions" would also fire for blocked customers.
There, `OrderRejected` would be a Succeed state. This is assumption A16.

### 7.9 Notifications

- A notification is sent for confirmed **and** rejected orders, when the order was claimed.
  Unreadable or invalid files get none: we cannot trust their customer ID.
- "Sending" is simulated: one structured log line, and `notificationStatus = SENT` on the order.
- It is the last step. If it fails after 2 retries, the Catch writes
  `notificationStatus = FAILED` with a direct DynamoDB call from Step Functions. The order
  stays as it was, even if that call fails too. Payment cannot run again because nothing loops back.
- When only the answer of `send-notification` is lost, the message has already gone out. So a
  repeated call sends nothing if the order is already `SENT`, and the Catch never replaces `SENT`
  with `FAILED`.

## 8. Business assumptions and design decisions

The README needs these five fields for each assumption. The same table is in README §5; change both
together.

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

Spec §6 lists nine example questions. They map to: A1, A2, A3, A4, A5, A6, A8, A9, A11.

## 9. Notes for the five architecture questions (README §9)

Answers must talk about **this** system. These are the points to write up.

**Q1. Standard or Express?** Use §7.1: exactly-once for a flow that charges money; full history
for monitoring; cost about $50/hour at peak against under $1 for Express; duration fits both.
Say that the idempotent steps would also allow Express later.

**Q2. Why DynamoDB, and what happens with more concurrent Lambdas?** Use §7.2. Then:
- Each Lambda call is an HTTPS request. There is no connection pool to run out. RDS would need
  RDS Proxy.
- On-demand tables grow with the load. If DynamoDB throttles, the AWS SDK retries with backoff.
- Correctness does not depend on the load: every write has a condition.
- Weak point: one hot product is one item. Many transactions on it at once conflict and retry.

**Q3. What runs in parallel, what in sequence?**
- Parallel: `CheckCustomer` and the product checks (different tables, no shared data). Inside
  the Map, the items (each reads one product).
- Sequential, with the reason:
  load → validate (need the content) → claim (do not claim garbage) → checks (do not spend reads
  on a duplicate) → calculate (needs the prices) → reserve (do not hold stock for a blocked
  customer) → pay (needs the total and the stock) → confirm (needs the payment) → notify (needs
  the result).
- Reservation is not in the Map because it must be all or nothing (§6.1).

**Q4. 100,000 files in one hour.** That is 28 orders per second on average, and more in a burst.
Bottlenecks in our system, in the order they would appear:
1. **Step Functions quotas.** Standard has a limit on new executions per second and on state
   transitions per second. 28 orders × 20 states ≈ 560 transitions per second. In our region
   (eu-north-1) the defaults are 800 transitions and 150 new executions per second (5,000 and 300 in
   the three largest regions), and new accounts start lower. So the average load fits, but a burst
   does not. Above the limit, executions slow down. (AWS quota page, December 2026.)
2. **Lambda concurrency.** About 11 calls per order. The account limit is 1,000 at once by
   default and can be much lower on a new account. Throttled calls are retried by our Retry
   blocks, which makes orders slower.
3. **A hot product.** All orders for the campaign product write the same DynamoDB item.
   Conflicts and retries grow.
4. **The payment provider.** A real provider has its own rate limit.
5. **The day partition of the report index** and the cost of level-`ALL` logging.

How SQS would help (not implemented, except the dead-letter queue on the rule):
- New path: S3 → EventBridge → **SQS queue** → a small Lambda that starts executions, with a
  fixed maximum concurrency.
- The queue absorbs the burst ("load levelling"). The workflow, DynamoDB and the payment
  provider see a steady rate that we choose. Orders wait in the queue; they are not lost.
- The queue length is a metric we can watch and alarm on.
- A message that fails several times moves to a dead-letter queue for inspection.
- Price to pay: an order may wait minutes during a peak. SQS can deliver a message twice; our
  `claim-order` already makes that harmless.
- For a hot product, a FIFO queue with the product as message group would process its orders
  one after another, with no conflicts.

**Q5. Last unit, and payment followed by a failure.**
- Last unit: both executions may pass the early check. `reserve-inventory` then runs
  `availableQuantity = availableQuantity − 1` with the condition `availableQuantity >= 1`.
  DynamoDB applies the two writes one after the other. The first succeeds; the second fails its
  condition and that order is rejected with `INSUFFICIENT_STOCK`, **before** payment. Test X2.
- Link to the lecture's five solutions: we use a conditional write (optimistic locking without
  a version number) plus a reservation/hold. Row locking would be the RDS way. Queue-based
  processing is the SQS FIFO idea in Q4. Saga is how we undo.
- Payment succeeded, later step failed: Catch on `ConfirmOrder` → `reject-order` refunds, gives
  stock back and rejects in one transaction (§7.4). If the failure was only a lost answer and
  the order is in fact `CONFIRMED`, it is kept. Notification failure after confirmation does
  not undo anything. Test X3 and X1.
- Honest limit: if the execution itself dies (L3), a captured payment could stay with an order
  in `PROCESSING` until somebody continues the execution by hand (Redrive). Better: a small scheduled
  job that finds old `PROCESSING` orders and calls `reject-order`.

### 9.1 Known limitations (README §10)

| # | Limitation |
|---|------------|
| L1 | Payment, refund and notification are simulated |
| L2 | An order ID cannot be reused after a rejection, except when the file was invalid (A18) |
| L3 | If an execution is aborted, or `RejectOrder` fails 9 times, the order stays `PROCESSING` with stock held (and possibly a captured payment). There is no clean-up job; somebody must continue the execution by hand (Redrive, possible for 14 days) |
| L4 | Many orders for one product at the same moment cause transaction conflicts; after the retries an order can be rejected with `PROCESSING_ERROR` |
| L5 | Failed notifications are recorded, not re-sent |
| L6 | The report index has one partition per day; very high load would need several partitions per day |
| L7 | The price is fixed at check time, a few seconds before payment |
| L8 | No SQS buffer in front of the workflow; a large burst can hit service quotas |
| L9 | Rejections count as failed executions (A16) |
| L10 | No large-scale load test was done (not required) |
| L11 | If `send-notification` stops after sending and before it saves `SENT`, the next try sends the message again |
| L12 | A second file uploaded under the same name within seconds can replace the first one before it is read. The first upload is then stored as rejected (`FileReplacedError`), but its content is lost. If the name is used again and the event of the first upload then arrives a second time, an order that was already processed also gets such a row, and the report counts it. Every order needs its own file name |

## 10. Test plan

### 10.1 Setup

1. Deploy with `EnableSimulation=true`, then run `python db/seed.py --stage demo --reset`. Seed stock: P100 = 100, P200 = 50, P300 = 10, P400 = 1, P500 = 0.
2. Run the tests in the order below. The expected stock numbers depend on it.
3. Upload with `aws s3 cp samples/<file> s3://<orders bucket>/incoming/<file>`.
4. For each test record: input file, expected, actual, execution **name**, screenshot in
   `docs/screenshots/`.
5. To repeat the run: reseed with `--reset` (order IDs are single-use).

### 10.2 Mandatory tests

| Test | Input | Expected result |
|------|-------|-----------------|
| T1 Valid order | `t1_valid.json` (2×P100, 1×P200, EXPRESS) | Ends `OrderConfirmed`. `Orders`: `CONFIRMED`, subtotal 170.00, discount 0.00, delivery 15.00, total 185.00. 2 `OrderItems` rows. `Payments`: `CAPTURED` 185.00. `notificationStatus = SENT` |
| T2 Invalid order | `t2_invalid.json` (quantity 0, no `paymentMethod`, `deliveryType: TELEPORT`) | Ends `OrderRejected`. `Orders`: `REJECTED`, `INVALID_ORDER`, three reasons listed, under a `FILE#…` key with `orderIdInFile = ORD-1002`. No `Payments` row. No stock change |
| T3 Insufficient stock | `t3_insufficient_stock.json` (50×P300, stock 10) | `REJECTED`, `INSUFFICIENT_STOCK`, detail `[P300]`. No payment. P300 stays 10 |
| T4 Blocked customer | `t4_blocked_customer.json` (CUST-102) | `REJECTED`, `CUSTOMER_NOT_ELIGIBLE`. No payment, no stock change |
| T5 Several products | `t5_multi_product.json` (P100, 2×P200, P300, STANDARD) | Map shows 3 iterations. `CONFIRMED`, subtotal 715.00, discount 71.50, delivery 0.00, total 643.50. 3 `OrderItems` rows |
| T6 Temporary payment failure | `t6_payment_temporary_failure.json` | History: `ProcessPayment` fails twice with `PaymentTemporaryError`, third attempt succeeds. `CONFIRMED`, total 40.00. Exactly one `Payments` row |
| T7 Permanent payment failure | `t7_payment_permanent_failure.json` | No retry. Catch → `RejectOrder`. `REJECTED`, `PAYMENT_DECLINED`. No `Payments` row. P100 same as before the test (stock was taken and given back) |
| T8 Duplicate | `t8_duplicate.json` uploaded, then again as `incoming/t8_copy.json` | First: `CONFIRMED`, 135.00. Second: ends `DuplicateIgnored`. One `Payments` row. P200 reduced once. `duplicateAttempts = 1` |
| T9 Inventory updated | Read `Products` after T1 and T5 | P100: 100 → 98 → 97. P200: 50 → 49 → 47. P300: 10 → 9 |
| T10 Price change | `t10_price_change.json` (1×P200, total 120.00). Then set P200 price to 150.00. Then `t10b_after_price_change.json` | First order still shows total 120.00 and `OrderItems.unitPrice` 120.00. Second order is charged 150.00. Earlier report revenue is unchanged |
| T11 Scheduled report | Wait for the schedule | A new file under `reports/YYYY/MM/DD/` appears with no manual start. Execution was started by the scheduler. Counts match the `Orders` table for that window |

Stock at the end of T1–T10 (with T10b): P100 = 96, P200 = 44, P300 = 9.

### 10.3 Extra tests

| Test | Input | Expected result | Why it matters |
|------|-------|-----------------|----------------|
| X1 Notification failure | `extra_notification_failure.json` | `RecordNotificationFailure` runs. Order `CONFIRMED`, `notificationStatus = FAILED`. One payment | Spec rule B10 has no T number |
| X2 Last unit, two buyers | `extra_race_a.json` + `extra_race_b.json` uploaded together (both 1×P400, `reserveDelaySeconds: 5`) | One `CONFIRMED`. The other `REJECTED`, `INSUFFICIENT_STOCK`, **no `Payments` row**. P400 = 0, never −1 | Architecture question 5 |
| X3 Payment ok, confirm fails | `extra_confirm_failure.json` (`simulate.confirm: FAILURE`) | `REJECTED`, `PROCESSING_ERROR`. `Payments.status = REFUNDED`. Stock same as before | Spec §6 question |
| X4 Unreadable file | `extra_unreadable.json` (broken JSON) | `REJECTED` under a `FILE#…` key, `UNREADABLE_FILE` | Result is always persisted |
| X5 Retries used up | `extra_payment_always_temporary.json` | 4 attempts, then `REJECTED`, `PAYMENT_UNAVAILABLE`. No payment. Stock given back | Retry has an end |
| X6 Same order, same moment | `extra_same_order_twice.json` uploaded twice in parallel under two names | One execution confirms, one ends `DuplicateIgnored`. One payment. P100 reduced once | Concurrent duplicates |
| X7 Discount boundary | Unit test of `calculate-total`: subtotal 500.00 and 500.01 | 500.00 → no discount. 500.01 → discount 50.00 | Rule B4 edge |
| X8 Filter | Upload a file to `other/x.json` and `incoming/x.txt` | No execution starts | Rule filter (C18) |
| X9 Empty report | A window with no orders | Report with zeros and the note | A9 |
| X10 Invariants | `tests/check_invariants.py` after all tests | The five statements of §3.1 hold for every row | One-command proof of consistency |

Local unit tests (pytest, no AWS) only for the pure functions: `validate-order`,
`calculate-total`, the reason codes of `reject-order`, and the counting part of `build-report`; for
the error routes of the two workflow files; and for `db/seed.py`. Everything else is tested on AWS.
