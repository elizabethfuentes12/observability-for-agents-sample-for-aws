# boto3 deploy — Travel Agent on Amazon Bedrock AgentCore

Step-by-step deployment using boto3 directly, so you can see every AWS API call being made. Good for learning the internals, workshops, or debugging.

> **Architecture: Runtime-only.** In this path the agent's three tools (`search_flights`, `get_weather`, `book_flight`) live **inside the agent** (`travel_agent.py`), exactly like demos 01–03 — there is no AgentCore Gateway and there are no tool Lambdas. `book_flight` writes to a DynamoDB table. If you want the Gateway + Lambda shape instead, use the [CDK path](../cdk/).

## Prerequisites

- AWS credentials configured (`aws configure`)
- Python 3.11+, [`uv`](https://docs.astral.sh/uv/) — no local Docker needed; the container image is built remotely by AWS CodeBuild
- CloudWatch Transaction Search enabled once per account — see [official guide](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-configure.html?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el#observability-configure-builtin)
- Bedrock model access to `us.anthropic.claude-sonnet-4-5-20250929-v1:0` (or override via `BEDROCK_MODEL_ID`)
- A free [Duffel sandbox token](https://app.duffel.com)
- Resource names are fixed (`FlightBookings`, `TravelAgentRuntime`) and shared with the [CDK path](../cdk/): do not deploy both in the same account and region

## Deploy

```bash
cd 04-agentcore-observability/boto3

# 1. Install deps
uv venv --python 3.11 && source .venv/bin/activate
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
Step 2: AgentCore execution role
  ✓ Created travel-agent-agentcore-execution-role
Step 3: AgentCore Runtime (via bedrock-agentcore-starter-toolkit)
  ✓ Runtime ready: arn:aws:bedrock-agentcore:us-east-1:...:runtime/TravelAgentRuntime-abc123
Step 4: Smoke-test invocation
  agent responded: ...
```

Total time: ~10–12 minutes (most of it is CodeBuild building the container image).

## Invoke your agent

```bash
aws bedrock-agentcore invoke-agent-runtime \
  --agent-runtime-arn "<ARN from deploy output>" \
  --payload "$(echo '{"prompt": "Book a one-way JFK to MIA next Friday for John Doe. Will he need a jacket?"}' | base64)" \
  --region us-east-1 \
  /tmp/response.json

cat /tmp/response.json
```

## Cleanup

```bash
uv run python cleanup.py
```

Deletes runtime → AgentCore execution IAM role → DynamoDB table → ECR repo + CodeBuild project the starter toolkit created → local `.bedrock_agentcore*.yaml` state files.

## Idempotency

`deploy_agentcore.py` is safe to re-run. Each step checks whether the resource already exists and reuses it. If the runtime already exists, it's left as-is.

## File structure

```
boto3/
├── deploy_agentcore.py           # Runs all deploy steps end-to-end (Runtime-only)
├── cleanup.py                    # Deletes everything deploy created
├── travel_agent.py               # AgentCore Runtime entrypoint (tools live inside the agent)
├── invoke_agent.py               # Standalone invoke helper
├── agent_requirements.txt        # Runtime Python deps (installed into the container)
├── requirements.txt              # Local deploy-script deps
├── .env.example
└── .dockerignore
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
