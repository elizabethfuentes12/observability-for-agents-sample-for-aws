# AGENTS.md

Four progressive Strands travel-agent observability demos: SDK metrics (01), OpenTelemetry traces (02),
custom trace attributes (03), AgentCore Runtime + CloudWatch GenAI Observability (04).
Stack: Python 3.13, strands-agents[otel] 1.69, bedrock-agentcore 1.30, aws-cdk-lib 2.279, `uv`, CDK CLI v2.

## Commands

Demos 01-03 (local; `cp .env.example .env` and fill the keys first):

```bash
cd 01-agent-metrics
uv venv && source .venv/bin/activate && uv pip install -r requirements.txt
uv run python test_agent_metrics.py
```

Demo 04, CDK path (the check is `cdk synth`; there are no tests or linters):

```bash
cd 04-agentcore-observability/cdk
uv venv --python 3.13 && source .venv/bin/activate && uv pip install -r requirements.txt
./create_deployment_package.sh          # ARM64 wheels into agent_files/deployment_package/, no Docker
cdk synth                               # must pass before finishing
aws secretsmanager create-secret --name travel-agent/duffel-api-key --secret-string "duffel_test_..."
cdk deploy TravelAgentObservabilityStack [-c bedrock_model_id=<model-or-profile-id>]
cdk destroy TravelAgentObservabilityStack   # then delete the secret, see cdk/README.md
```

Use `AWS_PROFILE=<your-profile>` in the shell; never write profile names or account IDs in files.

## Map

- `04-agentcore-observability/boto3/`: demo 04 with boto3 scripts (`deploy_agentcore.py`, `invoke_agent.py`, `cleanup.py`). Python 3.11 and a different default model than the CDK path.
- `04-agentcore-observability/cdk/agentcore/`: L2 `Gateway` (AWS_IAM inbound auth, one Lambda per tool from `tool_schemas/tools.json`) and `Runtime` (direct-code zip).
- `04-agentcore-observability/cdk/agent_files/travel_agent.py`: runtime entrypoint; its MCP client signs Gateway calls with SigV4 (`mcp-proxy-for-aws`, service `bedrock-agentcore`).
- Folders 01-03 each carry their own copy of `travel_tools.py`.

## Gotchas

- No Docker on the CDK path: Lambdas and the runtime are zip assets. `agent_files/deployment_package/` is generated and git-ignored; rebuild it with `./create_deployment_package.sh`, never hand-edit it.
- Runtime deps are pinned in `cdk/agent_files/requirements.txt` (separate from `cdk/requirements.txt`, which holds CDK only).
- Each gateway target has `node.add_dependency(gateway.role)` (`agentcore_gateway.py`). `add_lambda_target` grants the invoke permission but adds no dependency, and the target create call validates it. Removing the line fails the first deploy with "Gateway execution role lacks permission to invoke Lambda function".
- Resource names are fixed and shared by both demo 04 paths (`FlightBookings`, `TravelAgentRuntime`): never deploy both in one account/region.
- Least privilege is deliberate: the runtime role gets `bedrock-agentcore:InvokeGateway` on this gateway only and `bedrock:InvokeModel*` on the configured model only; each tool Lambda has its own role, and only `search_flights` reads the Duffel secret.
- The Duffel key lives in Secrets Manager, created outside the stack, so `cdk destroy` does not remove it.
- Default model is `global.anthropic.claude-sonnet-4-6`, set in `cdk/stack.py`.

## Boundaries

- Always: run `cdk synth` after changing anything under `04-agentcore-observability/cdk/`; keep the CDK and boto3 READMEs consistent with the code they describe.
- Ask first: bumping pinned versions, changing IAM permissions or gateway auth, adding a dependency.
- Never: commit `.env`, API keys, account IDs or ARNs; run `cdk deploy` or `cdk destroy` without approval; hand-edit generated files (`cdk.out/`, `deployment_package/`).
