# CloudWatch Alarms Setup & Documentation

This document describes the AWS CloudWatch alarms configured to monitor the City Air Tracker Lambda pipelines, the threshold rules used to trigger alerts, and the notification routing setup.


## 1. Overview & Architecture

Alerts are split into two AWS services:
1. **Amazon CloudWatch Metric Alarms:** Continuously evaluate Lambda error metrics over 5-minute windows (provisioned via the `city-air-tracker-prod` SAM/CloudFormation stack in [`template.yaml`](../template.yaml)).
2. **Amazon SNS Topic (`etl-pipeline-alerts`):** Acts as a central external hub that delivers email notifications to all subscribed team members whenever an alarm transitions to the `ALARM` state.


## 2. Monitored Resources & Alarms

| Alarm Name | Target Resource (`FunctionName`) | Namespace | Metric Name | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `etl-pipeline-errors` | `etl-pipeline` | `AWS/Lambda` | `Errors` | Detects unhandled exceptions, crashes, or timeouts during Phase 1 ETL execution. |
| `enrichment-pipeline-errors`| `enrichment-pipeline` | `AWS/Lambda` | `Errors` | Detects unhandled exceptions, crashes, or timeouts during Phase 2 enrichment execution. |
---

## 3. Evaluation & Threshold Configuration

Because the pipelines run on an EventBridge schedule, the alarms are configured to prevent false positives during idle periods between scheduled runs.

| Setting | Configured Value | Behavior & Rationale |
| :--- | :--- | :--- |
| **Statistic** | `Sum` | Counts the total number of failed invocations within the evaluation period. |
| **Period** | `5 minutes` (`300s`) | Aggregates error counts in 5-minute intervals. |
| **Condition** | `Static` (`>= 1`) | Triggers immediately if **1 or more** invocations fail within a single period. |
| **Datapoints to Alarm** | `1 out of 1` | Requires only a single breaching 5-minute window to fire (no delay). |
| **Treat Missing Data As** | `Good (not breaching)` | Keeps the alarm in the `OK` state during quiet hours when no scheduled Lambda runs occur. |
---


## 4. Notifications

All alarms publish state changes (`In alarm`) to a single SNS topic:

* **SNS Topic Name:** `etl-pipeline-alerts`
* **Topic ARN:** `arn:aws:sns:us-east-2:<AWS_ACCOUNT_ID>:etl-pipeline-alerts`
* **Protocol:** `Email`
* **Recipients:**
  * Camilo Ochoa
  * William Vasquez
  * Dominic Campanaro
---


## 5. Test

### Alert Delivery
To verify end-to-end email delivery without forcing a real failure in production:

```bash
aws cloudwatch set-alarm-state \
  --alarm-name "etl-pipeline-errors" \
  --state-value ALARM \
  --state-reason "Testing SNS email delivery" \
  --region us-east-2
```
*(The alarm will automatically return to `OK` on its next 5-minute evaluation cycle.)*