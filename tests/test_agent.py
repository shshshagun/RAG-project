import pytest
from fakes import FakeGemini, tool_call

from agent import MAX_STEPS, OUT_OF_STEPS, run_agent
from tools import NOT_FOUND, StoreTools

QUESTION = [{"role": "user", "parts": [{"text": "Where is my order?"}]}]


@pytest.fixture
def run(store):
    def run_with(*replies):
        client = FakeGemini(*replies)
        store_tools = StoreTools(
            store, index=None, payments=None, refunds=None, approvals=None
        )
        tools = store_tools.order_tools()
        return run_agent(client, "test-model", "Help.", QUESTION, tools), client

    return run_with


def last_result(client):
    return client.calls[-1]["contents"][-1].parts[0].function_response


def test_a_tool_result_goes_back_to_the_model(run):
    request = tool_call("get_order", order_id="ORD-1001", email="aarav@example.com")
    (text, steps), client = run(request, "Delivered.")
    assert (text, steps) == ("Delivered.", ["Looked up the order"])
    assert client.calls[1]["contents"][-2] is request.candidates[0].content
    assert last_result(client).id == "call-get_order"
    assert last_result(client).response["status"] == "delivered"


def test_the_model_only_gets_an_error_for_a_wrong_email(run):
    request = tool_call("get_order", order_id="ORD-1001", email="diya@example.com")
    _, client = run(request, "I could not find it.")
    assert last_result(client).response == {"error": NOT_FOUND}


@pytest.mark.parametrize(
    "request_",
    [
        tool_call("send_refund", order_id="ORD-1001"),
        tool_call("get_order", order_id="ORD-1001"),
        tool_call("get_order", order_id="ORD-1001", email="a@example.com", total=1),
    ],
)
def test_unknown_tools_and_wrong_arguments_are_refused(run, request_):
    _, client = run(request_, "Sorry.")
    assert "error" in last_result(client).response


def test_the_agent_stops_after_the_step_limit(run):
    request = tool_call("get_order", order_id="ORD-1001", email="aarav@example.com")
    (text, steps), client = run(*[request] * MAX_STEPS)
    assert text == OUT_OF_STEPS
    assert len(client.calls) == len(steps) == MAX_STEPS
