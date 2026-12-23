"""The agent loop: the model picks a tool, we run it, and the model sees the result."""

from google.genai import types

from errors import StoreError

MAX_STEPS = 5
OUT_OF_STEPS = "Sorry, I could not finish that. Please try asking in a simpler way."


def run_agent(client, model, instructions, contents, tools):
    """Return the final reply and the list of tools that were used."""
    by_name = {tool.name: tool for tool in tools}
    config = types.GenerateContentConfig(
        system_instruction=instructions,
        tools=[
            types.Tool(
                function_declarations=[
                    types.FunctionDeclaration(
                        name=tool.name,
                        description=tool.description,
                        parameters_json_schema=tool.parameters,
                    )
                    for tool in tools
                ]
            )
        ],
        # We run the tools ourselves, so every call goes through our checks.
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    contents = list(contents)
    steps = []
    for _ in range(MAX_STEPS):
        response = client.models.generate_content(
            model=model, contents=contents, config=config
        )
        calls = response.function_calls
        if not calls:
            return (response.text or OUT_OF_STEPS).strip(), steps
        # Gemini needs its own message back unchanged, followed by the results.
        contents.append(response.candidates[0].content)
        results = []
        for call in calls:
            result = run_tool(by_name.get(call.name), call.args or {})
            label = by_name[call.name].label if call.name in by_name else call.name
            steps.append(f"{label}: {result['error']}" if "error" in result else label)
            results.append(
                types.Part(
                    function_response=types.FunctionResponse(
                        id=call.id, name=call.name, response=result
                    )
                )
            )
        contents.append(types.Content(role="user", parts=results))
    return OUT_OF_STEPS, steps


def run_tool(tool, arguments):
    if tool is None:
        return {"error": "That tool does not exist."}
    allowed = tool.parameters["properties"]
    missing = [name for name in tool.parameters["required"] if arguments.get(name) in (None, "")]
    if missing or set(arguments) - set(allowed):
        return {"error": f"This tool needs exactly: {', '.join(allowed) or 'nothing'}."}
    try:
        return tool.run(**arguments)
    except StoreError as error:
        return {"error": str(error)}
