# Observability is an isolated, private compute tier using the existing app subnet.
# No public IP or inbound rules: administrative UIs use SSM Session Manager.
variable "monitoring_instance_type" {
  description = "x86_64 EC2 for the five open-source monitoring tools; t3.medium is recommended."
  type        = string
  default     = "t3.medium"
}
locals {
  monitoring_files = merge(
    { for f in fileset("${path.module}/../monitoring", "**") : f => "${path.module}/../monitoring/${f}" if !strcontains(f, "__pycache__") && !endswith(f, ".pyc") },
    {
      "install-prometheus-tool.sh" = "${path.module}/../deploy/install-prometheus-tool.sh"
      "node-exporter.service"      = "${path.module}/../deploy/node-exporter.service"
    }
  )
  monitoring_revision = sha256(join("\n", [for f in sort(keys(local.monitoring_files)) : "${f}:${filesha256(local.monitoring_files[f])}"]))
  monitoring_prefix   = "observability/${local.monitoring_revision}"
}
resource "aws_security_group" "monitoring" {
  name_prefix = "${local.name}-observe-"
  description = "Private observability; no inbound connections"
  vpc_id      = aws_vpc.main.id
}
resource "aws_vpc_security_group_egress_rule" "monitoring_https" {
  security_group_id = aws_security_group.monitoring.id
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
  description       = "AWS APIs, SSM, signed RPM and release downloads, HTTPS health probe"
}
resource "aws_vpc_security_group_egress_rule" "monitoring_exporters" {
  security_group_id            = aws_security_group.monitoring.id
  referenced_security_group_id = aws_security_group.app.id
  from_port                    = 9100
  to_port                      = 9101
  ip_protocol                  = "tcp"
}
resource "aws_vpc_security_group_ingress_rule" "app_exporters" {
  security_group_id            = aws_security_group.app.id
  referenced_security_group_id = aws_security_group.monitoring.id
  from_port                    = 9100
  to_port                      = 9101
  ip_protocol                  = "tcp"
  description                  = "Node Exporter and private Flask metrics listener"
}
# Blackbox probes the real public URL through the existing NAT. Allow only its
# Elastic IP in addition to the operator-supplied approved CIDRs.
resource "aws_vpc_security_group_ingress_rule" "alb_monitoring_probe" {
  security_group_id = aws_security_group.alb.id
  cidr_ipv4         = "${aws_eip.nat.public_ip}/32"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
  description       = "CivicBridge Blackbox HTTPS probe from NAT public address"
}
resource "aws_s3_object" "monitoring" {
  for_each               = local.monitoring_files
  bucket                 = aws_s3_bucket.releases.id
  key                    = "${local.monitoring_prefix}/${each.key}"
  source                 = each.value
  source_hash            = filemd5(each.value)
  server_side_encryption = "AES256"
  depends_on             = [aws_s3_bucket_versioning.releases, aws_s3_bucket_server_side_encryption_configuration.releases]
}
resource "aws_iam_role" "monitoring" {
  name = "${local.name}-observability"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}
resource "aws_iam_role_policy_attachment" "monitoring_ssm" {
  role       = aws_iam_role.monitoring.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
resource "aws_iam_role_policy" "monitoring" {
  name = "monitoring-discovery-and-alerts"
  role = aws_iam_role.monitoring.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Action    = ["ec2:DescribeInstances", "ec2:DescribeAvailabilityZones"]
        Resource  = "*"
        Condition = { StringEquals = { "aws:RequestedRegion" = var.aws_region } }
      },
      { Effect = "Allow", Action = ["sns:Publish"], Resource = aws_sns_topic.alerts.arn },
      {
        Effect    = "Allow"
        Action    = ["s3:ListBucket"]
        Resource  = aws_s3_bucket.releases.arn
        Condition = { StringLike = { "s3:prefix" = ["observability/*"] } }
      },
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.releases.arn}/observability/*" }
    ]
  })
}
resource "aws_iam_instance_profile" "monitoring" {
  name = "${local.name}-observability"
  role = aws_iam_role.monitoring.name
}
resource "aws_instance" "monitoring" {
  ami                         = data.aws_ssm_parameter.al2023.value
  instance_type               = var.monitoring_instance_type
  subnet_id                   = aws_subnet.app[0].id
  associate_public_ip_address = false
  vpc_security_group_ids      = [aws_security_group.monitoring.id]
  iam_instance_profile        = aws_iam_instance_profile.monitoring.name
  user_data_replace_on_change = true
  user_data = templatefile("${path.module}/monitoring-user-data.sh.tftpl", {
    region    = var.aws_region
    bucket    = aws_s3_bucket.releases.bucket
    prefix    = local.monitoring_prefix
    project   = local.name
    vpc_id    = aws_vpc.main.id
    asg_name  = aws_autoscaling_group.app.name
    website   = local.app_origin
    sns_topic = aws_sns_topic.alerts.arn
  })
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 25
    encrypted             = true
    delete_on_termination = true
  }
  tags = { Name = "${local.name}-observability", Role = "monitoring" }
  depends_on = [
    aws_s3_object.monitoring,
    aws_iam_role_policy.monitoring,
    aws_iam_role_policy_attachment.monitoring_ssm,
    aws_route.app,
    aws_route_table_association.app,
    aws_vpc_endpoint.s3,
    aws_vpc_security_group_egress_rule.monitoring_https,
    aws_vpc_security_group_egress_rule.monitoring_exporters,
    aws_vpc_security_group_ingress_rule.app_exporters,
    aws_vpc_security_group_ingress_rule.alb_monitoring_probe
  ]
}
# Independent AWS-native signal if the monitoring EC2 host itself fails.
resource "aws_cloudwatch_metric_alarm" "monitoring_ec2_status" {
  alarm_name          = "${local.name}-monitoring-instance-status"
  alarm_description   = "Monitoring EC2 instance failed EC2 status check; inspect SSM and EC2."
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed"
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 3
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "breaching"
  dimensions          = { InstanceId = aws_instance.monitoring.id }
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
output "monitoring_instance_id" { value = aws_instance.monitoring.id }
output "monitoring_private_ip" { value = aws_instance.monitoring.private_ip }
output "monitoring_grafana_local_url" { value = "http://localhost:3000" }
output "monitoring_config_revision" { value = local.monitoring_revision }
output "monitoring_alert_topic_arn" { value = aws_sns_topic.alerts.arn }
