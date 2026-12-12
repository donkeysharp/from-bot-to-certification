# Role that Bedrock uses to read documents and write vectors

data "aws_iam_policy_document" "kb_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["bedrock.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:bedrock:${var.region}:${local.account_id}:knowledge-base/*"]
    }
  }
}

data "aws_iam_policy_document" "kb" {
  statement {
    sid       = "ListDocuments"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.docs.arn]
  }

  statement {
    sid       = "ReadDocuments"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.docs.arn}/*"]
  }

  statement {
    sid       = "CreateEmbeddings"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.embedding_model_arn]
  }

  statement {
    sid = "UseVectorIndex"
    actions = [
      "s3vectors:DeleteVectors",
      "s3vectors:GetIndex",
      "s3vectors:GetVectors",
      "s3vectors:PutVectors",
      "s3vectors:QueryVectors",
    ]
    resources = [aws_s3vectors_index.kb.index_arn]
  }
}

resource "aws_iam_role" "kb" {
  name               = "${var.name}-kb"
  assume_role_policy = data.aws_iam_policy_document.kb_trust.json
}

resource "aws_iam_role_policy" "kb" {
  name   = "knowledge-base"
  role   = aws_iam_role.kb.id
  policy = data.aws_iam_policy_document.kb.json
}

# New IAM permissions take a few seconds to reach Bedrock.
resource "time_sleep" "kb_role" {
  create_duration = "20s"
  depends_on      = [aws_iam_role_policy.kb]
}

# Least-privilege policy for the app. Created here, attached by you.

data "aws_iam_policy_document" "app" {
  statement {
    sid     = "InvokeChatModels"
    actions = ["bedrock:InvokeModel"]
    resources = [
      "arn:aws:bedrock:${var.region}::foundation-model/${var.chat_model_id}",
      "arn:aws:bedrock:${var.region}:${local.account_id}:inference-profile/us.${var.backup_model_id}",
      # The US inference profile can route to any of these regions.
      "arn:aws:bedrock:us-east-1::foundation-model/${var.backup_model_id}",
      "arn:aws:bedrock:us-east-2::foundation-model/${var.backup_model_id}",
      "arn:aws:bedrock:us-west-2::foundation-model/${var.backup_model_id}",
    ]
  }

  statement {
    sid       = "RetrieveFromKnowledgeBase"
    actions   = ["bedrock:Retrieve"]
    resources = [aws_bedrockagent_knowledge_base.hr.arn]
  }

  statement {
    sid       = "ApplyGuardrail"
    actions   = ["bedrock:ApplyGuardrail"]
    resources = [aws_bedrock_guardrail.hr.guardrail_arn]
  }
}

resource "aws_iam_policy" "app" {
  name        = "${var.name}-app"
  description = "What the HR demo app needs at runtime"
  policy      = data.aws_iam_policy_document.app.json
}
