# Step pipeline: how one order moves through the system

**Status (27 December 2026):** built and tested on our own computer, except section 5, which is not
built. The workflow file is `statemachines/order.asl.json`.

## 1. The pipeline

Left: the normal way down. Right: the undo steps, like a staircase. A failure enters the staircase at
the step it needs and goes down from there.

```mermaid
flowchart TD
    CL[ClaimOrder<br/>save the order ID] --> CH[RunChecks<br/>customer and products, in parallel]
    CH --> CT[CalculateTotal]
    CT --> RI[ReserveInventory<br/>hold the stock]
    RI --> PP[ProcessPayment<br/>up to 3 retries]
    PP --> CP[ConfirmPayment<br/>is the payment correct?]
    CP --> CO[ConfirmOrder<br/>status CONFIRMED]
    CO --> SN[SendNotification<br/>tell the customer the result]

    CO -. any error .-> RF[RefundPayment]
    CP -. any other error .-> RF
    PP -. unknown error:<br/>check it .-> CP
    CP -. PaymentNotFoundError .-> RL[ReleaseInventory]
    PP -. PaymentDeclinedError<br/>PaymentUnavailableError .-> RL
    RI -. OutOfStockError<br/>or unknown error .-> RL
    CT -. error .-> RO[RejectOrder]
    CH -. blocked, no stock, error .-> RO

    RF --> RL
    RL --> RO
    RO --> SN
    SN --> Q{Result?}
    Q -- confirmed --> OK([OrderConfirmed])
    Q -- business reason --> REJ([OrderRejected])
    Q -- technical error --> FAIL([OrderFailed])
```

**The rule for payment failures:** not paid goes to `ReleaseInventory`. Paid goes to `RefundPayment`.
Not sure goes to `ConfirmPayment`, which finds out. No failure goes back to `ProcessPayment`; only
`ProcessPayment` retries itself.

**The customer is told in both cases:** after `ConfirmOrder` and after `RejectOrder`. It is the same
step, `SendNotification`, with a different message. If it fails, only `notificationStatus = FAILED` is
saved. The result of the order does not change, and the payment is not repeated.

**Not in the drawing:** `LoadOrder` reads the file and `ValidateOrder` checks it, before `ClaimOrder`.
A bad file goes to `RecordInvalidOrder`, which saves it as rejected. It gets no message, because its
customer ID cannot be trusted. The same order sent again ends in `DuplicateIgnored`.

## 2. The steps

### Normal way

| Step | What it does |
|---|---|
| `LoadOrder` | Reads the file from S3 |
| `ValidateOrder` | Checks the fields |
| `ClaimOrder` | Saves the order ID with status `PROCESSING`. The same ID cannot be saved twice |
| `CheckCustomer`, `CheckProduct` | Run in parallel. `CheckProduct` runs once per product, at most 5 at a time |
| `CalculateTotal` | Prices, discount, delivery |
| `ReserveInventory` | Holds the stock: all products or none |
| `ProcessPayment` | Takes the payment |
| `ConfirmPayment` | Reads the stored payment and checks it: is it there, and is the amount right? Changes nothing. It gives the payment to `ConfirmOrder`, also when the answer of `ProcessPayment` was lost |
| `ConfirmOrder` | Saves the order items and sets the order to `CONFIRMED`. The held stock is now final |
| `SendNotification` | Tells the customer |

**Why does `ConfirmOrder` look at the payment again?** Something can change between the two steps, for
example a refund. So `ConfirmOrder` writes `CONFIRMED` only if the payment is still there with the right
amount, in one database transaction. An order can never be confirmed without its payment.

### Undo steps

| Step | What it does | If it runs twice |
|---|---|---|
| `RefundPayment` | Sets the order to `CANCELLING` and refunds the payment, if there is one | Already refunded: does nothing |
| `ReleaseInventory` | Sets the order to `CANCELLING`, gives the stock back and marks it as not held | Not held any more: gives nothing back a second time |
| `RejectOrder` | Sets the order to `REJECTED` and saves the reason. Refuses while stock is still held | Already rejected: does nothing |

`ReleaseInventory` always sets `CANCELLING`, also when no stock was held. Otherwise a slow
`ReserveInventory` could still take stock after it.

**Each undo step is one database transaction: everything in it happens, or nothing.** The conditions are
part of the same transaction. The step does not "look first and write later", because a slow payment
could arrive in between. If a condition fails, the step reads the order again and decides again.

