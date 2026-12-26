"""Runs before all unit tests: fake AWS settings, so that no test can reach a real account."""
import os

os.environ["AWS_ACCESS_KEY_ID"] = "test"
os.environ["AWS_SECRET_ACCESS_KEY"] = "test"
os.environ["AWS_DEFAULT_REGION"] = "eu-central-1"
