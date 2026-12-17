"""Delete everything deploy_agentcore.py created, in reverse order.

Runtime-only architecture (matches deploy_agentcore.py): there is no Gateway and there
are no tool Lambdas — the three tools live inside the agent. Cleanup therefore removes:
the AgentCore Runtime, the execution IAM role, the code bucket, the Duffel API-key
credential provider, and the DynamoDB table.

Idempotent: silently skips resources that are already gone.
"""

from __future__ import annotations

import os

import boto3
from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()

REGION = os.environ.get("AWS_REGION", "us-east-1")

FLIGHT_BOOKINGS_TABLE = "FlightBookings"
AGENTCORE_ROLE_NAME = "travel-agent-agentcore-execution-role"
RUNTIME_NAME = "TravelAgentRuntime"
DUFFEL_PROVIDER_NAME = "travel-agent-duffel"

session = boto3.session.Session(region_name=REGION)
account_id = session.client("sts").get_caller_identity()["Account"]
CODE_BUCKET = f"travel-agent-code-{account_id}-{REGION}"

iam = session.client("iam")
dynamodb = session.client("dynamodb")
s3 = session.resource("s3")
agentcore_ctrl = session.client("bedrock-agentcore-control")

print(f"→ Cleaning up in {REGION} for account {account_id}")

# 1. Delete AgentCore Runtime by name
paginator = agentcore_ctrl.get_paginator("list_agent_runtimes")
runtime = next((r for page in paginator.paginate() for r in page["agentRuntimes"]
                if r["agentRuntimeName"] == RUNTIME_NAME), None)
if runtime:
    agentcore_ctrl.delete_agent_runtime(agentRuntimeId=runtime["agentRuntimeId"])
    print(f"  ✓ Deleted runtime {RUNTIME_NAME}")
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

# 3. Delete the code bucket (objects first)
try:
    bucket = s3.Bucket(CODE_BUCKET)
    bucket.objects.all().delete()
    bucket.delete()
    print(f"  ✓ Deleted bucket {CODE_BUCKET}")
except ClientError as e:
    if e.response["Error"]["Code"] == "NoSuchBucket":
        print(f"  · No bucket {CODE_BUCKET}")
    else:
        raise

# 4. Delete the Duffel API-key credential provider (and its managed secret)
try:
    agentcore_ctrl.delete_api_key_credential_provider(name=DUFFEL_PROVIDER_NAME)
    print(f"  ✓ Deleted credential provider {DUFFEL_PROVIDER_NAME}")
except ClientError as e:
    if e.response["Error"]["Code"] == "ResourceNotFoundException":
        print(f"  · No credential provider {DUFFEL_PROVIDER_NAME}")
    else:
        raise

# 5. Delete DynamoDB table
try:
    dynamodb.delete_table(TableName=FLIGHT_BOOKINGS_TABLE)
    print(f"  ✓ Deleted table {FLIGHT_BOOKINGS_TABLE}")
except ClientError as e:
    if e.response["Error"]["Code"] == "ResourceNotFoundException":
        print(f"  · No table {FLIGHT_BOOKINGS_TABLE}")
    else:
        raise

print("Cleanup complete.")
