"""Step-by-step boto3 deployment of the travel agent to AgentCore Runtime.

Runtime-only architecture: the agent's three tools (search_flights, get_weather,
book_flight) live inside the agent code. book_flight writes to DynamoDB.

Steps:
  1. Create DynamoDB table `FlightBookings`
  2. Store the Duffel key in an AgentCore Identity API-key credential provider
  3. Build the code package (ARM64 wheels, Python 3.13) and upload it to a private S3 bucket
  4. Create the AgentCore Runtime execution IAM role (least privilege)
  5. Create (or update) the runtime from the zip: direct-code deploy, no container
  6. Invoke once as a smoke test

Idempotent: safe to re-run — resources already present are reused (the runtime gets the new code).
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import uuid

import boto3
from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()

# --------------------------------------------------------------------------- config

REGION = os.environ.get("AWS_REGION", "us-east-1")
DUFFEL_API_KEY = os.environ.get("DUFFEL_API_KEY")
if not DUFFEL_API_KEY:
    raise SystemExit("DUFFEL_API_KEY is required. Get a free sandbox token at https://app.duffel.com")

MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6")

FLIGHT_BOOKINGS_TABLE = "FlightBookings"
AGENTCORE_ROLE_NAME = "travel-agent-agentcore-execution-role"
RUNTIME_NAME = "TravelAgentRuntime"
DUFFEL_PROVIDER_NAME = "travel-agent-duffel"
CODE_KEY = f"{RUNTIME_NAME}/deployment_package-{int(time.time())}.zip"  # new key per deploy

HERE = pathlib.Path(__file__).resolve().parent

session = boto3.session.Session(region_name=REGION)
account_id = session.client("sts").get_caller_identity()["Account"]
partition = session.get_partition_for_region(REGION)
CODE_BUCKET = f"travel-agent-code-{account_id}-{REGION}"

iam_client = session.client("iam")
dynamodb_client = session.client("dynamodb")
s3_client = session.client("s3")
agentcore_ctrl = session.client("bedrock-agentcore-control")

print(f"→ Region: {REGION}")
print(f"→ Account: {account_id}")
print(f"→ Model: {MODEL_ID}")
print()

# --------------------------------------------------------------------------- 1. DynamoDB

print("Step 1: DynamoDB table")
try:
    dynamodb_client.create_table(
        TableName=FLIGHT_BOOKINGS_TABLE,
        KeySchema=[{"AttributeName": "booking_reference", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "booking_reference", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
    print(f"  ✓ Created {FLIGHT_BOOKINGS_TABLE}")
    dynamodb_client.get_waiter("table_exists").wait(TableName=FLIGHT_BOOKINGS_TABLE)
except ClientError as e:
    if e.response["Error"]["Code"] == "ResourceInUseException":
        print(f"  ✓ {FLIGHT_BOOKINGS_TABLE} already exists (reusing)")
    else:
        raise
print()

# --------------------------------------------------------------------------- 2. Duffel key in AgentCore Identity

print("Step 2: Duffel API key in AgentCore Identity")
try:
    agentcore_ctrl.get_api_key_credential_provider(name=DUFFEL_PROVIDER_NAME)
    provider = agentcore_ctrl.update_api_key_credential_provider(
        name=DUFFEL_PROVIDER_NAME, apiKey=DUFFEL_API_KEY)
    print(f"  ✓ {DUFFEL_PROVIDER_NAME} already exists (key updated)")
except ClientError as e:
    if e.response["Error"]["Code"] != "ResourceNotFoundException":
        raise
    provider = agentcore_ctrl.create_api_key_credential_provider(
        name=DUFFEL_PROVIDER_NAME, apiKey=DUFFEL_API_KEY)
    print(f"  ✓ Created {DUFFEL_PROVIDER_NAME}")
duffel_secret_arn = provider["apiKeySecretArn"]["secretArn"]
print()

# --------------------------------------------------------------------------- 3. Code package

print("Step 3: Code package (ARM64, Python 3.13) → S3")
try:
    s3_client.head_bucket(Bucket=CODE_BUCKET, ExpectedBucketOwner=account_id)
    print(f"  ✓ Bucket {CODE_BUCKET} already exists (reusing)")
except ClientError as e:
    if e.response["Error"]["Code"] != "404":
        raise
    create_args = {"Bucket": CODE_BUCKET}
    if REGION != "us-east-1":
        create_args["CreateBucketConfiguration"] = {"LocationConstraint": REGION}
    s3_client.create_bucket(**create_args)
    s3_client.put_public_access_block(Bucket=CODE_BUCKET, PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True,
        "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
    s3_client.put_bucket_policy(Bucket=CODE_BUCKET, Policy=json.dumps({
        "Version": "2012-10-17",
        "Statement": [{
            "Sid": "DenyInsecureTransport", "Effect": "Deny", "Principal": "*", "Action": "s3:*",
            "Resource": [f"arn:{partition}:s3:::{CODE_BUCKET}", f"arn:{partition}:s3:::{CODE_BUCKET}/*"],
            "Condition": {"Bool": {"aws:SecureTransport": "false"}},
        }],
    }))
    print(f"  ✓ Created private, TLS-only bucket {CODE_BUCKET}")

with tempfile.TemporaryDirectory() as tmp:
    build_dir = pathlib.Path(tmp) / "package"
    subprocess.run(
        ["uv", "pip", "install", "--quiet",
         "--python-platform", "aarch64-manylinux2014", "--python-version", "3.13",
         "--only-binary=:all:", "--target", str(build_dir),
         "-r", str(HERE / "agent_requirements.txt")],
        check=True)
    shutil.copy(HERE / "travel_agent.py", build_dir)
    zip_path = shutil.make_archive(str(pathlib.Path(tmp) / "deployment_package"), "zip", build_dir)
    s3_client.upload_file(zip_path, CODE_BUCKET, CODE_KEY)
print(f"  ✓ Uploaded s3://{CODE_BUCKET}/{CODE_KEY}")
print()

# --------------------------------------------------------------------------- 4. IAM role

print("Step 4: AgentCore execution role")
arn_prefix = f"arn:{partition}:bedrock-agentcore:{REGION}:{account_id}"
log_group_arn = f"arn:{partition}:logs:{REGION}:{account_id}:log-group:/aws/bedrock-agentcore/runtimes"
workload_identity_arns = [
    f"{arn_prefix}:workload-identity-directory/default",
    f"{arn_prefix}:workload-identity-directory/default/workload-identity/{RUNTIME_NAME}-*",
]
model_prefix, _, base_model = MODEL_ID.partition(".")
if model_prefix in {"global", "us", "us-gov", "eu", "apac", "jp", "au", "ca"}:
    model_arns = [
        f"arn:{partition}:bedrock:{REGION}:{account_id}:inference-profile/{MODEL_ID}",
        f"arn:{partition}:bedrock:*::foundation-model/{base_model}",
        f"arn:{partition}:bedrock:::foundation-model/{base_model}",
    ]
else:
    model_arns = [f"arn:{partition}:bedrock:{REGION}::foundation-model/{MODEL_ID}"]

try:
    agentcore_role_arn = iam_client.get_role(RoleName=AGENTCORE_ROLE_NAME)["Role"]["Arn"]
    print(f"  ✓ {AGENTCORE_ROLE_NAME} already exists (reusing)")
except ClientError as e:
    if e.response["Error"]["Code"] != "NoSuchEntity":
        raise
    agentcore_role_arn = iam_client.create_role(
        RoleName=AGENTCORE_ROLE_NAME,
        Description="Execution role for the travel-agent AgentCore Runtime",
        AssumeRolePolicyDocument=json.dumps({
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
                "Action": "sts:AssumeRole",
                "Condition": {
                    "StringEquals": {"aws:SourceAccount": account_id},
                    "ArnLike": {"aws:SourceArn": f"{arn_prefix}:*"},
                },
            }],
        }),
    )["Role"]["Arn"]
    print(f"  ✓ Created {AGENTCORE_ROLE_NAME}")

iam_client.put_role_policy(
    RoleName=AGENTCORE_ROLE_NAME,
    PolicyName="AgentCoreRuntimeAccess",
    PolicyDocument=json.dumps({
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow",
             "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
             "Resource": model_arns},
            # book_flight only writes one item per booking.
            {"Effect": "Allow",
             "Action": ["dynamodb:PutItem"],
             "Resource": f"arn:{partition}:dynamodb:{REGION}:{account_id}:table/{FLIGHT_BOOKINGS_TABLE}"},
            {"Effect": "Allow",
             "Action": ["s3:GetObject"],
             "Resource": f"arn:{partition}:s3:::{CODE_BUCKET}/{RUNTIME_NAME}/*"},
            {"Effect": "Allow",
             "Action": ["bedrock-agentcore:GetWorkloadAccessToken",
                        "bedrock-agentcore:GetWorkloadAccessTokenForJWT",
                        "bedrock-agentcore:GetWorkloadAccessTokenForUserId"],
             "Resource": workload_identity_arns},
            # search_flights reads the Duffel key through AgentCore Identity, nothing else.
            {"Effect": "Allow",
             "Action": ["bedrock-agentcore:GetResourceApiKey"],
             "Resource": workload_identity_arns + [
                 f"{arn_prefix}:token-vault/default",
                 f"{arn_prefix}:token-vault/default/apikeycredentialprovider/{DUFFEL_PROVIDER_NAME}",
             ]},
            {"Effect": "Allow",
             "Action": ["secretsmanager:GetSecretValue"],
             "Resource": duffel_secret_arn},
            {"Effect": "Allow",
             "Action": ["logs:DescribeLogStreams", "logs:CreateLogGroup"],
             "Resource": f"{log_group_arn}/*"},
            {"Effect": "Allow",
             "Action": ["logs:DescribeLogGroups"],
             "Resource": f"arn:{partition}:logs:{REGION}:{account_id}:log-group:*"},
            {"Effect": "Allow",
             "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
             "Resource": f"{log_group_arn}/*:log-stream:*"},
            # X-Ray has no resource-level permissions; traces from ADOT land in X-Ray + CloudWatch.
            {"Effect": "Allow",
             "Action": ["xray:PutTraceSegments", "xray:PutTelemetryRecords",
                        "xray:GetSamplingRules", "xray:GetSamplingTargets"],
             "Resource": "*"},
            {"Effect": "Allow",
             "Action": "cloudwatch:PutMetricData",
             "Resource": "*",
             "Condition": {"StringEquals": {"cloudwatch:namespace": "bedrock-agentcore"}}},
        ],
    }))

print("  → Waiting 10s for IAM role propagation")
time.sleep(10)
print()

# --------------------------------------------------------------------------- 5. Runtime (direct code)

print("Step 5: AgentCore Runtime (direct-code zip, PYTHON_3_13)")
runtime_args = {
    "agentRuntimeArtifact": {"codeConfiguration": {
        "code": {"s3": {"bucket": CODE_BUCKET, "prefix": CODE_KEY}},
        "runtime": "PYTHON_3_13",
        "entryPoint": ["opentelemetry-instrument", "travel_agent.py"],
    }},
    "roleArn": agentcore_role_arn,
    "networkConfiguration": {"networkMode": "PUBLIC"},
    "environmentVariables": {
        "BEDROCK_MODEL_ID": MODEL_ID,
        "FLIGHT_BOOKINGS_TABLE": FLIGHT_BOOKINGS_TABLE,
        "DUFFEL_CREDENTIAL_PROVIDER": DUFFEL_PROVIDER_NAME,
    },
}
paginator = agentcore_ctrl.get_paginator("list_agent_runtimes")
existing = next((r for page in paginator.paginate() for r in page["agentRuntimes"]
                 if r["agentRuntimeName"] == RUNTIME_NAME), None)
if existing:
    runtime_id = agentcore_ctrl.update_agent_runtime(
        agentRuntimeId=existing["agentRuntimeId"], **runtime_args)["agentRuntimeId"]
    print(f"  ✓ {RUNTIME_NAME} already exists (updated with the new code)")
else:
    runtime_id = agentcore_ctrl.create_agent_runtime(
        agentRuntimeName=RUNTIME_NAME, description="Travel agent: Strands + in-runtime tools + DynamoDB",
        **runtime_args)["agentRuntimeId"]
    print(f"  ✓ Created {RUNTIME_NAME}")

while True:
    runtime = agentcore_ctrl.get_agent_runtime(agentRuntimeId=runtime_id)
    if runtime["status"] == "READY":
        break
    if runtime["status"].endswith("FAILED"):
        raise SystemExit(f"Runtime {runtime['status']}: {runtime.get('failureReason')}")
    print(f"  → {runtime['status']}...")
    time.sleep(10)
agent_runtime_arn = runtime["agentRuntimeArn"]
print(f"  ✓ Runtime ready: {agent_runtime_arn}")
print()

# --------------------------------------------------------------------------- 6. Smoke test

print("Step 6: Smoke-test invocation")
agentcore_rt = session.client("bedrock-agentcore")
response = agentcore_rt.invoke_agent_runtime(
    agentRuntimeArn=agent_runtime_arn,
    runtimeSessionId=f"smoke-test-{uuid.uuid4()}",
    runtimeUserId="demo-user",
    payload=json.dumps({"prompt": "What tools do you have available?"}).encode("utf-8"),
)
body = response["response"].read().decode("utf-8")
print(f"  agent responded: {body[:500]}")
print()

print("Deploy complete.")
print(f"→ Agent Runtime ARN: {agent_runtime_arn}")
print(f"→ Bookings table:    {FLIGHT_BOOKINGS_TABLE}")
print()
print("Now open CloudWatch → GenAI Observability in the AWS console to see traces, "
      "sessions, and metrics for this agent.")
