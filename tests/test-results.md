# Test scenarios and results

## Setup

1. Deploy, wait 15 minutes (docs/aws-guide.md), then `python db/seed.py --stage demo --reset`.
   Seed stock: P100 = 100, P200 = 50, P300 = 10, P400 = 1, P500 = 0.
2. Run the tests **in the order below**; the expected stock numbers depend on it.
3. Upload with:

   ```bash
   aws s3 cp samples/<file> s3://<OrdersBucketName>/incoming/<file>
   ```

4. For each test record the actual result and the execution **name** (not the full ARN: it
   contains the account ID), plus a screenshot in `docs/screenshots/`.
5. To run again: reseed with `--reset` (order IDs are single-use).

## Mandatory tests

| Test | Scenario | Input | Expected result | Actual result | Execution |
|------|----------|-------|-----------------|---------------|-----------|
| T1 | Valid order | `t1_valid.json` (2×P100, 1×P200, EXPRESS) | Ends `OrderConfirmed`. `CONFIRMED`, subtotal 170.00, discount 0.00, delivery 15.00, total 185.00. 2 OrderItems rows. Payments `CAPTURED` 185.00. `notificationStatus = SENT` | | |
| T2 | Invalid order | `t2_invalid.json` (quantity 0, no paymentMethod, deliveryType TELEPORT) | Ends `OrderRejected`. `REJECTED`, `INVALID_ORDER`, three reasons listed, under a `FILE#…` key with `orderIdInFile = ORD-1002`. No Payments row, no stock change | | |
| T3 | Insufficient stock | `t3_insufficient_stock.json` (50×P300, stock 10) | `REJECTED`, `INSUFFICIENT_STOCK`, detail `[P300]`. No payment. P300 stays 10 | | |
| T4 | Blocked customer | `t4_blocked_customer.json` (CUST-102) | `REJECTED`, `CUSTOMER_NOT_ELIGIBLE`. No payment, no stock change | | |
| T5 | Several products | `t5_multi_product.json` (P100, 2×P200, P300, STANDARD) | Map shows 3 iterations. `CONFIRMED`, subtotal 715.00, discount 71.50, delivery 0.00, total 643.50. 3 OrderItems rows | | |
| T6 | Temporary payment failure | `t6_payment_temporary_failure.json` | History: ProcessPayment fails twice with `PaymentUnavailableError`, third attempt succeeds. `CONFIRMED`, total 40.00. Exactly one Payments row | | |
| T7 | Permanent payment failure | `t7_payment_permanent_failure.json` | No retry. Catch → ReleaseInventory → RejectOrder. `REJECTED`, `PAYMENT_DECLINED`. No Payments row. P100 unchanged (stock taken and given back) | | |
| T8 | Duplicate submission | `t8_duplicate.json`, then the same file again as `incoming/t8_copy.json` | First: `CONFIRMED`, 135.00. Second ends `DuplicateIgnored`. One Payments row. P200 reduced once. `duplicateAttempts = 1` | | |
| T9 | Inventory updated | Read Products after T1 and T5 | P100: 100 → 98 → 97. P200: 50 → 49 → 47. P300: 10 → 9 | | |
| T10 | Price change after completion | `t10_price_change.json` (1×P200, total 120.00); then set P200 to 150.00 (command below); then `t10b_after_price_change.json` | First order still total 120.00, OrderItems unitPrice 120.00. Second order charged 150.00. Earlier report revenue unchanged | | |
| T11 | Scheduled report | Wait for the schedule | New `reports/YYYY/MM/DD/report-*.json` without manual start; the execution was started by the scheduler; counts match the Orders table for that window | | |

Stock after T1–T10b: P100 = 96, P200 = 44, P300 = 9.

T10 price change command:

```bash
aws dynamodb update-item --table-name se4458-demo-Products \
  --key '{"productId":{"S":"P200"}}' \
  --update-expression 'SET unitPrice = :p' \
  --expression-attribute-values '{":p":{"N":"15000"}}'
```

## Extra tests

| Test | Scenario | Input | Expected result | Actual result | Execution |
|------|----------|-------|-----------------|---------------|-----------|
| X1 | Notification failure | `extra_notification_failure.json` | `RecordNotificationFailure` runs. Order `CONFIRMED`, `notificationStatus = FAILED`. One payment | | |
| X2 | Last unit, two buyers | `extra_race_a.json` + `extra_race_b.json` uploaded together (both 1×P400, `reserveDelaySeconds: 5`) | One `CONFIRMED`. The other `REJECTED`, `INSUFFICIENT_STOCK`, **no Payments row**. P400 = 0, never −1 | | |
| X3 | Payment ok, confirm fails | `extra_confirm_failure.json` | Ends `OrderFailed`. `REJECTED`, `PROCESSING_ERROR`. Payments `REFUNDED`. Stock as before. Alarm `workflow-failed` goes off | | |
| X4 | Unreadable file | `extra_unreadable.json` (broken JSON) | `REJECTED` under a `FILE#…` key, `UNREADABLE_FILE` | | |
| X5 | Retries used up | `extra_payment_always_temporary.json` | 4 attempts, then `REJECTED`, `PAYMENT_UNAVAILABLE`. No payment. Stock given back | | |
| X6 | Same order, same moment | `extra_same_order_twice.json` uploaded twice at the same moment, under two names (command below) | One confirms, one ends `DuplicateIgnored`. One payment. P100 reduced once | | |
| X7 | Discount boundary | Unit test of `calculate-total` | Subtotal 500.00 (50000 cents) → no discount; 500.01 (50001 cents) → discount 50.00 (5000 cents) | | |
| X8 | Rule filter | `x8_not_json.txt` to `incoming/`; `t1_valid.json` to `other/` | No execution starts | | |
| X9 | Empty report | A window with no orders | Report with zeros and the note | | |
| X10 | Invariants | `tests/check_invariants.py` after all tests | The five invariants of docs/design.md §3.1 hold for every row | | |

X6 upload command (`&` starts both uploads at the same moment):

```bash
aws s3 cp samples/extra_same_order_twice.json s3://<OrdersBucketName>/incoming/x6_a.json &
aws s3 cp samples/extra_same_order_twice.json s3://<OrdersBucketName>/incoming/x6_b.json &
wait
```
