resource "aws_launch_template" "app" {
  name_prefix            = "${local.name}-app-"
  image_id               = data.aws_ssm_parameter.al2023.value
  instance_type          = var.instance_type
  update_default_version = true
  iam_instance_profile { name = aws_iam_instance_profile.app.name }
  vpc_security_group_ids = [aws_security_group.app.id]
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }
  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_size           = 16
      volume_type           = "gp3"
      encrypted             = true
      delete_on_termination = true
    }
  }
  user_data = base64encode(templatefile("${path.module}/user-data.sh.tftpl", {
    region        = var.aws_region
    bucket        = aws_s3_bucket.releases.bucket
    db_host       = aws_db_instance.main.address
    master_secret = aws_db_instance.main.master_user_secret[0].secret_arn
    app_secret    = aws_secretsmanager_secret.app.arn
    app_origin    = local.app_origin
    log_group     = aws_cloudwatch_log_group.app.name
  }))
  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "${local.name}-app" }
  }
  tag_specifications {
    resource_type = "volume"
    tags          = { Name = "${local.name}-app" }
  }
  depends_on = [aws_iam_role_policy.app, aws_iam_role_policy_attachment.ssm, aws_route_table_association.app, aws_route.app]
}
resource "aws_autoscaling_group" "app" {
  name                      = "${local.name}-asg"
  min_size                  = 0
  desired_capacity          = 0
  max_size                  = var.max_app_instances
  vpc_zone_identifier       = aws_subnet.app[*].id
  target_group_arns         = [aws_lb_target_group.app.arn]
  health_check_type         = "ELB"
  health_check_grace_period = 900
  default_instance_warmup   = 180
  launch_template {
    id      = aws_launch_template.app.id
    version = aws_launch_template.app.latest_version
  }
  # The first deployment activates capacity; future deployments/scaling own these fields.
  lifecycle { ignore_changes = [desired_capacity, min_size] }
  tag {
    key                 = "Name"
    value               = "${local.name}-app"
    propagate_at_launch = true
  }
  depends_on = [aws_lb_listener.https, aws_vpc_security_group_ingress_rule.app_alb, aws_vpc_security_group_ingress_rule.db_app, aws_vpc_security_group_egress_rule.app_https, aws_vpc_security_group_egress_rule.app_db]
}
resource "aws_autoscaling_policy" "cpu" {
  name                   = "${local.name}-cpu"
  autoscaling_group_name = aws_autoscaling_group.app.name
  policy_type            = "TargetTrackingScaling"
  target_tracking_configuration {
    predefined_metric_specification { predefined_metric_type = "ASGAverageCPUUtilization" }
    target_value = 55
  }
}
