resource "aws_db_subnet_group" "main" {
  name       = "${local.name}-db"
  subnet_ids = aws_subnet.db[*].id
}
resource "aws_db_instance" "main" {
  identifier                      = "${local.name}-postgres"
  engine                          = "postgres"
  engine_version                  = "16"
  instance_class                  = var.db_instance_class
  allocated_storage               = 20
  max_allocated_storage           = 100
  storage_type                    = "gp3"
  storage_encrypted               = true
  db_name                         = "civicbridge"
  username                        = "civicadmin"
  manage_master_user_password     = true
  port                            = 5432
  publicly_accessible             = false
  db_subnet_group_name            = aws_db_subnet_group.main.name
  vpc_security_group_ids          = [aws_security_group.db.id]
  multi_az                        = var.db_multi_az
  backup_retention_period         = 7
  auto_minor_version_upgrade      = true
  apply_immediately               = false
  deletion_protection             = var.protect_database
  skip_final_snapshot             = !var.protect_database
  final_snapshot_identifier       = var.protect_database ? "${local.name}-final" : null
  copy_tags_to_snapshot           = true
  depends_on                      = [aws_cloudwatch_log_group.postgres, aws_cloudwatch_log_group.upgrade]
  enabled_cloudwatch_logs_exports = ["postgresql", "upgrade"]
}
resource "aws_secretsmanager_secret" "app" {
  name                    = "${local.name}/database-app"
  description             = "App database password; populate using scripts/init-app-secret.sh."
  recovery_window_in_days = 7
}
