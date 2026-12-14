# EventBridge Dead-Letter Queue (DLQ) Setup & Recovery

City Air Tracker | AWS Region: `us-east-2` (Ohio) | Updated: December 14, 2026

## 1. Overview & Architecture

A Standard Amazon SQS queue is configured as the dead-letter queue (DLQ) for the daily EventBridge rule's Step Functions target. Its purpose is to retain events that EventBridge cannot deliver, so a teammate can investigate and recover a missed workflow execution instead of losing the event.

```mermaid
flowchart TD
    A[EventBridge daily rule] -->|Delivery succeeds| B[Step Functions]
    B --> C[ETL Lambda]
    C -->|Success or caught failure| D[Enrichment Lambda]
    A -->|Retryable delivery failure| E[Retry delivery]
    E -->|Delivery succeeds| B
    E -->|Retry limit or event age reached| F[SQS DLQ]
    A -->|Non-retryable delivery failure| F
    F --> G[Inspect and resolve]
    G -->|Retry needed| H[Manually start workflow]
    G -->|Obsolete or duplicate| I[Document and delete message]
```

The DLQ belongs to the **EventBridge rule target**, not the Lambda functions or Step Functions itself. Once `StartExecution` succeeds, later failures belong to Step Functions execution history, Lambda CloudWatch logs and application tracking. They do not enter this queue.

## 2. Configured Resources & Retry Policy

| Setting | Value |
| :--- | :--- |
| EventBridge rule | `city-air-tracker-daily-schedule` |
| Event bus | `default` |
| Target | `city-air-tracker-daily-pipeline` |
| EventBridge execution role | `EventBridgeStartStepFunctionsRole` |
| Queue name | `city-air-tracker-daily-dlq` |
| Queue type | Standard |
| Queue region | `us-east-2` |
| Maximum event age | 1 hour |
| Retry attempts | 2 (up to 3 total delivery attempts for retryable errors) |
| Queue message retention | 14 days (recommended configuration; exact saved value not supplied) |
| Visibility timeout | 30 seconds (recommended configuration; exact saved value not supplied) |
| Encryption | SSE-SQS (recommended configuration; exact saved value not supplied) |

The retry limit is for starting Step Functions, not rerunning a failed ETL or enrichment task. EventBridge can deliver a failed event to the DLQ immediately for certain non-retryable errors. The one-hour maximum event age limits stale delivery attempts, but two retries may be exhausted much earlier.

Queue creation, application of the access policy, the saved rule and target configuration, and actual failed-event delivery to the DLQ were confirmed by the operator. The EventBridge review screen also showed the correct DLQ and retry settings. Exact saved retention, visibility timeout and encryption values were not provided separately.

## 3. Queue Access Policy

The following policy was supplied and applied to the queue. It retains the account-level owner statement and allows the EventBridge service to send messages only from the designated scheduled rule.

```json
{
  "Version": "2012-10-17",
  "Id": "CityAirTrackerDLQPolicy",
  "Statement": [
    {
      "Sid": "OwnerAccess",
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::<AWS_ACCOUNT_ID>:root"
      },
      "Action": "sqs:*",
      "Resource": "arn:aws:sqs:us-east-2:<AWS_ACCOUNT_ID>:city-air-tracker-daily-dlq"
    },
    {
      "Sid": "AllowEventBridgeFailedEvents",
      "Effect": "Allow",
      "Principal": {
        "Service": "events.amazonaws.com"
      },
      "Action": "sqs:SendMessage",
      "Resource": "arn:aws:sqs:us-east-2:<AWS_ACCOUNT_ID>:city-air-tracker-daily-dlq",
      "Condition": {
        "ArnEquals": {
          "aws:SourceArn": "arn:aws:events:us-east-2:<AWS_ACCOUNT_ID>:rule/city-air-tracker-daily-schedule"
        }
      }
    }
  ]
}
```

The owner statement permits the account to delegate SQS access; it does not independently grant every IAM user unrestricted queue access. Team members still need appropriate identity-based permissions to inspect or remove messages. Typical operator actions include `sqs:ListQueues`, `sqs:GetQueueUrl`, `sqs:GetQueueAttributes`, `sqs:ReceiveMessage`, `sqs:DeleteMessage`, and optionally `sqs:ChangeMessageVisibility`. The queue was created after an initial `sqs:CreateQueue` authorization issue was resolved; the recovery procedures below describe the permissions teammates need to inspect and remove messages.

