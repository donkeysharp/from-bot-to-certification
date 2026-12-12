# AWS Setup

Creates the S3 bucket, Knowledge Base, guardrail and IAM policy with Terraform. Run everything from the repository root, using an admin identity.

You need Terraform 1.9 or later and AWS CLI v2.

## 1. Choose your AWS profile

```
export AWS_PROFILE=your-profile
export AWS_REGION=us-east-1
aws sts get-caller-identity
```

Check that the account is the one you expect.

## 2. Activate the chat model

Qwen is a third-party model. The first call starts a subscription that can take up to 15 minutes, and the identity needs the AWS Marketplace permissions `Subscribe`, `Unsubscribe` and `ViewSubscriptions`.

```
aws bedrock-runtime converse \
  --model-id qwen.qwen3-next-80b-a3b \
  --messages '[{"role":"user","content":[{"text":"Say OK"}]}]'
```

If you get `AccessDeniedException`, wait a few minutes and try again. Check the backup model too, because it needs no subscription:

```
aws bedrock-runtime converse \
  --model-id us.amazon.nova-2-lite-v1:0 \
  --messages '[{"role":"user","content":[{"text":"Say OK"}]}]'
```

## 3. Create the resources

```
terraform -chdir=infra init
terraform -chdir=infra plan -var aws_profile=$AWS_PROFILE
terraform -chdir=infra apply -var aws_profile=$AWS_PROFILE
```

Read the plan before you confirm. State is stored locally in `infra/terraform.tfstate`. Keep that file, because `destroy` needs it.

## 4. Load the document

Terraform uploads `sample_docs/acme_hr_policy.md` to S3, but cannot index it. Print the ingestion command, then run what it prints:

```
terraform -chdir=infra output -raw start_ingestion_command
```

Wait until the status is `COMPLETE`:

```
aws bedrock-agent list-ingestion-jobs \
  --knowledge-base-id "$(terraform -chdir=infra output -raw knowledge_base_id)" \
  --data-source-id "$(terraform -chdir=infra output -raw data_source_id)" \
  --query 'ingestionJobSummaries[0].[status,statistics]'
```

Run the ingestion again whenever you change and re-upload the document.

## 5. Configure the app

This overwrites `.env`:

```
terraform -chdir=infra output -raw env_file > .env
```

Start the app as described in the README and click **Preflight**. All four checks should pass.

## 6. Least privilege (optional)

An admin profile works for the demo. To run the app with minimal permissions, attach the policy Terraform created to a separate IAM user or role:

```
terraform -chdir=infra output -raw app_policy_arn
```

It allows only:

| Action | Resource |
| --- | --- |
| `bedrock:InvokeModel` | The main and backup chat models |
| `bedrock:Retrieve` | This Knowledge Base |
| `bedrock:ApplyGuardrail` | This guardrail |

Complete step 2 with the admin identity first, because this policy does not include Marketplace permissions.

## What the guardrail does

| Policy | Setting |
| --- | --- |
| Denied topic | Executive Compensation, blocked in questions and answers |
| Prompt attack | HIGH on input |
| Harmful content | Hate, insults, misconduct, sexual, violence at MEDIUM |
| PII | SSN, email, phone and card numbers are masked |

To tune it, edit `infra/guardrail.tf` and apply again. Each change publishes a new version and removes the old one, so repeat step 5 and restart the app.

If the HR email address shows up as `{EMAIL}` in answers, remove `EMAIL` from the PII list.

## Troubleshooting

| Problem | What to try |
| --- | --- |
| Credentials error | Sign in to AWS again and check `AWS_PROFILE` |
| Model not available | Repeat step 2, or set `BEDROCK_MODEL_ID=us.amazon.nova-2-lite-v1:0` in `.env` |
| Knowledge Base returns nothing | Check that the ingestion job is `COMPLETE` |
| Knowledge Base creation fails on permissions | Run `apply` again. New IAM roles can take a moment to work |

## Clean up

```
terraform -chdir=infra destroy -var aws_profile=$AWS_PROFILE
```
