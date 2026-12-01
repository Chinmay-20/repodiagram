import importlib.util
import unittest

from repodiagram import agent
from repodiagram.model import BedrockModel
from repodiagram.tools import TOOL_SPECS


@unittest.skipUnless(importlib.util.find_spec("boto3"), "boto3 is not installed")
class BedrockRequestTest(unittest.TestCase):
    """botocore validates the request against the Converse API model; no request leaves the machine."""

    def test_request_and_response_match_the_converse_api(self):
        import boto3
        from botocore.stub import Stubber

        client = boto3.client("bedrock-runtime", region_name="us-west-2",
                              aws_access_key_id="test", aws_secret_access_key="test")
        canned = {
            "output": {"message": {"role": "assistant", "content": [
                {"text": "Listing."}, {"toolUse": {"toolUseId": "t1", "name": "list_dir", "input": {}}}]}},
            "stopReason": "tool_use",
            "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
            "metrics": {"latencyMs": 1},
        }
        messages = [
            {"role": "user", "content": [{"text": "Repository: shop"}]},
            {"role": "assistant", "content": [{"toolUse": {"toolUseId": "t0", "name": "grep", "input": {"pattern": "x"}}}]},
            {"role": "user", "content": [{"toolResult": {"toolUseId": "t0", "status": "error", "content": [
                {"text": "no matches"}, {"text": "Only 3 turns left. Call submit_diagram now."}]}}]},
        ]
        with Stubber(client) as stub:
            stub.add_response("converse", canned)
            response = BedrockModel("test-model", client=client).converse(
                agent.SYSTEM_PROMPT, messages, TOOL_SPECS + [agent.SUBMIT_SPEC])
        self.assertEqual(response["stopReason"], "tool_use")


if __name__ == "__main__":
    unittest.main()
