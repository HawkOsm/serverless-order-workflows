# Test scenarios and results

> The AWS results below are from the version before `recover-orders`, the report re-check and the product ID
> length limit. Those three changes are covered by local tests only and have not been deployed.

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

**Results below:** AWS, eu-north-1, 27 December 2026. "Execution" is the start of the execution name.

## Mandatory tests

| Test | Scenario | Input | Expected result | Actual result | Execution |
|------|----------|-------|-----------------|---------------|-----------|
| T1 | Valid order | `t1_valid.json` (2×P100, 1×P200, EXPRESS) | Ends `OrderConfirmed`. `CONFIRMED`, subtotal 170.00, discount 0.00, delivery 15.00, total 185.00. 2 OrderItems rows. Payments `CAPTURED` 185.00. `notificationStatus = SENT` | Pass. `CONFIRMED`, subtotal 170.00, discount 0.00, delivery 15.00, total 185.00. 2 OrderItems rows. Payment `CAPTURED` 185.00. Notification `SENT` | `4c202aea` |
| T2 | Invalid order | `t2_invalid.json` (quantity 0, no paymentMethod, deliveryType TELEPORT) | Ends `OrderRejected`. `REJECTED`, `INVALID_ORDER`, three reasons listed, under a `FILE#…` key with `orderIdInFile = ORD-1002`. No Payments row, no stock change | Pass. Ends `OrderRejected`, `INVALID_ORDER`, all three reasons, key `FILE#incoming/t2_invalid.json#…`, `orderIdInFile = ORD-1002`. No payment, stock unchanged | `e15ec722` |
| T3 | Insufficient stock | `t3_insufficient_stock.json` (50×P300, stock 10) | `REJECTED`, `INSUFFICIENT_STOCK`, detail `[P300]`. No payment. P300 stays 10 | Pass. `INSUFFICIENT_STOCK`, `[P300]`. No payment. P300 = 10 | `4222325b` |
| T4 | Blocked customer | `t4_blocked_customer.json` (CUST-102) | `REJECTED`, `CUSTOMER_NOT_ELIGIBLE`. No payment, no stock change | Pass. `CUSTOMER_NOT_ELIGIBLE` (`BLOCKED`). No payment, stock unchanged | `5c107287` |
| T5 | Several products | `t5_multi_product.json` (P100, 2×P200, P300, STANDARD) | Map shows 3 iterations. `CONFIRMED`, subtotal 715.00, discount 71.50, delivery 0.00, total 643.50. 3 OrderItems rows | Pass. 3 Map iterations. Subtotal 715.00, discount 71.50, delivery 0.00, total 643.50. 3 OrderItems rows | `2c4e95de` |
| T6 | Temporary payment failure | `t6_payment_temporary_failure.json` | History: ProcessPayment fails twice with `PaymentUnavailableError`, third attempt succeeds. `CONFIRMED`, total 40.00. Exactly one Payments row | Pass. Two `PaymentUnavailableError`, then success. Total 40.00. One Payments row | `025ef4bd` |
| T7 | Permanent payment failure | `t7_payment_permanent_failure.json` | No retry. Catch → ReleaseInventory → RejectOrder. `REJECTED`, `PAYMENT_DECLINED`. No Payments row. P100 unchanged (stock taken and given back) | Pass. One attempt, `PaymentDeclinedError` → `ReleaseInventory` → `RejectOrder`. `PAYMENT_DECLINED`. No Payments row. P100 = 96 before and after | `f0dfde18` |
| T8 | Duplicate submission | `t8_duplicate.json`, then the same file again as `incoming/t8_copy.json` | First: `CONFIRMED`, 135.00. Second ends `DuplicateIgnored`. One Payments row. P200 reduced once. `duplicateAttempts = 1` | Pass. First `CONFIRMED` 135.00, second `DuplicateIgnored`. One Payments row. P200 47 → 46. `duplicateAttempts = 1` | `988147c8`, `1de2a97c` |
| T9 | Inventory updated | Read Products after T1 and T5 | P100: 100 → 98 → 97. P200: 50 → 49 → 47. P300: 10 → 9 | Pass. P100 98 → 97, P200 49 → 47, P300 10 → 9 | see T1, T5 |
| T10 | Price change after completion | `t10_price_change.json` (1×P200, total 120.00); then set P200 to 150.00 (command below); then `t10b_after_price_change.json` | First order still total 120.00, OrderItems unitPrice 120.00. Second order charged 150.00. Earlier report revenue unchanged | Pass. ORD-1010 still 120.00 with unitPrice 120.00 after the change. ORD-1015 charged 150.00. The earlier report still says 1403.49 | `86f6302a`, `cf7bcfbe` |
| T11 | Scheduled report | Wait for the schedule | New `reports/YYYY/MM/DD/report-*.json` without manual start; the execution was started by the scheduler; counts match the Orders table for that window | Pass. Started by the schedule. `report-20261227T073231Z-20261227T073731Z.json`: 16 orders, 8 successful, 8 rejected, 1 technical failure, revenue 1403.49. Same numbers in the Orders table for that window | `156b30c0` |