Each undo step is tried up to 8 more times. The first one also saves the reason, so it is not lost if
the undo itself breaks later.

## 3. What happens at each failure

| Where it fails | Way down | Reason stored | End |
|---|---|---|---|
| File unreadable | save as rejected | `UNREADABLE_FILE` | `OrderRejected` |
| Order invalid | save as rejected | `INVALID_ORDER` | `OrderRejected` |
| ID already used by a different order | save as rejected | `ORDER_ID_CONFLICT` | `OrderRejected` |
| Customer blocked or unknown | Reject | `CUSTOMER_NOT_ELIGIBLE` | `OrderRejected` |
| Not enough stock at the check | Reject | `INSUFFICIENT_STOCK` | `OrderRejected` |
| Sold out while holding the stock | Release → Reject | `INSUFFICIENT_STOCK` | `OrderRejected` |
| Card declined: `PaymentDeclinedError` | Release → Reject | `PAYMENT_DECLINED` | `OrderRejected` |
| Payment service busy after 3 retries: `PaymentUnavailableError` | Release → Reject | `PAYMENT_UNAVAILABLE` | `OrderRejected` |
| `ProcessPayment`: unknown error, for example no answer | none yet: `ConfirmPayment` checks if there is a payment | none | depends on the check |
| `ConfirmPayment`: no payment stored, `PaymentNotFoundError` | Release → Reject | `PAYMENT_NOT_FOUND` | `OrderFailed` |
| `ConfirmPayment`: any other error | Refund → Release → Reject | `PROCESSING_ERROR` | `OrderFailed` |
| `ConfirmOrder`: any error | Refund → Release → Reject | `PROCESSING_ERROR` | `OrderFailed` |
| Technical error before `ClaimOrder` | save as rejected | `PROCESSING_ERROR` | `OrderFailed` |
| Any other technical error | from the step it needs | `PROCESSING_ERROR` | `OrderFailed` |

### The payment errors

| Error name | What it means | Was the customer charged? | Next step |
|---|---|---|---|
| `PaymentDeclinedError` | The card was refused | No | `ReleaseInventory` |
| `PaymentUnavailableError` | The payment service said "busy" | No | `ReleaseInventory` |
| `PaymentNotFoundError` | `ConfirmPayment` finds no payment | No | `ReleaseInventory` |
| Any other error in `ProcessPayment` | No answer, or something broke | Not sure | `ConfirmPayment` |
| Any other error in `ConfirmPayment` | The check itself failed | Not sure | `RefundPayment` |

**Why does an unknown error go to `ConfirmPayment`?** Maybe the payment worked and only the answer was
lost. If `ConfirmPayment` finds a correct payment, the order simply continues, and the customer keeps
it. If there is no payment, the stock is given back.

**If the check itself fails,** `RefundPayment` looks again and refunds only if there is a payment. A
wrong amount would also end here. It should not happen, because one order has one total.

## 4. Two safety rules

**Rule 1: no payment after the undo has started.** `ReserveInventory`, `ProcessPayment` and
`ConfirmOrder` work only while the order is `PROCESSING`. The first undo step changes it to
`CANCELLING`. A payment that arrives late is then refused by the database.

**Rule 2: no stock back while a payment is still there.** The transaction of `ReleaseInventory` has the
condition "no payment, or already refunded". If there is a payment, nothing is written, and the workflow
goes to `RefundPayment` first. This covers one rare case: the first payment try is slow, the second one
is declined, and then the first one arrives.

If `RefundPayment` or `ReleaseInventory` finds that the order is already `CONFIRMED` (only the answer
was lost), nothing is undone and the order ends as `OrderConfirmed`.

```mermaid
stateDiagram-v2
    [*] --> PROCESSING: ClaimOrder
    PROCESSING --> CONFIRMED: ConfirmOrder
    PROCESSING --> CANCELLING: RefundPayment or ReleaseInventory
    PROCESSING --> REJECTED: RejectOrder, nothing held
    CANCELLING --> REJECTED: RejectOrder
    CONFIRMED --> [*]
    REJECTED --> [*]
```

## 5. When the workflow itself stops (not built)

This part is not required by the assignment. Without it, a person must continue a stopped workflow with
Redrive, and the stock stays held until then.

A workflow can be stopped by hand, run out of time, or fail inside an undo step. Then nobody is left to
clean up. Step Functions sends an event, and a small extra workflow goes down the same staircase:

