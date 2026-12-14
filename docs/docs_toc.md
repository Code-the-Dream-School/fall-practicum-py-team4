# Docs Index

The `docs/` folder is organized by purpose so contributors can find the right starting point faster.

## Setup & Cloud Deployment

Use these docs to configure AWS access, deploy and verify the Lambda pipelines, and monitor production runs.

* [AWS IAM Policies & Team Setup](./aws_iam_policies_team_setup.md)
* [AWS Lambda Deployment (`etl-pipeline` & `enrichment-pipeline`)](./lambda_deployment.md)
* [AWS SAM Deployment & Cutover](./sam_info.md)
* [Deployment Notes & Verification Runbook](./deployment_notes.md)
* [CloudWatch Alarm Documentation](./cloudwatch_alarm_documentation.md)
* [EventBridge & CloudWatch Setup](./reference/eventbridge_cloudwatch_setup.md)
* [EventBridge Dead-Letter Queue Setup](./reference/eventbridge_dlq_setup.md)
* [Cost Review & Teardown Checklist](./cost_teardown.md)

## Architecture & Project Planning

Use these docs to understand system structure, data flow, project goals, and tool choices.

* [Project Overview](./project_overview.md)
* [Project Plan](./Project_plan.md)
* [Refined Architecture Diagram](./refined_architecture_diagram.md)
* [Additional Data Source](./additional_data_source.md)
* [Tools & Prior Coverage](./tools_and_prior_coverage.md)
* [Python Practicum Objectives (PDF)](./Python%20Practicum%20Objectives.pdf)

## Reference & Contracts

Use these docs for schemas, data dictionaries, LLM contracts, SQL scripts, and API field references.

* [Gold Data Dictionary](./gold_data_dictionary.md)
* [LLM Enrichment Contract](./LLM_enrichment_contract.md)
* [Database Schema (SQL)](./reference/schema.sql)
* [Pipeline Orchestration Planner](./reference/pipeline_orchestration_planner.md)
* [Purge Old Data Guide](./reference/purge_old_data.md)
* [Purge Old Data Script (SQL)](./reference/purge_old_data.sql)
* [OpenWeather API Overview](./reference/openweather_api_overview.md)
* [OpenWeather Environmental API Fields Reference](./reference/openweather_environmental_api_fields_reference.md)


## Collaboration

Use these docs when onboarding to the repo, learning the workflow, reviewing pull requests, or reading team agreements.

* [Team Working Agreement](./team_working_agreement.md)
* [GitHub Feature Branch & PR Guide](./collaboration/github_feature_branch_pr_guide.md)
* [PR Review Best Practices](./collaboration/pr_review_best_practices.md)
* [What Is a Data Pipeline?](./collaboration/what_is_a_data_pipeline.md)
* [Postman Installation & Usage Guide (PDF)](./collaboration/Postman%20Installation%20%26%20Usage%20Guide.pdf)


## Milestones

Student-led deliverables and milestones setup for a 6-week course:

- [Sprint 0](./milestones/6_week/sprint0.md)
- [Sprint 1](./milestones/6_week/sprint1.md)
- [Sprint 2](./milestones/6_week/sprint2.md)
- [Sprint 3](./milestones/6_week/sprint3.md)
- [Sprint 4](./milestones/6_week/sprint4.md)
- [Sprint 5](./milestones/6_week/sprint5.md)
- [Sprint 6](./milestones/6_week/sprint6.md)

Student-led deliverables and milestones setup for a 10-week course:

- [Sprint 1](./milestones/10_week/sprint1.md)
- [Sprint 2](./milestones/10_week/sprint2.md)
- [Sprint 3](./milestones/10_week/sprint3.md)
- [Sprint 4](./milestones/10_week/sprint4.md)
- [Sprint 5](./milestones/10_week/sprint5.md)