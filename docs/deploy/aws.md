# Deploying to AWS (target, not built yet)

Nothing in this repository creates AWS resources yet. This is the shape the code is built to fit; Terraform for it arrives in Phase 3 of the roadmap.

**Region:** eu-west-2 (London), the closest to the owner in Liverpool. Reminder times are stored as UTC instants, so the region does not change when a reminder fires.

| Need | AWS service | Notes |
|---|---|---|
| Run the containers | ECS on Fargate | One ECS service per folder in `services/`; images in ECR tagged with the commit SHA |
| Migrations | One-off ECS task | Runs `python -m gateway.migrate` from the gateway image before a deploy |
| Database | RDS for PostgreSQL 18 | Smallest instance; same schema-per-module layout as local (ADR 0002) |
| Images on journal entries | S3, private bucket | Needs an S3 version of `ImageFiles` in `libs/journal`: a Fargate task's own disk is lost with it |
| HTTPS for the gateway | Application Load Balancer + ACM certificate | Only the gateway is public; the scheduler takes no inbound traffic |
| Signing in | `APP_ADDRESS` set to the https address | Uvicorn needs `--forwarded-allow-ips` set to the load balancer's addresses; without it everyone shares one limit on attempts to sign in |
| Health | `/healthz` (process up) and `/readyz` (database reachable) | ALB target group uses `/readyz` |
| Secrets | Secrets Manager | `GOOGLE_CLIENT_SECRET` and the passwords of the database's users (ADR 0016), injected as environment variables |
| CI to AWS | GitHub OIDC role | No long-lived AWS keys stored in GitHub |
| Events (later) | SNS topic per event type, one SQS queue per consumer | Replaces the scheduler's log publisher (ADR 0003) |
| Spend guard | AWS Budgets | Email when the monthly forecast passes the cap |

## Cost

Approximate, from memory; check the [AWS pricing calculator](https://calculator.aws/) before creating anything. The always-on pieces dominate at personal scale: an ALB, the smallest RDS instance and two small Fargate tasks come to roughly $40–60 a month. A NAT gateway would add about $35, so tasks run in public subnets with security groups that allow no inbound traffic except the ALB to the gateway, or reach AWS services through VPC endpoints.

## Deferred

Terraform and remote state, a staging environment, the deploy job in CI, OpenTelemetry tracing, and the queue.