Stock after T1–T10b: P100 = 96, P200 = 44, P300 = 9.
In this run the extra tests came before T10b. They sold two more P100, so the final stock was P100 = 94, P200 = 44,
P300 = 9, P400 = 0.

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
| X1 | Notification failure | `extra_notification_failure.json` | `RecordNotificationFailure` runs. Order `CONFIRMED`, `notificationStatus = FAILED`. One payment | Pass. 3 attempts, then `RecordNotificationFailure`. `CONFIRMED`, `notificationStatus = FAILED`. One payment | `9e3df9e9` |
| X2 | Last unit, two buyers | `extra_race_a.json` + `extra_race_b.json` uploaded together (both 1×P400, `reserveDelaySeconds: 5`) | One `CONFIRMED`. The other `REJECTED`, `INSUFFICIENT_STOCK`, **no Payments row**. P400 = 0, never −1 | Pass. ORD-1012 `CONFIRMED`; ORD-1013 `REJECTED`, `INSUFFICIENT_STOCK`, no Payments row. P400 = 0 | `c84bf40c`, `d33af012` |
| X3 | Payment ok, confirm fails | `extra_confirm_failure.json` | Ends `OrderFailed`. `REJECTED`, `PROCESSING_ERROR`. Payments `REFUNDED`. Stock as before. Alarm `workflow-failed` goes off | Pass. `RefundPayment` → `ReleaseInventory` → `RejectOrder`, ends `OrderFailed`. `PROCESSING_ERROR`, payment `REFUNDED`, P100 = 94 before and after. The alarm went off about 2 minutes later; it had stayed OK during T1–T8 | `a0e12f6d` |
| X4 | Unreadable file | `extra_unreadable.json` (broken JSON) | `REJECTED` under a `FILE#…` key, `UNREADABLE_FILE` | Pass. `UNREADABLE_FILE` under a `FILE#…` key | `3a535ba0` |
| X5 | Retries used up | `extra_payment_always_temporary.json` | 4 attempts, then `REJECTED`, `PAYMENT_UNAVAILABLE`. No payment. Stock given back | Pass. 4 attempts, `PAYMENT_UNAVAILABLE`. No payment. Stock given back | `3a122dbe` |
| X6 | Same order, same moment | `extra_same_order_twice.json` uploaded twice at the same moment, under two names (command below) | One confirms, one ends `DuplicateIgnored`. One payment. P100 reduced once | Pass. One `OrderConfirmed`, one `DuplicateIgnored`. One payment. P100 95 → 94 | `2b26fa5b`, `19369d4b` |
| X7 | Discount boundary | Unit test of `calculate-total` | Subtotal 500.00 (50000 cents) → no discount; 500.01 (50001 cents) → discount 50.00 (5000 cents) | Pass (unit test) | – |
| X8 | Rule filter | `x8_not_json.txt` to `incoming/`; `t1_valid.json` to `other/` | No execution starts | Pass. No execution for the `.txt` file, and none for `t1_valid.json` uploaded outside `incoming/` (at the top of the bucket, not in `other/`) | – |
| X9 | Empty report | A window with no orders | Report with zeros and the note | Pass. 0 orders and the note "No orders were processed in this period." | `156b30bf` |

X6 upload command (`&` starts both uploads at the same moment):

```bash
aws s3 cp samples/extra_same_order_twice.json s3://<OrdersBucketName>/incoming/x6_a.json &
aws s3 cp samples/extra_same_order_twice.json s3://<OrdersBucketName>/incoming/x6_b.json &
wait
```