```mermaid
flowchart LR
    EV([Workflow stopped,<br/>timed out or broken]) --> W[Wait 60 s] --> F[FindOrder<br/>by workflow ID]
    F -- found --> RF[RefundPayment] --> RL[ReleaseInventory] --> RO[RejectOrder] --> SN[SendNotification] --> D([OrderUndone])
    F -- no order --> NO([NothingToUndo])
```

- It always starts at the top, because a step with nothing to undo does nothing.
- `FindOrder` is a direct database query, not a Lambda.
- The 60 seconds let a Lambda finish that was still running (30 seconds at most).
- If the order was already confirmed or rejected, only the message is sent, if it was not tried yet.
  A message that failed (`FAILED`) is not sent again.
- If an undo step fails here too, an alarm goes off. A person continues the workflow with Redrive.
- The EventBridge rule accepts only events of the order workflow, with status `FAILED`, `TIMED_OUT` or
  `ABORTED`. It ignores the normal ends `OrderRejected` and `OrderFailed`. So the undo workflow can never
  start itself.

## 6. Compared with the saga example

The example is the usual "transaction rollback" picture for Step Functions. Ours has the same shape:

| Example | Ours | Difference |
|---|---|---|
| Place Order | `ClaimOrder` | same |
| Update Inventory | `ReserveInventory` | the stock is held, and final only after payment |
| Make Payment | `ProcessPayment` | same |
| Is payment success | `ConfirmPayment` | a real step: it checks the payment in the database |
| Transaction success | `ConfirmOrder` | an extra step, because the assignment asks to confirm the order |
| Choice "is ERROR" after each step | `Catch` on each step | the assignment asks for `Catch`. `Choice` is used for business questions, such as "is the customer blocked?" |
| Revert Payment | `RefundPayment` | same |
| Revert Inventory | `ReleaseInventory` | same |
| Remove Order | `RejectOrder` | we keep the order: the report must count rejected orders |

## 7. Does it fit the assignment?

| Requirement | Where |
|---|---|
| At least 5 Lambdas, one job each | 16 functions |
| Two workflows | order and report. The undo workflow from section 5 is an extra and not built |
| Choice, Parallel, Map | order valid? duplicate? checks passed? / `RunChecks` / `CheckProduct` |
| Retry and Catch | payment retries / the arrows into the staircase |
| Termination states | `OrderConfirmed`, `DuplicateIgnored`, `OrderRejected`, `OrderFailed` |
| Successful payment confirms the order | `ConfirmPayment`, then `ConfirmOrder` |
| Inventory updated for successful orders | held before payment, final at `ConfirmOrder`, given back otherwise |
| No duplicate payment or stock change | `ClaimOrder`, and every step can safely run twice |
| See which operation failed | the red step in the graph, the stored reason, two red ends |

**What changed in the code**

| | Before | Now |
|---|---|---|
| Lambda functions | 12 | 15: `confirm-payment`, `refund-payment` and `release-inventory` are new |
| Order status | `PROCESSING`, `CONFIRMED`, `REJECTED` | also `CANCELLING` |
| Red ends | `OrderRejected`, `OrderStuck` | `OrderRejected`, `OrderFailed` |
| Products checked at once | 10 | 5 |

**Details to remember while coding**

- After an unknown error in `ProcessPayment` there is no payment result in the workflow data. So
  `ConfirmOrder` takes the payment from the answer of `ConfirmPayment`.
- `ConfirmPayment` treats a refunded payment as "not found".
- A second error must not replace the first one. It is saved in its own place. Otherwise "card declined"
  could end as a technical error.
- Named errors that must not be retried come before the general retry rule.
- In the undo workflow, the undo steps get the ID of the stopped workflow, not their own.

**Not built: a payment queue.** If the payment service is still busy after 3 retries, the order is
rejected. The README answer describes how SQS could help.

**Known limits**

- An order whose workflow is stopped stays `PROCESSING` with its stock held, until section 5 or a person
  cleans it up.
- AWS sends the "workflow stopped" event on a best-effort basis. If it is missing, a person must start
  the undo workflow by hand.
- Payment and refund are simulated. With a real provider the money moves outside our database, so a
  late payment could not be refused, only refunded.

**Sources**

- [AWS Prescriptive Guidance, saga orchestration](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/saga-orchestration.html)
- [Compensating Transaction pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction)
- [Step Functions events in EventBridge](https://docs.aws.amazon.com/step-functions/latest/dg/eventbridge-integration.html)
- [Redrive](https://docs.aws.amazon.com/step-functions/latest/dg/redrive-executions.html)
