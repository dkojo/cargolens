output "app_url" {
  description = "Open this in a browser from an allowed IP address."
  value       = "https://${local.site_host}"
}

output "instance_id" {
  value = aws_instance.app.id
}

output "artifacts_bucket" {
  value = aws_s3_bucket.artifacts.id
}

output "ecr_repository_url" {
  value = aws_ecr_repository.api.repository_url
}

output "get_demo_credentials" {
  description = "Command to read the generated demo passwords (encrypted in SSM)."
  value       = "aws ssm get-parameter --region ${var.region} --with-decryption --name ${local.ssm_prefix}/demo_credentials --query Parameter.Value --output text"
}

output "admin_shell" {
  description = "Shell on the host via Session Manager (no SSH). Needs the Session Manager plugin for the AWS CLI."
  value       = "aws ssm start-session --region ${var.region} --target ${aws_instance.app.id}"
}

output "bootstrap_log" {
  value = "aws ssm send-command --region ${var.region} --instance-ids ${aws_instance.app.id} --document-name AWS-RunShellScript --parameters commands='tail -n 40 /var/log/cargolens-bootstrap.log'"
}
