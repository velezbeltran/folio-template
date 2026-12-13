#!/usr/bin/env python3
"""Offline app-server fixture. Fails if a new tutor is started on every turn."""
import json
import sys

assert sys.argv[1:] == ["app-server", "--stdio"]


def send(**body):
    print(json.dumps(body), flush=True)


thread = "test-thread"
turns = 0
for line in sys.stdin:
    message = json.loads(line)
    method = message["method"]
    data = message.get("params", {})
    if method == "initialized":
        continue
    if method == "initialize":
        send(id=message["id"], result={})
    elif method == "model/list":
        send(id=message["id"], result={"data": [
            {"model": "gpt-6.2-sol", "isDefault": True, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]},
            {"model": "gpt-6.3-astra", "isDefault": False, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}
        ]})
    elif method == "thread/start":
        assert data["sandbox"] == "read-only" and data["ephemeral"]
        assert data["approvalPolicy"] == "never"
        assert data["model"] == "gpt-6.3-astra"
        editor = "textbook editor" in data["developerInstructions"]
        if editor:
            assert "Arnold" in data["developerInstructions"] and "Williams" in data["developerInstructions"]
        send(id=message["id"], result={"thread": {"id": thread}, "model": data["model"]})
    elif method == "turn/start":
        assert data["threadId"] == thread and data["effort"] == "high"
        context = json.loads(data["input"][0]["text"])
        turns += 1
        if editor:
            answer = dict(latex=context["chapter"]+"\nAn added observation.\n", summary="Added an observation.")
        else:
            assert (turns == 1) == context["opening"]
            answer = dict(reply="Where would you like to begin?" if turns == 1 else "What is $x^2$?",
                          focus="kernel", skill="kernel", outcome="discussion", task="", evidence="",
                          insight="Consider an example.", resume="Test a new case.", phase="practice",
                          level=0, edge=False, teach=False, recall=False, review=False)
        assert set(data["outputSchema"]["required"]) == set(answer)
        turn = str(turns)
        send(id=message["id"], result={"turn": {"id": turn}})
        send(method="item/completed", params=dict(threadId=thread, turnId=turn,
             item=dict(type="agentMessage", text=json.dumps(answer))))
        send(method="turn/completed", params=dict(threadId=thread, turn=dict(id=turn, status="completed")))
