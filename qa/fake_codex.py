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
        editor = data["developerInstructions"].startswith("You are the textbook editor.")
        assert "Arnold" in data["developerInstructions"] and "Williams" in data["developerInstructions"]
        if not editor:
            from pathlib import Path
            assert (Path(data["cwd"]) / "course.json").is_file()
            assert "Socratic dialogue" in data["developerInstructions"]
        send(id=message["id"], result={"thread": {"id": thread}, "model": data["model"]})
    elif method == "turn/start":
        assert data["threadId"] == thread and data["effort"] == "high"
        context = json.loads(data["input"][0]["text"])
        turns += 1
        if editor:
            assert "project_instructions" not in context
            assert context["conversation"][-1]["learner"] == "Study $x^2$."
            assert context["conversation"][-1]["tutor"] == "What is $x^2$?"
            assert "projection" in context["other_chapters"]
            assert "picture" in context["environments"]
            answer = dict(latex=context["chapter"]+"\nAn added observation.\n", summary="Added an observation.")
        else:
            assert (turns == 1) == context["opening"]
            assert context["project_instructions"] == ("" if turns == 1 else "Study $x^2$.")
            assert context["current_chapter"]["id"] in ("projection", "coefficients")
            answer = dict(book_chapter="", approach="Compare the two examples.", reply="Where would you like to begin?" if turns == 1 else "What is $x^2$?",
                          focus="kernel", skill="kernel", outcome="discussion", task="", evidence="",
                          insight="Consider an example.", resume="Test a new case.", phase="practice",
                          level=0, goal_updates=[], edge=False, teach=False, recall=False, review=False)
            assert data["outputSchema"]["properties"]["goal_updates"]["items"]["additionalProperties"] is False
            if context.get("review_goals"):
                assert "checks_by_goal" in context
                answer["goal_updates"] = [dict(action="add", area="", id="contrast", label="Compare two fits",
                    chapter="projection", needs=["normal"], points=0, target=4,
                    reason="A direct comparison will test the geometric argument.")]
            elif turns == 3:
                answer["goal_updates"] = [dict(action="revise", area="", id="kernel", label="Explain coefficient ambiguity",
                    chapter="coefficients", needs=["normal"], points=0, target=5,
                    reason="Teach the distinction using two different solutions.")]
        assert set(data["outputSchema"]["required"]) == set(answer)
        turn = str(turns)
        send(id=message["id"], result={"turn": {"id": turn}})
        send(method="item/started", params=dict(threadId=thread, turnId=turn,
             item=dict(type="commandExecution", command="never display this string")))
        send(method="item/started", params=dict(threadId=thread, turnId=turn,
             item=dict(type="agentMessage")))
        send(method="item/completed", params=dict(threadId=thread, turnId=turn,
             item=dict(type="agentMessage", text=json.dumps(answer))))
        send(method="turn/completed", params=dict(threadId=thread, turn=dict(id=turn, status="completed")))
