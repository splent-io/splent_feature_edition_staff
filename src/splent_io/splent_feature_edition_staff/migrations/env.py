"""Alembic migration environment for splent_feature_edition_staff."""

from splent_io.splent_feature_edition_staff import models  # noqa
from splent_framework.migrations.feature_env import run_feature_migrations

FEATURE_NAME = "splent_feature_edition_staff"
FEATURE_TABLES = set()

run_feature_migrations(FEATURE_NAME, FEATURE_TABLES)
