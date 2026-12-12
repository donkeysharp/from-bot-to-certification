variable "region" {
  description = "AWS region. The backup model ID in .env.example only works in US regions."
  type        = string
  default     = "us-east-1"
}

variable "aws_profile" {
  description = "AWS CLI profile. Leave unset to use the default credential chain."
  type        = string
  default     = null
}

variable "name" {
  description = "Prefix for all resource names."
  type        = string
  default     = "acme-hr-demo"
}

variable "chat_model_id" {
  description = "Main chat model, invoked in-region."
  type        = string
  default     = "qwen.qwen3-next-80b-a3b"
}

variable "backup_model_id" {
  description = "Backup chat model, invoked through the US inference profile."
  type        = string
  default     = "amazon.nova-2-lite-v1:0"
}
