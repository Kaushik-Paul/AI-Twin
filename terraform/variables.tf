variable "project_name" {
  description = "Name prefix for all resources"
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9-]+$", var.project_name))
    error_message = "Project name must contain only lowercase letters, numbers, and hyphens."
  }
}

variable "environment" {
  description = "Environment name (dev, test, prod)"
  type        = string
  validation {
    condition     = contains(["dev", "test", "prod"], var.environment)
    error_message = "Environment must be one of: dev, test, prod."
  }
}

variable "bedrock_model_id" {
  description = "Bedrock model ID"
  type        = string
  default     = "amazon.nova-micro-v1:0"
}

variable "lambda_timeout" {
  description = "Lambda function timeout in seconds"
  type        = number
  default     = 60
}

variable "api_throttle_burst_limit" {
  description = "API Gateway throttle burst limit"
  type        = number
  default     = 10
}

variable "api_throttle_rate_limit" {
  description = "API Gateway throttle rate limit"
  type        = number
  default     = 5
}

variable "use_custom_domain" {
  description = "Attach a custom domain to CloudFront"
  type        = bool
  default     = false
}

variable "root_domain" {
  description = "Apex domain name, e.g. mydomain.com"
  type        = string
  default     = ""
}

variable "base_url" {
  description = "OpenAI-compatible base URL for the chat model"
  type        = string
}

variable "api_key" {
  description = "API key for the chat model endpoint"
  type        = string
  sensitive   = true
}

variable "model" {
  description = "Chat model ID"
  type        = string
}

variable "evaluator_base_url" {
  description = "OpenAI-compatible base URL for the evaluator model"
  type        = string
}

variable "evaluator_api_key" {
  description = "API key for the evaluator model endpoint"
  type        = string
  sensitive   = true
}

variable "evaluator_model" {
  description = "Evaluator model ID"
  type        = string
}

variable "mailjet_api_key" {
  description = "Mailjet API key"
  type        = string
}

variable "mailjet_api_secret" {
  description = "Mailjet API secret"
  type        = string
}

variable "mailjet_from_email" {
  description = "Mailjet from email address that will be send"
  type        = string
}

variable "mailjet_to_email" {
  description = "Mailjet to email address that will be send"
  type        = string
}

variable "chat_endpoint_api_key" {
  description = "API key for chat endpoint, passed to Lambda for validation"
  type        = string
}

variable "check_chat_api_key" {
  description = "When true, Lambda will validate incoming chat requests against the chat API key"
  type        = bool
  default     = false
}
