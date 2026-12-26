# DynamoDB data model

All tables use on-demand capacity (`PAY_PER_REQUEST`). Table names are `se4458-<stage>-<Name>`.
Money is stored as a whole number of cents (2500 = 25.00 USD) in every table and between workflow
states: `unitPrice`, `lineTotal`, `subtotal`, `discount`, `deliveryCharge`, `totalAmount` and
`amount` are all cents. Whole numbers are exact and floating-point numbers are not, so no rounding
error can appear. (boto3 returns DynamoDB numbers as `Decimal`; the code turns them into `int`
right after reading.) Amounts become `"185.00"` text only for people (the report's
`totalRevenueText`). All timestamps are ISO-8601 in UTC.

| Table | Key | Attributes |
|-------|-----|------------|
| **Customers** | `customerId` | `name`, `eligibilityStatus` (`ACTIVE` / `BLOCKED`) |
| **Products** | `productId` | `name`, `unitPrice`, `availableQuantity` |
| **Orders** | `orderId` | `customerId`, `contentHash`, `status` (`PROCESSING` / `CONFIRMED` / `REJECTED`), `executionId`, `sourceKey`, `orderIdInFile`, `createdAt`, `stockReserved` (bool), `reservedItems` (list of `{productId, quantity}`), `subtotal`, `discount`, `deliveryCharge`, `totalAmount`, `paymentId`, `rejectionReason`, `rejectionDetail`, `notificationStatus` (`PENDING` / `SENT` / `FAILED`), `notifiedAt`, `notificationError`, `duplicateAttempts`, `processedAt`, `processedDate` |
| **OrderItems** | `orderId` + `productId` | `name`, `quantity`, `unitPrice` (price at purchase), `lineTotal` |
| **Payments** | `orderId` | `paymentId`, `amount`, `method`, `status` (`CAPTURED` / `REFUNDED`), `executionId`, `createdAt`, `refundedAt` |

The four logical entities of the spec map as: Customers → Customers; Products → Products;
Orders → Orders; Order Items → OrderItems. Payments is our stand-in for the payment provider's
ledger.

Notes:

- `processedAt` is written once, in the same write that sets the final status.
- A rejected order has `totalAmount = 0`: nothing was kept from the customer.
- `OrderItems` rows exist only for confirmed orders. They are written in the same transaction
  that confirms the order, so an order is never confirmed without its items.
- `reservedItems` is stored on the order so that `reject-order` knows what to give back from the
  database, without trusting the workflow input.
- `stockReserved` means that stock was taken for this order. It stays `true` on a rejected order:
  the write that set `REJECTED` also gave the stock back.
- `contentHash` is a hash of the customer, the items, the payment method and the delivery type. When
  an order ID is taken, `claim-order` compares it: the same hash is the same order again, another
  hash is another order with a used ID.
- Unreadable files, invalid orders and orders whose ID belongs to another order are stored under
  the key `FILE#<s3 key>#<sequencer>`, with the ID from the file, if it could be read, in
  `orderIdInFile`. S3 gives every upload its own `sequencer`, so an event that arrives twice does
  not make a second `FILE#` row.
- `status`, `name` and `method` are reserved words in DynamoDB. Expressions must use a placeholder
  for them, for example `#s` with `ExpressionAttributeNames={"#s": "status"}`.

## Index

`Orders.byProcessedDate`: partition key `processedDate` (`YYYY-MM-DD`), sort key `processedAt`.
Projects `status`, `totalAmount`, `customerId`, `rejectionReason`. Orders still `PROCESSING` have
no `processedDate`, so they are not in the index (a "sparse index"). The report queries one
partition per day in its window and never scans the table.

Limitation: all orders of one day share one partition key in this index. At 100,000 orders per
hour a sharded key (`processedDate#0..9`) would spread the writes.

## Access patterns

| Step | Operation | Condition |
|------|-----------|-----------|
| `claim-order` | `PutItem Orders` (`status=PROCESSING`, `stockReserved=false`) | `attribute_not_exists(orderId)` |
| `check-customer` | `GetItem Customers`, strongly consistent | – |
| `check-product` | `GetItem Products`, strongly consistent | – |
| `reserve-inventory` | Transaction: `Update Products` per item (`availableQuantity − q`); `Update Orders` (`stockReserved=true`, `reservedItems`) | product: `availableQuantity >= :q`; order: `status=PROCESSING AND executionId=:me AND stockReserved=false` |
| `process-payment` | `GetItem Payments`; transaction: `Put Payments`, `ConditionCheck Orders` | payment: `attribute_not_exists(orderId)`; order: `status=PROCESSING AND executionId=:me` |
| `confirm-order` | Transaction: `Put OrderItems` per item; `Update Orders` (`CONFIRMED`, amounts, `processedAt`); `ConditionCheck Payments` | order: `status=PROCESSING AND executionId=:me AND stockReserved=true`; payment: `status=CAPTURED AND amount=:total` |
| `reject-order` | `GetItem Orders`, `GetItem Payments`; transaction: `Update Orders` (`REJECTED`); `Update Products` per reserved item (`+ q`); `Update Payments` (`REFUNDED`) or `ConditionCheck` that no payment exists | order: `status=PROCESSING AND executionId=:me AND stockReserved=<value read>`; payment: `status=CAPTURED`, or `attribute_not_exists(orderId)` |
| `reject-order`, order not claimed by this execution | `PutItem Orders` (`status=REJECTED`), under the order ID or a `FILE#…` key | `attribute_not_exists(orderId)` |
| `send-notification` | `GetItem Orders`; `UpdateItem Orders` (`notificationStatus=SENT`) | `executionId=:me` |
| `RecordNotificationFailure` (Step Functions, no Lambda) | `UpdateItem Orders` (`notificationStatus=FAILED`) | `executionId=:me`, and `notificationStatus` is not `SENT` |
| `build-report` | `Query byProcessedDate`, following `LastEvaluatedKey` | – |

All reads of `Orders` and `Payments` in the order flow are strongly consistent too: they decide
whether something is undone.

**The rule behind all of them:** every write that changes stock, money or the status of an order is
conditional on the `Orders` row (`status = PROCESSING` and the owning `executionId`). A late or
repeated write fails its condition and changes nothing.

A DynamoDB transaction holds at most 100 items and cannot touch one item twice. The largest
transaction here has `n + 2` items for `n` products. Validation allows at most 20 products and
no repeated `productId`, so both limits hold.
