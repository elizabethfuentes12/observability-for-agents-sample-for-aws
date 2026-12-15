"""TravelAgentObservabilityStack — one-command deploy of the whole system.

Resources created:
  - DynamoDB table `FlightBookings` (RemovalPolicy.DESTROY)
  - AgentCore Gateway (MCP, AWS_IAM inbound auth) + 3 tool Lambdas + gateway targets
  - AgentCore Runtime (direct-code zip built from agent_files/deployment_package/)

The Duffel API key is read from an existing Secrets Manager secret (see README).

All resources use RemovalPolicy.DESTROY so `cdk destroy` leaves nothing behind.
"""

import pathlib

from aws_cdk import CfnOutput, RemovalPolicy, Stack
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct

from agentcore import AgentCoreGateway, AgentCoreRuntime


class TravelAgentObservabilityStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        gateway_name = "TravelAgentGateway"
        runtime_name = "TravelAgentRuntime"
        model_id = self.node.try_get_context("bedrock_model_id") or "global.anthropic.claude-sonnet-4-6"

        # DynamoDB table used by book_flight.
        flight_bookings = dynamodb.Table(
            self,
            "FlightBookings",
            table_name="FlightBookings",
            partition_key=dynamodb.Attribute(
                name="booking_reference", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
        )

        duffel_secret = secretsmanager.Secret.from_secret_name_v2(
            self, "DuffelApiKey", "travel-agent/duffel-api-key")

        # Gateway + 3 tool Lambdas + gateway targets.
        gateway = AgentCoreGateway(
            self,
            "TravelAgentGateway",
            gateway_name=gateway_name,
            flight_bookings_table=flight_bookings,
            duffel_secret=duffel_secret,
            tool_lambda_name_prefix="travel-agent-",
        )

        # Runtime.
        here = pathlib.Path(__file__).resolve().parent
        package_dir = here / "agent_files" / "deployment_package"
        if not (package_dir / "travel_agent.py").exists():
            raise RuntimeError(
                f"Deployment package not found at {package_dir}. "
                "Run `./create_deployment_package.sh` before `cdk deploy`.")

        runtime = AgentCoreRuntime(
            self,
            "TravelAgentRuntime",
            runtime_name=runtime_name,
            gateway=gateway.gateway,
            model_id=model_id,
            package_dir=str(package_dir),
        )

        CfnOutput(self, "AgentRuntimeArn", value=runtime.runtime.agent_runtime_arn)
        CfnOutput(self, "GatewayUrl", value=gateway.gateway.gateway_url)
        CfnOutput(self, "FlightBookingsTableName", value=flight_bookings.table_name)
