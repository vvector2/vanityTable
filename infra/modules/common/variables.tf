variable "name" {
  type = string
}

variable "local_callback_urls" {
  description = "Sign-in callback URLs of the local UI client (launch.ps1, end-to-end test). Empty: no local client."
  type        = list(string)
  default     = []
}
