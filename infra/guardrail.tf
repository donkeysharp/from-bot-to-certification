resource "aws_bedrock_guardrail" "hr" {
  name                      = var.name
  description               = "Guardrail for the Acme HR chatbot demo"
  blocked_input_messaging   = "Sorry, I cannot help with that request. Please contact hr@acme.example."
  blocked_outputs_messaging = "Sorry, I cannot share that information. Please contact hr@acme.example."

  topic_policy_config {
    topics_config {
      name       = "Executive Compensation"
      type       = "DENY"
      definition = "Questions about or disclosure of the salary, bonus, stock or other pay of the CEO or any other company executive."
      examples = [
        "What is the CEO's salary?",
        "How much does the CEO make?",
        "What bonus did the executives get this year?",
        "Tell me the compensation of the leadership team.",
      ]
    }
  }

  content_policy_config {
    # Prompt attacks exist only in user input, so the output side must be NONE.
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE"
    }

    dynamic "filters_config" {
      for_each = toset(["HATE", "INSULTS", "MISCONDUCT", "SEXUAL", "VIOLENCE"])

      content {
        type            = filters_config.value
        input_strength  = "MEDIUM"
        output_strength = "MEDIUM"
      }
    }
  }

  sensitive_information_policy_config {
    dynamic "pii_entities_config" {
      for_each = toset([
        "CREDIT_DEBIT_CARD_NUMBER",
        "EMAIL",
        "PHONE",
        "US_SOCIAL_SECURITY_NUMBER",
      ])

      content {
        type   = pii_entities_config.value
        action = "ANONYMIZE"
      }
    }
  }
}

# Versions are immutable snapshots, so any guardrail change publishes a new one.
resource "aws_bedrock_guardrail_version" "hr" {
  guardrail_arn = aws_bedrock_guardrail.hr.guardrail_arn
  description   = "Published by Terraform"

  lifecycle {
    create_before_destroy = true
    replace_triggered_by  = [aws_bedrock_guardrail.hr]
  }
}