This project uses EventBridge **Rules** (`events:*`), not EventBridge Scheduler (`scheduler:*`). The console may add a resource policy statement when the queue is attached. Inspect the final policy to confirm the scoped `events.amazonaws.com` permission remains intact. If the rule is renamed, update the source ARN condition. The `city-air-tracker-prod` SAM/CloudFormation stack (`template.yaml`) manages the EventBridge rule and attaches `city-air-tracker-daily-dlq` via `DeadLetterConfig`, while the SQS queue and its access policy remain external shared account resources preserved across stack updates or deletions.

No separate SQS source queue or automated consumer is required. The SQS redrive allow policy and the queue's own dead-letter destination are not needed for this EventBridge target DLQ.

## 4. What Ends Up in the Queue?

| Failure | EventBridge DLQ? |
| :--- | :--- |
| EventBridge cannot start the state machine because its execution role is unauthorized | Yes, if DLQ delivery succeeds |
| Target state machine is missing or unavailable and delivery fails permanently | Yes, if DLQ delivery succeeds |
| Retryable target delivery error exhausts the retry policy | Yes, if DLQ delivery succeeds |
| ETL fails after Step Functions starts | No |
| Enrichment fails after Step Functions starts | No |
| Step Functions cannot invoke a Lambda after it starts | No |
| A Lambda returns zero new records successfully | No |

A message contains the failed event data and diagnostic SQS message attributes. Inspect the body and attributes separately; the original scheduled event is not necessarily the same as the constant JSON input that was configured for the Step Functions target.

| Message attribute | Meaning |
| :--- | :--- |
| `ERROR_CODE` | Category of target delivery error |
| `ERROR_MESSAGE` | Details about why delivery failed |
| `RULE_ARN` | EventBridge rule that attempted delivery |
| `TARGET_ARN` | Intended target resource |
| `RETRY_ATTEMPTS` | Number of retries, when provided |
| `EXHAUSTED_RETRY_CONDITION` | Retry count or event age condition, when applicable |

The queue is not permanent storage. Messages expire according to its retention setting. Delivery to the DLQ can itself fail (for example, because of a missing queue policy), so monitor DLQ delivery errors as well as the queue contents.

## 5. How to Inspect a Failed Event

Using the regular team IAM credentials:

1. Open **Amazon SQS → Queues** in `us-east-2` and select `city-air-tracker-daily-dlq`.
2. Select **Send and receive messages → Poll for messages**.
3. Open the individual message. Review the body, error attributes, timestamp, message ID and rule/target ARN.
4. Check the corresponding EventBridge rule and Step Functions execution history. Identify whether the workflow actually started, whether another teammate already recovered it, and whether the data is still needed.
5. Record the root cause and coordinate with the appropriate owner before retrying or deleting the message. Do not expose credentials or other sensitive data in shared logs.

Polling does not delete the message. Coordinate recovery with other teammates to avoid duplicate execution. With CLI consumers, received messages can temporarily become invisible and may reappear when the visibility timeout expires.

Optional CLI checks (Git Bash):

```bash
QUEUE_URL=$(aws sqs get-queue-url \
  --queue-name city-air-tracker-daily-dlq \
  --region us-east-2 --query QueueUrl --output text)

aws sqs get-queue-attributes --queue-url "$QUEUE_URL" \
  --attribute-names All --region us-east-2

aws sqs receive-message --queue-url "$QUEUE_URL" \
  --message-attribute-names All --message-system-attribute-names All \
  --max-number-of-messages 1 --wait-time-seconds 10 --region us-east-2
```

Receiving a message can affect its visibility; use these commands for an actual investigation rather than repeatedly polling production unnecessarily.

## 6. How to Retry or Discard a Failed Event

### Retry (manual recovery)

1. Fix or escalate the cause (for example, the target role cannot start the state machine).
2. Check Step Functions and Supabase to ensure the intended workload did not already run. Consider whether a newer scheduled execution has already processed the missing data. Avoid duplicate calls and writes.
3. Inspect the rule's configured target input in **EventBridge → Rules → Targets**. For this workflow, the intended constant input is `{}`; verify the saved value and any date-specific inputs before retrying. Do not blindly paste the SQS message body into the workflow.
4. Open **Step Functions → `city-air-tracker-daily-pipeline` → Start execution**. Use a unique, traceable execution name and the correct input. A manual start uses the currently deployed state machine definition; review its `max_batches` and whether replaying older work is supported.
5. Verify both Lambda outcomes in Step Functions, locate their CloudWatch logs, and match their request IDs against Supabase `pipeline_runs.id`. Verify actual data changes where applicable.
6. Once recovery is confirmed, delete the individual DLQ message and record the replacement execution ARN and result. If only one pipeline needs recovery, coordinate an appropriate targeted rerun instead of blindly repeating the full workflow.

