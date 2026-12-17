# boto3 deploy — Travel Agent on Amazon Bedrock AgentCore

Step-by-step deployment using boto3 directly, so you can see every AWS API call being made. Good for learning the internals, workshops, or debugging.

> **Architecture: Runtime-only.** In this path the agent's three tools (`search_flights`, `get_weather`, `book_flight`) live **inside the agent** (`travel_agent.py`), exactly like demos 01–03 — there is no AgentCore Gateway and there are no tool Lambdas. `book_flight` writes to a DynamoDB table. If you want the Gateway + Lambda shape instead, use the [CDK path](../cdk/).

## Prerequisites

- AWS credentials configured (`aws configure`)
- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/) on your `PATH` (the deployer uses it to download ARM64 wheels). No Docker, no container image: the runtime runs a zip on Python 3.13 (direct-code deploy)
- CloudWatch Transaction Search enabled once per account — see [official guide](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-configure.html?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el#observability-configure-builtin)
- IAM permission to invoke `global.anthropic.claude-sonnet-4-6` in Bedrock (or override via `BEDROCK_MODEL_ID`), and `bedrock-agentcore:InvokeAgentRuntimeForUser` for whoever invokes the agent (the invoke passes a user ID so the runtime can read the Duffel key)
- A free [Duffel sandbox token](https://app.duffel.com)
- Resource names are fixed (`FlightBookings`, `TravelAgentRuntime`) and shared with the [CDK path](../cdk/): do not deploy both in the same account and region

## Deploy

```bash
cd 04-agentcore-observability/boto3

# 1. Install deps
uv venv --python 3.13 && source .venv/bin/activate
uv pip install -r requirements.txt

# 2. Configure env (create .env from .env.example)
cp .env.example .env
# then edit .env and set DUFFEL_API_KEY, AWS_REGION

# 3. Run the deployer
uv run python deploy_agentcore.py
```

The script prints each step as it goes:

```
Step 1: DynamoDB table
  ✓ Created FlightBookings
Step 2: Duffel API key in AgentCore Identity
  ✓ Created travel-agent-duffel
Step 3: Code package (ARM64, Python 3.13) → S3
  ✓ Uploaded s3://travel-agent-code-<account-id>-us-east-1/TravelAgentRuntime/deployment_package-<timestamp>.zip
Step 4: AgentCore execution role
  ✓ Created travel-agent-agentcore-execution-role
Step 5: AgentCore Runtime (direct-code zip, PYTHON_3_13)
  ✓ Created TravelAgentRuntime
  ✓ Runtime ready: arn:aws:bedrock-agentcore:us-east-1:<account-id>:runtime/TravelAgentRuntime-abc123
Step 6: Smoke-test invocation
  agent responded: ...
```

Total time: a few minutes. Every step is a plain boto3 call you can read in [`deploy_agentcore.py`](./deploy_agentcore.py): `create_api_key_credential_provider`, `create_bucket` + `upload_file`, `create_role` + `put_role_policy`, `create_agent_runtime` with `codeConfiguration`.

## Where does the Duffel key live?

Not in an environment variable. `deploy_agentcore.py` stores it in an [AgentCore Identity](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/identity.html?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el) API-key credential provider (`travel-agent-duffel`, backed by a Secrets Manager secret). In `travel_agent.py`, `@requires_api_key(provider_name="travel-agent-duffel")` fetches it each time `search_flights` runs. The execution role can read only that provider and its secret, write only `PutItem` on `FlightBookings`, and invoke only the configured model.

AgentCore Identity needs a user ID on each invocation, so pass `--runtime-user-id` (CLI) or `runtimeUserId` (boto3), as `invoke_agent.py` does.

## Invoke your agent

```bash
aws bedrock-agentcore invoke-agent-runtime \
  --agent-runtime-arn "<ARN from deploy output>" \
  --runtime-user-id demo-user \
  --payload "$(echo '{"prompt": "Book a one-way JFK to MIA next Friday for John Doe. Will he need a jacket?"}' | base64)" \
  --region us-east-1 \
  /tmp/response.json

cat /tmp/response.json
```

Or run `uv run python invoke_agent.py --count 5` to create several sessions for CloudWatch.

## Cleanup

```bash
uv run python cleanup.py
```

Deletes runtime → AgentCore execution IAM role → code bucket → Duffel credential provider → DynamoDB table.

If you deployed with an older version of this folder (starter toolkit), also delete the ECR repository `bedrock-agentcore-travelagentruntime` and the CodeBuild project `bedrock-agentcore-travelagentruntime-builder` it created.

If you previously deployed the container version of `TravelAgentRuntime`, run `uv run python cleanup.py` before `deploy_agentcore.py`. `deploy_agentcore.py` updates an existing runtime in place and does not switch it from a container image to a direct-code zip, so the old runtime must be deleted first.

## Idempotency

`deploy_agentcore.py` is safe to re-run. Each step checks whether the resource already exists and reuses it. If the runtime already exists, it is updated with the new code package (and the Duffel key is updated in AgentCore Identity).

## File structure

```
boto3/
├── deploy_agentcore.py           # Runs all deploy steps end-to-end (Runtime-only)
├── cleanup.py                    # Deletes everything deploy created
├── travel_agent.py               # AgentCore Runtime entrypoint (tools live inside the agent)
├── invoke_agent.py               # Standalone invoke helper
├── agent_requirements.txt        # Runtime Python deps (pinned; packed into the zip)
├── requirements.txt              # Local deploy-script deps
└── .env.example
```

---

## Contributing

Contributions are welcome! See [CONTRIBUTING](../../CONTRIBUTING.md) for more information.

---

## Security

If you discover a potential security issue in this project, notify AWS/Amazon Security via the [vulnerability reporting page](http://aws.amazon.com/security/vulnerability-reporting/). Please do **not** create a public GitHub issue.

---

## License

This library is licensed under the MIT-0 License. See the [LICENSE](../../LICENSE) file for details.
