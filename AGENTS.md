# AGENTS.md

Four progressive demos that make a Strands travel agent's behavior visible: SDK metrics (01),
OpenTelemetry traces (02), custom trace attributes (03), and AgentCore Runtime + CloudWatch
GenAI Observability (04).

## Structure

| Path | What it is |
|---|---|
| `01-agent-metrics/`, `02-opentelemetry-traces/`, `03-custom-trace-attributes/` | Local demos: `test_*.py` + notebook, `travel_tools.py`, `requirements.txt` |
| `04-agentcore-observability/boto3/` | Demo 04 deployed with boto3 scripts (`deploy_agentcore.py`, `invoke_agent.py`, `cleanup.py`) |
| `04-agentcore-observability/cdk/` | Demo 04 as one CDK stack `TravelAgentObservabilityStack` (`app.py`, `stack.py`) |
| `cdk/agentcore/agentcore_gateway.py` | L2 `Gateway` with AWS_IAM inbound auth + one Lambda per tool from `tool_schemas/tools.json` |
| `cdk/agentcore/agentcore_runtime.py` | L2 `Runtime`, direct-code zip on Python 3.13, entrypoint `opentelemetry-instrument travel_agent.py` |
| `cdk/agent_files/travel_agent.py` | Runtime entrypoint; MCP client signs Gateway calls with SigV4 (`mcp-proxy-for-aws`, service `bedrock-agentcore`) |
| `cdk/lambda_tools/<tool>/` | Tool Lambdas (`search_flights` reads the Duffel key from Secrets Manager, `book_flight` writes DynamoDB) |

## Commands (CDK path)

```bash
cd 04-agentcore-observability/cdk
uv venv --python 3.13 && source .venv/bin/activate && uv pip install -r requirements.txt
./create_deployment_package.sh          # builds agent_files/deployment_package/ (ARM64 wheels, no Docker)
aws secretsmanager create-secret --name travel-agent/duffel-api-key --secret-string "duffel_test_..."
cdk synth                               # no tests in this repo; synth is the check
cdk deploy TravelAgentObservabilityStack
cdk destroy TravelAgentObservabilityStack   # then delete the secret (see cdk/README.md)
```

Use `AWS_PROFILE=<your-profile>` in the shell; never write profile names or account IDs in files.

## Dependencies

CDK: `aws-cdk-lib==2.279.0`, `constructs==10.8.1`, CDK CLI v2, Python 3.13, `uv`.
Runtime: `strands-agents[otel]==1.69.0`, `bedrock-agentcore==1.30.0`, `mcp==2.3.0`,
`mcp-proxy-for-aws==2.0.1`, `aws-opentelemetry-distro==0.24.0`. Default model
`global.anthropic.claude-sonnet-4-6` (context `bedrock_model_id`).

## Conventions and gotchas

- No Docker: Lambdas and the runtime are zip assets.
- Least privilege: the runtime role gets `bedrock-agentcore:InvokeGateway` on this gateway only and
  `bedrock:InvokeModel*` on the configured model/profile only; each tool Lambda has its own role.
- `Gateway.add_lambda_target` grants the gateway role `lambda:InvokeFunction` but does not make the
  target depend on that policy. The target create call validates the permission, so each target
  has `node.add_dependency(gateway.role)`; removing it makes the first deploy fail with
  "Gateway execution role lacks permission to invoke Lambda function".
- Resource names are fixed and shared with the boto3 path (`FlightBookings`, `TravelAgentRuntime`):
  do not deploy both paths in the same account/region.

## Current state

- PR #1 (branch `factory/obs-pr1`): Gateway moved from `authorizer_type=NONE` to AWS_IAM, L1 → L2
  constructs, Duffel key in Secrets Manager, scoped roles, Python 3.13, pinned deps.
- Review fix: gateway targets now depend on the gateway role policy (first deploy failed without it).
  Tested end to end: unsigned MCP call → 401, SigV4-signed `tools/list` and `tools/call` → 200,
  runtime invoke reaches the Gateway tools.
- READMEs aligned with the code: CDK path uses Python 3.13, `global.anthropic.claude-sonnet-4-6`, Duffel key in
  Secrets Manager, and the shared-names warning appears in the demo 04 and boto3 READMEs (boto3 path stays on Python 3.11).
