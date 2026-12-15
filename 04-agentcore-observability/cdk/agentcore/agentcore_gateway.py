"""AgentCore Gateway (AWS_IAM inbound auth) + one Lambda per tool.

Reads ../tool_schemas/tools.json, and for each entry creates:
  - a Python 3.13 ARM64 Lambda with source from ../lambda_tools/<name>/ and its own role
  - a gateway target wiring that Lambda to the MCP gateway

Only book_flight can write to DynamoDB, and only search_flights can read the Duffel secret.
"""

import json
import pathlib

from aws_cdk import Duration
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_lambda as _lambda
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct


def _schema(d: dict) -> agentcore.SchemaDefinition:
    return agentcore.SchemaDefinition(
        type=agentcore.SchemaDefinitionType.of(d["type"]),
        description=d.get("description"),
        required=d.get("required"),
        properties={k: _schema(v) for k, v in d["properties"].items()} if "properties" in d else None,
    )


class AgentCoreGateway(Construct):
    """MCP gateway backed by one Lambda per tool. Callers must sign requests with SigV4."""

    def __init__(self, scope: Construct, construct_id: str, *,
                 gateway_name: str,
                 flight_bookings_table: dynamodb.ITable,
                 duffel_secret: secretsmanager.ISecret,
                 tool_lambda_name_prefix: str = "travel-agent-",
                 **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        here = pathlib.Path(__file__).resolve().parent.parent  # cdk/
        tool_schemas = json.loads((here / "tool_schemas" / "tools.json").read_text())
        lambda_root = here / "lambda_tools"

        self.gateway = agentcore.Gateway(
            self,
            "Gateway",
            gateway_name=gateway_name,
            description="Travel agent tool gateway",
            authorizer_configuration=agentcore.GatewayAuthorizer.using_aws_iam(),
            protocol_configuration=agentcore.GatewayProtocol.mcp(
                instructions=("Travel agent tools: search flights via Duffel sandbox, "
                              "check weather via Open-Meteo, book flights to DynamoDB."),
                search_type=agentcore.McpGatewaySearchType.SEMANTIC,
                supported_versions=[agentcore.MCPProtocolVersion.MCP_2025_03_26],
            ),
        )

        for schema in tool_schemas:
            tool_name = schema["name"]
            fn = _lambda.Function(
                self,
                f"{tool_name}Function",
                function_name=f"{tool_lambda_name_prefix}{tool_name}",
                runtime=_lambda.Runtime.PYTHON_3_13,
                architecture=_lambda.Architecture.ARM_64,
                handler="lambda_function.handler",
                code=_lambda.Code.from_asset(str(lambda_root / tool_name)),
                timeout=Duration.seconds(30),
                memory_size=256,
            )

            if tool_name == "book_flight":
                fn.add_environment("FLIGHT_BOOKINGS_TABLE", flight_bookings_table.table_name)
                flight_bookings_table.grant_write_data(fn)
            elif tool_name == "search_flights":
                fn.add_environment("DUFFEL_SECRET_NAME", duffel_secret.secret_name)
                duffel_secret.grant_read(fn)

            target = self.gateway.add_lambda_target(
                f"{tool_name}Target",
                gateway_target_name=tool_name.replace("_", "-"),
                lambda_function=fn,
                tool_schema=agentcore.ToolSchema.from_inline([
                    agentcore.ToolDefinition(
                        name=tool_name,
                        description=schema["description"],
                        input_schema=_schema(schema["inputSchema"]),
                    )
                ]),
            )
            # The target create call checks that the gateway role can invoke the Lambda,
            # so wait for the role's policy (add_lambda_target does not add this dependency).
            target.node.add_dependency(self.gateway.role)
