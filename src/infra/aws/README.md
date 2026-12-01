# AWS setup (earlier ECS and PostgreSQL skeleton)

> **Not in use.** This describes the earlier plan: the `python/` API on ECS Fargate with RDS PostgreSQL,
> and both frontends on Cloudflare Pages. The deploy workflow now deploys the admin app to EC2 with
> RDS MySQL instead: see `../ec2/README.md`. Kept for reference until the public API is built.

What the earlier deploy workflow expected to exist. Create these once, in a single region (set it as the `AWS_REGION` variable).

## 1. Network and database

- A VPC with two private subnets for the database and two public subnets for the load balancer.
- An RDS PostgreSQL instance (version 16) in the private subnets. Turn on automated backups and deletion protection.
- Store the connection string in AWS Secrets Manager as `natyasutra/database_url`. Format: `postgresql+psycopg://USER:PASSWORD@HOST:5432/DB`.

## 2. Container registry and service

- An ECR repository named `natyasutra-api`.
- An ECS cluster on Fargate, with:
  - a task definition for the API. Image: the ECR image. Port: 8000. Environment: `APP_ENV=production`, `CORS_ORIGINS` set to the Cloudflare Pages domains. Secret: `DATABASE_URL` from Secrets Manager.
  - a service running the task behind an Application Load Balancer, with the health check path `/api/v1/health`.
- A second task definition with the same image and the command overridden to `alembic -c migrations/alembic.ini upgrade head`. The deploy workflow runs this as a one-off task before it updates the service.

## 3. GitHub to AWS access (OIDC, no long-lived keys)

- An IAM OIDC identity provider for `token.actions.githubusercontent.com`.
- An IAM role, for example `natyasutra-github-deploy`, that trusts only this repository's `production` environment. Give it permission to push to ECR, run and describe ECS tasks, and update the service.
- Put the role ARN in the GitHub secret `AWS_DEPLOY_ROLE_ARN`.

The deploy jobs run in the GitHub environment `production`. For a job with an environment, GitHub sets the token's `sub` claim to the environment, not the branch, so a condition on `ref:refs/heads/main` never matches. Use this trust policy (replace `ACCOUNT_ID`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": "repo:sivuu96/Natyasutra:environment:production"
        }
      }
    }
  ]
}
```

To keep `production` limited to `main`, set the environment's deployment branches to `main` in the GitHub repository settings (Environments, production, Deployment branches and tags).

The role's permissions policy needs:

- `ecr:GetAuthorizationToken` on `*`, and `ecr:BatchCheckLayerAvailability`, `ecr:InitiateLayerUpload`, `ecr:UploadLayerPart`, `ecr:CompleteLayerUpload`, `ecr:PutImage`, `ecr:BatchGetImage` on the repository.
- `ecs:DescribeTaskDefinition` and `ecs:RegisterTaskDefinition` on `*`.
- `ecs:RunTask`, `ecs:DescribeTasks`, `ecs:UpdateService` and `ecs:DescribeServices` on the cluster, its services and its task definitions.
- `iam:PassRole` on the task execution role and the task role. Without it, registering the new task definitions fails.

## 4. Cloudflare

- Pages projects for `react/dist` and `html/dist`. Names go in the variables `CF_PAGES_REACT_PROJECT` and `CF_PAGES_HTML_PROJECT`.
- An API token with Pages edit permission, in the secret `CLOUDFLARE_API_TOKEN`. The account ID goes in `CLOUDFLARE_ACCOUNT_ID`.
- A DNS record for the API, for example `api.example.com`, pointing at the load balancer, with the orange-cloud proxy on.

## 5. Variables and secrets

Create them in the GitHub environment `production` (Settings, Environments), or at the repository level.

| Name | Kind | Used by |
|---|---|---|
| `AWS_DEPLOY_ROLE_ARN` | secret | deploy workflow |
| `AWS_REGION` | variable | deploy workflow |
| `ECR_REPOSITORY` | variable | deploy workflow |
| `ECS_CLUSTER`, `ECS_SERVICE`, `ECS_TASK_FAMILY`, `ECS_MIGRATE_TASK_FAMILY` | variables | deploy workflow |
| `ECS_SUBNETS`, `ECS_SECURITY_GROUPS` | variables | migration task |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | secrets | deploy workflow |
| `CF_PAGES_REACT_PROJECT`, `CF_PAGES_HTML_PROJECT` | variables | deploy workflow |
| `VITE_API_BASE` | variable | React build (the public API origin, for example `https://api.example.com`). The deploy fails if it is empty. |
| `API_PUBLIC_URL` | variable | smoke test after the ECS rollout (usually the same origin as `VITE_API_BASE`) |
