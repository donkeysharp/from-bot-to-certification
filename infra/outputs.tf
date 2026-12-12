output "env_file" {
  description = "Values for .env"
  value       = <<-EOT
    AWS_PROFILE=${var.aws_profile == null ? "" : var.aws_profile}
    AWS_REGION=${var.region}
    BEDROCK_MODEL_ID=${var.chat_model_id}
    KNOWLEDGE_BASE_ID=${aws_bedrockagent_knowledge_base.hr.id}
    GUARDRAIL_ID=${aws_bedrock_guardrail.hr.guardrail_id}
    GUARDRAIL_VERSION=${aws_bedrock_guardrail_version.hr.version}
  EOT
}

output "knowledge_base_id" {
  value = aws_bedrockagent_knowledge_base.hr.id
}

output "data_source_id" {
  value = aws_bedrockagent_data_source.docs.data_source_id
}

output "start_ingestion_command" {
  description = "Loads the HR document into the Knowledge Base"
  value = join(" ", compact([
    "aws bedrock-agent start-ingestion-job",
    "--region ${var.region}",
    var.aws_profile == null ? "" : "--profile ${var.aws_profile}",
    "--knowledge-base-id ${aws_bedrockagent_knowledge_base.hr.id}",
    "--data-source-id ${aws_bedrockagent_data_source.docs.data_source_id}",
  ]))
}

output "app_policy_arn" {
  description = "Attach this policy to the identity that runs the app"
  value       = aws_iam_policy.app.arn
}
