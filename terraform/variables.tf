variable "name" {
  description = "Name prefix for every resource."
  type        = string
  default     = "gitops-dashboard"
}

variable "region" {
  description = "AWS region."
  type        = string
  default     = "us-west-2"
}

variable "kubernetes_version" {
  description = "EKS control plane version."
  type        = string
  default     = "1.31"
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC."
  type        = string
  default     = "10.20.0.0/16"
}

variable "node_instance_types" {
  description = "Instance types for the managed node group."
  type        = list(string)
  default     = ["t3.medium"]
}

variable "node_desired_size" {
  description = "Desired number of worker nodes."
  type        = number
  default     = 2
}

variable "github_repository" {
  description = "GitHub repository allowed to push images, as owner/name."
  type        = string
  default     = "FrancescoCheema/Real-time-Gitops-Dashboard"
}

variable "create_github_oidc_provider" {
  description = "Set false if the account already has the GitHub Actions OIDC provider."
  type        = bool
  default     = true
}

variable "gitops_repo_url" {
  description = "Git repository ArgoCD watches."
  type        = string
  default     = "https://github.com/FrancescoCheema/Real-time-Gitops-Dashboard.git"
}

variable "gitops_revision" {
  description = "Branch or tag ArgoCD tracks."
  type        = string
  default     = "main"
}
