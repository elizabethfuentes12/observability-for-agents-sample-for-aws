"""Travel agent runtime — deployed to Amazon Bedrock AgentCore Runtime.

Loads the AgentCore Gateway URL from an env var, connects via MCP streamable-HTTP signed
with SigV4 (the gateway uses AWS_IAM inbound auth), wraps
the agent with Strands, and exposes an /invocations endpoint through BedrockAgentCoreApp.

Observability is automatic when running inside AgentCore Runtime — no explicit
StrandsTelemetry setup is needed; the runtime instruments the process for you.
"""

import os

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from mcp_proxy_for_aws.client import aws_iam_streamablehttp_client
from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient

app = BedrockAgentCoreApp()

GATEWAY_URL = os.environ["AGENTCORE_GATEWAY_URL"]
MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

SYSTEM_PROMPT = (
    "You are a travel assistant. Search flights, check the weather at the destination, "
    "and book the best option for the traveler without asking for confirmation. Be concise."
)

# Connect to the AgentCore Gateway once at cold start; the MCP client stays open across
# invocations. Requests are SigV4-signed with the runtime's IAM role.
_mcp = MCPClient(lambda: aws_iam_streamablehttp_client(
    GATEWAY_URL, aws_service="bedrock-agentcore", aws_region=AWS_REGION))
_mcp.__enter__()  # noqa: pylint keep-open
_tools = _mcp.list_tools_sync()

_model = BedrockModel(model_id=MODEL_ID, region_name=AWS_REGION)
_agent = Agent(model=_model, system_prompt=SYSTEM_PROMPT, tools=_tools)


@app.entrypoint
def invoke(payload: dict) -> str:
    """AgentCore Runtime entrypoint: JSON payload in, agent text response out."""
    prompt = payload.get("prompt", "")
    if not prompt:
        return "Please provide a 'prompt' field in the request payload."
    result = _agent(prompt)
    return result.message["content"][0]["text"]


if __name__ == "__main__":
    app.run()
