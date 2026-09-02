"""Delete everything deploy_agentcore.py created, in reverse order.

Runtime-only architecture (matches deploy_agentcore.py): there is no Gateway and there
are no tool Lambdas — the three tools live inside the agent. Cleanup therefore removes:
the AgentCore Runtime, the execution IAM role, the DynamoDB table, and the ECR repo +
CodeBuild project the starter toolkit created, plus local state files.

Idempotent: silently skips resources that are already gone.
"""

from __future__ import annotations

import os
import pathlib

import boto3
from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()

REGION = os.environ.get("AWS_REGION", "us-east-1")

FLIGHT_BOOKINGS_TABLE = "FlightBookings"
AGENTCORE_ROLE_NAME = "travel-agent-agentcore-execution-role"
RUNTIME_NAME = "TravelAgentRuntime"

HERE = pathlib.Path(__file__).resolve().parent

session = boto3.session.Session(region_name=REGION)
account_id = session.client("sts").get_caller_identity()["Account"]

iam = session.client("iam")
dynamodb = session.client("dynamodb")
agentcore_ctrl = session.client("bedrock-agentcore-control")
ecr = session.client("ecr")
codebuild = session.client("codebuild")


def _swallow_missing(fn, code="ResourceNotFoundException"):
    try:
        return fn()
    except ClientError as e:
        if e.response["Error"]["Code"] in (code, "NoSuchEntity", "404"):
            return None
        raise


print(f"→ Cleaning up in {REGION} for account {account_id}")

# 1. Delete AgentCore Runtime(s) by name
runtimes = agentcore_ctrl.list_agent_runtimes().get("items", [])
for rt in runtimes:
    if rt.get("agentRuntimeName") == RUNTIME_NAME or rt.get("name") == RUNTIME_NAME:
        rid = rt.get("agentRuntimeId") or rt.get("id")
        _swallow_missing(lambda: agentcore_ctrl.delete_agent_runtime(agentRuntimeId=rid))
        print(f"  ✓ Deleted runtime {RUNTIME_NAME}")
        break
else:
    print(f"  · No runtime named {RUNTIME_NAME}")

# 2. Delete the AgentCore execution IAM role (inline + attached policies first)
try:
    for p in iam.list_attached_role_policies(RoleName=AGENTCORE_ROLE_NAME).get("AttachedPolicies", []):
        iam.detach_role_policy(RoleName=AGENTCORE_ROLE_NAME, PolicyArn=p["PolicyArn"])
    for p in iam.list_role_policies(RoleName=AGENTCORE_ROLE_NAME).get("PolicyNames", []):
        iam.delete_role_policy(RoleName=AGENTCORE_ROLE_NAME, PolicyName=p)
    iam.delete_role(RoleName=AGENTCORE_ROLE_NAME)
    print(f"  ✓ Deleted role {AGENTCORE_ROLE_NAME}")
except ClientError as e:
    if e.response["Error"]["Code"] == "NoSuchEntity":
        print(f"  · No role {AGENTCORE_ROLE_NAME}")
    else:
        raise

# 3. Delete DynamoDB table
try:
    dynamodb.delete_table(TableName=FLIGHT_BOOKINGS_TABLE)
    print(f"  ✓ Deleted table {FLIGHT_BOOKINGS_TABLE}")
except ClientError as e:
    if e.response["Error"]["Code"] == "ResourceNotFoundException":
        print(f"  · No table {FLIGHT_BOOKINGS_TABLE}")
    else:
        raise

# 4. Delete ECR repo + CodeBuild project the starter toolkit created
ecr_repo = f"bedrock-agentcore-{RUNTIME_NAME.lower()}"
try:
    ecr.delete_repository(repositoryName=ecr_repo, force=True)
    print(f"  ✓ Deleted ECR repo {ecr_repo}")
except ClientError as e:
    if e.response["Error"]["Code"] != "RepositoryNotFoundException":
        raise
    print(f"  · No ECR repo {ecr_repo}")

codebuild_project = f"bedrock-agentcore-{RUNTIME_NAME.lower()}-builder"
try:
    codebuild.delete_project(name=codebuild_project)
    print(f"  ✓ Deleted CodeBuild project {codebuild_project}")
except ClientError as e:
    if e.response["Error"]["Code"] != "ResourceNotFoundException":
        raise
    print(f"  · No CodeBuild project {codebuild_project}")

# 5. Delete local .bedrock_agentcore*.yaml state files
for f in HERE.glob(".bedrock_agentcore*.yaml"):
    f.unlink()
    print(f"  ✓ Removed local file {f.name}")

print("Cleanup complete.")