The DLQ has no SQS source queue to redrive back to. SQS redrive is not a mechanism for directly restarting this EventBridge rule or its Step Functions target. Manual recovery is sufficient for this small daily workload.

### Discard (no retry needed)

If the event is obsolete, duplicate, already recovered, or intentionally not needed, document the message ID, original event time, reason for discarding and person responsible. Select that message in the SQS console and choose **Delete**. Do not purge the entire queue; other messages may require investigation. Message deletion is irreversible.

## 7. Monitoring Through CloudWatch

Open **CloudWatch → Metrics → All metrics** and use the `AWS/Events` namespace filtered by the rule name, and `AWS/SQS` filtered by queue name where permissions permit. Use Sum for EventBridge event counts.

| Namespace | Metric | Purpose |
| :--- | :--- | :--- |
| `AWS/Events` | `FailedInvocations` | Permanent target invocation failures |
| `AWS/Events` | `InvocationsSentToDlq` | Failed invocations moved to the DLQ |
| `AWS/Events` | `InvocationsFailedToBeSentToDlq` | Failed DLQ delivery; investigate promptly |
| `AWS/SQS` | `ApproximateNumberOfMessagesVisible` | Approximate number of messages awaiting inspection |
| `AWS/SQS` | `ApproximateAgeOfOldestMessage` | Approximate age of the oldest queued message |

Some error metrics appear only when nonzero. An empty queue or absent metric is not proof that the rule ran or that the DLQ works. A future improvement is an alarm when messages are waiting, or when an event cannot reach the DLQ. These additional alarms have not been configured or verified as part of this setup.

## 8. Verification & Repeatable Test Procedure

| Verification item | Status (December 12, 2026) |
| :--- | :--- |
| Queue created | Verified (operator-confirmed) |
| Scoped queue access policy applied | Verified (operator-confirmed) |
| DLQ and retry policy visible on EventBridge review page | Verified from screenshot |
| Rule created | Verified (operator-confirmed) |
| Saved target and queue attributes checked | Verified (operator-confirmed) |
| Failed EventBridge delivery reaches DLQ | Verified (operator-confirmed) |
| Inspect and delete individual messages | Recovery procedure documented; separate test details not supplied |
| Recovery through Step Functions, CloudWatch and Supabase | Recovery procedure documented; manual workflow verified separately |

To recheck the saved attachment, run:

```bash
aws events list-targets-by-rule \
  --rule city-air-tracker-daily-schedule --region us-east-2
```

Look for `DeadLetterConfig.Arn` ending in `city-air-tracker-daily-dlq`, `RetryPolicy.MaximumEventAgeInSeconds` of `3600`, and `RetryPolicy.MaximumRetryAttempts` of `2`.

To repeat an end-to-end delivery test, coordinate a separate, approved test rule and non-production target that fails at delivery. Use an isolated test queue or explicitly scoped test-rule permission in the queue policy; the production policy above does not authorize unrelated rules. Verify the failure metric, DLQ message and its diagnostic attributes, then document and delete the test message and remove test resources. Do not deliberately break the active production rule, remove Lambda images, or revoke production IAM permissions to force a failure. Sending a test message directly to SQS can verify inspection and deletion permissions, but does not prove EventBridge delivery works.

The operator confirmed successful failed-event delivery to the DLQ. The specific test message ID, error attributes, test timestamps and any recovery execution ARN were not supplied; no separate replay or discard test result is inferred. The recovery instructions above remain available for future incidents.

## References

- [AWS: Using dead-letter queues for undelivered EventBridge events](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-rule-dlq.html)
- [AWS: EventBridge monitoring metrics](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-monitoring.html)
- [AWS: Receiving and deleting SQS messages](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/step-receive-delete-message.html)
- [AWS: SQS queue parameters](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-configure-queue-parameters.html)
- Companion documentation: [EventBridge scheduling and CloudWatch monitoring](eventbridge_cloudwatch_setup.md)
- Project evidence: supplied queue access policy, team IAM updates, EventBridge review screenshots and operator updates and confirmation of completed verification on December 12, 2026.