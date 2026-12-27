# Demo video script (target 8 min)

Each line maps to a required point in spec §9.2. The test switch
`EnableSimulation` must be on, which is the default (README §6). Prepare the uploads in advance; keep the
Step Functions console, DynamoDB explorer, S3 console and the CloudWatch dashboard open in tabs.
Crop or hide the account menu (it shows the account ID).

| Time | Show | Required point |
|------|------|----------------|
| 0:00 | Architecture diagram; main decisions: Standard workflow, DynamoDB conditional writes, reserve stock before payment, saga: refund → release stock → reject | Architecture, decisions |
| 0:45 | Lambda console: the 15 functions | Deployed Lambdas |
| 1:15 | DynamoDB: 5 tables; Products and Customers seed rows | Database structure and data |
| 1:45 | Both state machines' graphs | Both workflows |
| 2:15 | Upload `t1_valid.json` → execution appears on its own → green graph | S3 → EventBridge → workflow |
| 3:00 | Same execution: `IsOrderValid` / `ChecksPassed` (Choice), `RunChecks` (Parallel), `CheckEachItem` iterations (Map) | Choice / Parallel / Map |
| 3:30 | Orders + OrderItems rows; Products stock decreased | DB updates after success |
| 4:00 | `t4_blocked_customer` and `t3` → red `OrderRejected`, reason in DB | Unsuccessful processing |
| 4:30 | `t6` → ProcessPayment retry events in the history | Retry |
| 5:00 | `t7` → Catch → `ReleaseInventory` → `RejectOrder`; `extra_confirm_failure` → `RefundPayment` first: payment `REFUNDED`, stock back | Error handling, compensation |
| 5:40 | `extra_notification_failure` → order still `CONFIRMED`, `notificationStatus = FAILED` | Notification failure |
| 6:00 | Upload `t8` twice → second `DuplicateIgnored`, one Payments row | Duplicate handling |
| 6:30 | Race (X2): one confirmed, one rejected **before** payment, P400 = 0 | Concurrency |
| 7:00 | Scheduler console → report executions started by the schedule | Scheduler |
| 7:20 | Open the report JSON in S3 | Report in S3 |
| 7:40 | CloudWatch dashboard: executions, p95 duration, confirmed vs rejected, revenue; one failed step in Logs Insights | Monitoring |
