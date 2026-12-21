from .contract import Halt


def examine(body):
    if (
        body.get("service_tier") != "default"
        or body.get("model") != "gpt-6.2-sol"
        or body.get("reasoning") != {"effort": "medium"}
        or any(
            k in body
            for k in ("max_output_tokens", "max_tokens", "max_completion_tokens")
        )
    ):
        raise Halt("request drift")
    if body.get("parallel_tool_calls") is not False or body.get("store") is not False:
        raise Halt("tool/storage drift")
