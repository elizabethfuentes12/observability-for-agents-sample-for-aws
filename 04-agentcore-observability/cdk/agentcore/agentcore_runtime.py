"""AgentCore Runtime construct: direct-code deploy (zip, no container) on Python 3.13.

The L2 Runtime creates its execution role (logs, X-Ray, metrics). This construct adds
Bedrock invoke on the configured model only, and InvokeGateway on the travel gateway only.
"""

from aws_cdk import Stack
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_iam as iam
from constructs import Construct

_INFERENCE_PROFILE_PREFIXES = {"global", "us", "us-gov", "eu", "apac", "jp", "au", "ca"}


class AgentCoreRuntime(Construct):
    def __init__(self, scope: Construct, construct_id: str, *,
                 runtime_name: str,
                 gateway: agentcore.IGateway,
                 model_id: str,
                 package_dir: str,
                 **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        stack = Stack.of(self)

        self.runtime = agentcore.Runtime(
            self,
            "Runtime",
            runtime_name=runtime_name,
            description="Travel agent: Strands + AgentCore Gateway + DynamoDB",
            agent_runtime_artifact=agentcore.AgentRuntimeArtifact.from_code_asset(
                path=package_dir,
                runtime=agentcore.AgentCoreRuntime.PYTHON_3_13,
                entrypoint=["opentelemetry-instrument", "travel_agent.py"],
            ),
            tracing_enabled=True,
            environment_variables={
                "AGENTCORE_GATEWAY_URL": gateway.gateway_url,
                "BEDROCK_MODEL_ID": model_id,
                "RUNTIME_AWS_REGION": stack.region,
            },
        )

        gateway.grant_invoke(self.runtime)

        prefix, _, base_model = model_id.partition(".")
        if prefix in _INFERENCE_PROFILE_PREFIXES:
            model_resources = [
                f"arn:{stack.partition}:bedrock:{stack.region}:{stack.account}:inference-profile/{model_id}",
                f"arn:{stack.partition}:bedrock:*::foundation-model/{base_model}",
                f"arn:{stack.partition}:bedrock:::foundation-model/{base_model}",
            ]
        else:
            model_resources = [f"arn:{stack.partition}:bedrock:{stack.region}::foundation-model/{model_id}"]

        self.runtime.add_to_role_policy(iam.PolicyStatement(
            actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
            resources=model_resources,
        ))
