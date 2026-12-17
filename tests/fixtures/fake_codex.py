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
        editor = data["developerInstructions"].startswith("You are EDITOR_AGENT")
        reflector = data["developerInstructions"].startswith("You are REFLECTION_AGENT")
        if not reflector:
            assert "Arnold" in data["developerInstructions"] and "Williams" in data["developerInstructions"]
        if not editor and not reflector:
            assert {t["name"] for t in data["dynamicTools"]} == {
                "plot", "inspect_learning", "consult_book", "search_history", "update_skill",
                "update_goal", "update_learner_model", "update_plan",
                "request_reflection", "request_book_revision"}
            from pathlib import Path
            assert (Path(data["cwd"]) / "course.json").is_file()
            assert data["developerInstructions"].startswith("You are TUTOR_AGENT")
            assert "Socratic dialogue" in data["developerInstructions"]
        send(id=message["id"], result={"thread": {"id": thread}, "model": data["model"]})
    elif method == "turn/start":
        assert data["threadId"] == thread and data["effort"] == "high"
        text = data["input"][0]["text"]
        calls = []
        if reflector:
            assert "outputSchema" in data
            context = json.loads(text)
        else:
            assert "outputSchema" not in data
            context = json.loads(text.split("\n",1)[1]) if text.startswith("Course context") else {}
        turns += 1
        if reflector:
            assert "observations" in context and context["preferences"].strip() == "Track assistance."
            answer = dict(learner="Distinguish projections from coefficients.", plan="Try another example.")
        elif editor:
            assert context["project_instructions"].strip() == "Compare examples."
            assert "projection" in context["outline"]
            mode = context["operation"]
            if mode=="review":
                if turns==1:
                    assert context["conversation"][-1]["learner"]=="Study $x^2$."
                    assert context["conversation"][-1]["tutor"]=="What is $x^2$?"
                    assert "picture" in context["environments"]
                calls.append(("propose_revision",dict(summary="Add an observation.",chapters=["coefficients"])))
                answer = "I suggest adding an observation."
            elif mode=="discuss":
                assert turns==2 and context["active_plan"]
                answer = "It connects the two chapters."
            else:
                calls.append(("read_chapter",dict(chapter="coefficients")))
                calls.append(("edit_passage",dict(chapter="coefficients",old=r"\label{coefficients}",
                                                    replacement=r"\label{coefficients}"+"\nAn added observation.")))
                answer = "Added an observation."
        else:
            assert (turns == 1) == context.get("opening",False)
            answer = "Where would you like to begin?" if turns == 1 else "What is $x^2$?"
            if turns == 1:
                assert "chapter_text" not in context and "areas" in context
                assert context["current_chapter"]["id"] in ("projection", "coefficients")
                calls.append(("inspect_learning",dict(skill="normal")))
                calls.append(("plot",dict(title="A square",x_range=[-2,2],y_range=[-1,4],
                                          series=[dict(label="$x^2$",expression="x^2")])))
            if turns == 2:
                assert context["project_instructions"].strip() == "Study $x^2$."
                assert data["input"][-1]["text"] == "Study $x^2$."
                calls.extend([("update_skill",dict(skill="normal",notes="Uses the geometry of $x^2$.",points=3,
                              evidence="Completed the argument with a geometric hint.")), ("update_learner_model",dict(note="Reviewed a square.")),
                              ("update_plan",dict(next_step="Test a new case.",focus="kernel"))])
            if turns == 3:
                assert context["focus"] == "kernel" and "project_instructions" not in context
                calls.append(("update_goal",dict(action="revise",id="kernel", label="Explain coefficient ambiguity",
                              description="Explain ambiguity geometrically.", reason="Teach the distinction using two different solutions.")))
            if context.get("review_goals"):
                assert context["review"]["normal"]["notes"].startswith("Uses the geometry")
                calls.append(("update_goal",dict(action="add", id="contrast", label="Compare two fits",
                              chapter="projection",
                              reason="A direct comparison will test the geometric argument.")))
        if reflector:
            assert set(data["outputSchema"]["required"]) == set(answer)
            answer = json.dumps(answer)
        turn = str(turns)
        send(id=message["id"], result={"turn": {"id": turn}})
        for i, (tool, args) in enumerate(calls):
            options = dict(supportedResultFormat="structuredContent") if i else {}
            send(id=55+i,method="item/tool/call",params=dict(threadId=thread,turnId=turn,
                 callId=str(i),tool=tool,arguments=args,**options))
            result = json.loads(next(sys.stdin))
            assert result["id"] == 55+i and result["result"]["success"]
            assert ("structuredContent" if i else "contentItems") in result["result"]
        send(method="item/completed", params=dict(threadId=thread, turnId=turn,
             item=dict(type="agentMessage",phase="commentary",text="never display this string")))
        send(method="item/started", params=dict(threadId=thread, turnId=turn,
             item=dict(type="commandExecution", command="never display this string")))
        send(method="item/started", params=dict(threadId=thread, turnId=turn,
             item=dict(type="agentMessage")))
        send(method="item/completed", params=dict(threadId=thread, turnId=turn,
             item=dict(type="agentMessage", phase="final_answer", text=answer)))
        send(method="turn/completed", params=dict(threadId=thread, turn=dict(id=turn, status="completed")))
