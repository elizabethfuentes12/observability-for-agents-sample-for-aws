# 04 — AgentCore Observability: The Travel Agent in Production

[![Python](https://img.shields.io/badge/Python-3.13-green.svg)](https://python.org) [![Strands Agents](https://img.shields.io/badge/Strands_Agents-1.69.0-blue.svg)](https://strandsagents.com/?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el) [![Amazon Bedrock AgentCore](https://img.shields.io/badge/Amazon_Bedrock-AgentCore-FF9900.svg)](https://aws.amazon.com/bedrock/agentcore/?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el) [![Amazon CloudWatch](https://img.shields.io/badge/CloudWatch-GenAI_Observability-FF9900.svg)](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/view-observability-data-cloudwatch.html?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el)

> Demos 01-03 ran locally and printed metrics/traces to your terminal. Here we deploy **the same travel agent** to **Amazon Bedrock AgentCore Runtime**, and `book_flight` writes to **DynamoDB**. Everything the agent does becomes visible in **Amazon CloudWatch GenAI Observability** with automatic OpenTelemetry instrumentation. This folder ships **two deployment shapes** of that same agent — a CDK stack (tools as Lambda functions behind an **AgentCore Gateway**) and a boto3 script (tools running **inside the Runtime**, like demos 01-03).

---

## What's in this folder

Two ways to deploy the same agent. Pick one — you don't need both. They share the same agent code, tools, DynamoDB table, and CloudWatch observability, but differ in **where the tools run**.

| Method | Folder | Tool hosting | When to use it |
|---|---|---|---|
| **AWS CDK** | [`cdk/`](./cdk/) | Tools as **Lambda functions** behind an **AgentCore Gateway** (MCP) | Reproducible, single-command deployment (`cdk deploy`). Recommended if you already use CDK and want to see the Gateway hop in your traces. |
| **boto3 script** | [`boto3/`](./boto3/) | Tools run **inside the Runtime** (same as demos 01-03) | Step-by-step deploy script that prints every AWS API call as it runs. Best for learning what's happening under the hood, or for workshops. |

Both run a Strands travel agent on AgentCore Runtime with the same three tools (`search_flights`, `get_weather`, `book_flight`) and a DynamoDB `FlightBookings` table. The difference is the tool topology: the **CDK** path serves tools via an AgentCore Gateway as Lambda functions over MCP (Model Context Protocol); the **boto3** path keeps the tools inside the agent. The three observability layers (metrics, traces, attributes) work the same either way — the Gateway just adds one more instrumented hop you'll see in the trace tree.

---

## Architecture (what gets deployed)

### CDK path — tools as Lambdas behind an AgentCore Gateway

```
                                                     ┌──────────────────────────────┐
                                                     │   AgentCore Runtime          │
    User invocation ─────────────────────────────►   │   ┌────────────────────┐    │
    (aws bedrock-agentcore invoke-agent-runtime)     │   │ travel_agent.py    │    │
                                                     │   │ (Strands + Bedrock │    │
                                                     │   │  Claude Sonnet)    │    │
                                                     │   └────────┬───────────┘    │
                                                     └────────────┼─────────────────┘
                                                                  │ MCP (streamable HTTP)
                                                                  ▼
                                                     ┌──────────────────────────────┐
                                                     │   AgentCore Gateway          │
                                                     │   (MCP endpoint, IAM auth)   │
                                                     └────────────┬─────────────────┘
                                                                  │
                              ┌───────────────────────────────────┼───────────────────────────────────┐
                              ▼                                   ▼                                   ▼
                    ┌──────────────────┐                ┌──────────────────┐                ┌──────────────────┐
                    │ Lambda:          │                │ Lambda:          │                │ Lambda:          │
                    │ search_flights   │                │ get_weather      │                │ book_flight      │
                    │ (Duffel API)     │                │ (Open-Meteo API) │                │ (DynamoDB write) │
                    └──────────────────┘                └──────────────────┘                └──────────┬───────┘
                                                                                                      │
                                                                                                      ▼
                                                                                            ┌──────────────────┐
                                                                                            │   DynamoDB       │
                                                                                            │   FlightBookings │
                                                                                            └──────────────────┘
```

### boto3 path — tools inside the Runtime (like demos 01-03)

```
                                                     ┌──────────────────────────────────────┐
                                                     │   AgentCore Runtime                  │
    User invocation ─────────────────────────────►   │   ┌────────────────────────────┐    │
    (aws bedrock-agentcore invoke-agent-runtime)     │   │ travel_agent.py            │    │
                                                     │   │ Strands + Bedrock Claude   │    │
                                                     │   │ tools: search_flights,     │    │
                                                     │   │        get_weather,        │    │
                                                     │   │        book_flight ────────┼────┼──► DynamoDB
                                                     │   └────────────────────────────┘    │    FlightBookings
                                                     └──────────────────────────────────────┘
```

```
     ┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
     │  Both shapes are auto-instrumented with OpenTelemetry by AgentCore Runtime.                       │
     │  Traces, metrics, and logs flow into Amazon CloudWatch GenAI Observability with zero extra code. │
     └──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## What you'll see in CloudWatch GenAI Observability

After deploying and invoking the agent, open the [CloudWatch GenAI Observability dashboard](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/view-observability-data-cloudwatch.html?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el) and you'll find three views:

- **Agents View** — every AgentCore Runtime agent in your account, with runtime metrics (invocations, latency, errors).
- **Sessions View** — all sessions across your agents. Click one to see everything that happened during that request.
- **Traces View** — the full span tree from Demo 02 (`invoke_agent Strands Agents` → `execute_event_loop_cycle` → `chat` + `execute_tool <name>`), now living in CloudWatch instead of your terminal. Plus, the custom trace attributes from Demo 03 (`business.vip_booking`, session IDs) are searchable and filterable directly in the console.

---

## Prerequisites

Before deploying either version:

- **AWS account** with credentials configured (`aws configure`).
- **IAM permission to invoke the model** in Amazon Bedrock: both paths default to `global.anthropic.claude-sonnet-4-6` (or your preferred Bedrock model). Bedrock serverless models are available by default; there is no model-access page to enable.
- **CloudWatch Transaction Search enabled** — first-time users of AgentCore Observability must enable this once per account. Follow the [official guide](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-configure.html?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el#observability-configure-builtin).
- **Python 3.13** for CDK (3.12+ for the boto3 scripts) and [`uv`](https://docs.astral.sh/uv/) installed locally. Both paths deploy the runtime as a zip on Python 3.13; no Docker.
- A **Duffel sandbox token** for `search_flights` (free at [app.duffel.com](https://app.duffel.com) → More → Developers → Access tokens). With boto3, set it as `DUFFEL_API_KEY` in `.env`; the deployer stores it in an AgentCore Identity API-key credential provider and the agent reads it with `@requires_api_key` (see [`boto3/README.md`](./boto3/README.md)). With CDK, store it in AWS Secrets Manager as `travel-agent/duffel-api-key`; only the `search_flights` Lambda role can read it (see [`cdk/README.md`](./cdk/README.md)).

---

## Choosing between CDK and boto3

Both paths give you the same agent and the same observability in CloudWatch; they differ in tool topology and workflow:

| | CDK | boto3 script |
|---|---|---|
| Tool hosting | Lambdas behind an AgentCore Gateway | Inside the Runtime |
| Deploy time | ~5–8 min | a few minutes (prints each step) |
| Command | `cdk deploy TravelAgentObservabilityStack` | `uv run python deploy_agentcore.py` |
| Rollback | `cdk destroy` | `uv run python cleanup.py` |
| Best for | Reproducible deploy + Gateway hop in traces | Understanding each API call |
| Prerequisites | CDK v2 installed | boto3 + `uv` |

Both paths use the same fixed resource names (`FlightBookings` table, `TravelAgentRuntime`), so **do not deploy both in the same account and region**. Run one path's cleanup before deploying the other.

---

## After deploying — how to invoke your agent

Once deployed, both paths give you an **Agent Runtime ARN**. Invoke the agent from anywhere:

```bash
aws bedrock-agentcore invoke-agent-runtime \
  --agent-runtime-arn "<ARN from deploy output>" \
  --payload "$(echo '{"prompt": "Book a one-way flight from JFK to MIA next Friday for John Doe and tell me if he needs a jacket."}' | base64)" \
  --region us-east-1 \
  /tmp/response.json

cat /tmp/response.json
```

For the boto3 path add `--runtime-user-id demo-user`: the agent needs it to read the Duffel key from AgentCore Identity.

Then open the CloudWatch GenAI Observability dashboard and find your session under **Sessions View**.

---

## Cleanup

Deleting the deployed resources completely:

- **CDK**: `cd cdk && cdk destroy TravelAgentObservabilityStack` — removes the Runtime, Gateway, Lambda functions, IAM roles, and the DynamoDB `FlightBookings` table (all `RemovalPolicy.DESTROY`). The Duffel secret was created outside the stack; delete it as described in [`cdk/README.md`](./cdk/README.md#cleanup).
- **boto3**: `cd boto3 && uv run python cleanup.py` — removes the Runtime, its IAM execution role, the S3 code bucket, the Duffel credential provider, and the DynamoDB `FlightBookings` table (no Gateway or Lambdas exist in this path).

---

## Frequently asked questions

**Do I need to deploy both the CDK and the boto3 versions?**
No. Both give you the same agent and the same CloudWatch observability; they differ only in tool topology (CDK runs tools as Lambdas behind a Gateway; boto3 runs them inside the Runtime). Pick the one that matches how you work — CDK for a reproducible one-command deploy, boto3 for seeing every API call.

**Why don't my traces appear in CloudWatch?**
The most common cause is CloudWatch Transaction Search not being enabled. It's a one-time, per-account setup — follow the [official guide](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-configure.html?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el#observability-configure-builtin) and invoke the agent again.

**Does cleanup really remove everything?**
Yes. `cdk destroy` deletes the Runtime, Gateway, Lambdas, IAM roles, and the DynamoDB table (the Duffel secret is created by you and deleted with one CLI command). `boto3/cleanup.py` deletes the Runtime, its IAM role, the S3 code bucket, the Duffel credential provider, and the DynamoDB table (this path has no Gateway or Lambdas). No orphaned resources either way.

**Can I use a different Bedrock model?**
Yes. Both paths default to `global.anthropic.claude-sonnet-4-6` and let you override the model ID (CDK context `bedrock_model_id` / `BEDROCK_MODEL_ID` environment variable). The execution role is scoped to the model you choose.

---

## Note on this folder vs the video

This code is **not shown in the video** — the video walks through the *concepts* of AgentCore Observability using the CloudWatch console. The code here is what you use to reproduce the deployment on your own account. Everything is verified and runs against real AWS.

---

## References

- [Get started with AgentCore Observability](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-get-started.html?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el)
- [View observability data in CloudWatch](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/view-observability-data-cloudwatch.html?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el)
- [Amazon Bedrock AgentCore FAQs](https://aws.amazon.com/bedrock/agentcore/faqs/?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el)
- [Strands Agents on AgentCore Runtime](https://strandsagents.com/docs/user-guide/deploy/deploy_to_bedrock_agentcore/?trk=87c4c426-cddf-4799-a299-273337552ad8&sc_channel=el)
- Previous demo in this repo: [03 - Custom Trace Attributes](../03-custom-trace-attributes/)

---

## Contributing

Contributions are welcome! See [CONTRIBUTING](../CONTRIBUTING.md) for more information.

---

## Security

If you discover a potential security issue in this project, notify AWS/Amazon Security via the [vulnerability reporting page](http://aws.amazon.com/security/vulnerability-reporting/). Please do **not** create a public GitHub issue.

---

## License

This library is licensed under the MIT-0 License. See the [LICENSE](../LICENSE) file for details.
