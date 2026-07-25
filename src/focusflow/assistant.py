from __future__ import annotations

import os
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv


@dataclass
class TutorMemory:
    """Ephemeral session memory; never persisted to SQLite or disk."""

    summary: str = ""
    turns: list[tuple[str, str]] = field(default_factory=list)

    @property
    def turn_count(self) -> int:
        return len(self.turns)

    def context(self) -> str:
        recent = "\n".join(f"User: {question}\nTutor: {answer}" for question, answer in self.turns)
        return f"Session summary:\n{self.summary or 'None'}\n\nRecent turns:\n{recent or 'None'}"

    def add(self, question: str, answer: str) -> None:
        self.turns.append((question, answer))

    def should_summarize(self) -> bool:
        return len(self.turns) >= 10

    def replace_with_summary(self, summary: str) -> None:
        self.summary = summary
        self.turns.clear()

    def clear(self) -> None:
        self.summary = ""
        self.turns.clear()


class StudyAssistantService:
    """Small, explicit-context boundary around the OpenAI Responses API."""

    INSTRUCTIONS = (
        "You are PomoShell's concise study tutor. When source excerpts are provided, answer only from them and cite "
        "each source by its [filename#chunk] label. If the answer is absent, say that the sources do not establish it. "
        "Without sources, have brief casual conversation only. Never invent document facts or claim that tasks or timers changed; "
        "only PomoShell's local tools may report completed task or timer actions. You may use the provided local tools "
        "only when the user explicitly asks you to manage tasks or timers. Do not call a destructive tool for a suggestion, "
        "question, or ambiguous request. When the user says to start a timer without a duration, use a 25-minute focus timer. "
        "For changes across several tasks, list tasks first whenever an exact id is not already known, then make each requested "
        "change. After a tool result, describe only the result returned by that tool."
    )

    # The model can request these actions, but never receives database access:
    # the app validates every argument and performs the mutation locally.
    TOOLS: list[dict[str, Any]] = [
        {"type": "function", "name": "list_tasks", "description": "List PomoShell tasks so you can identify an exact task id before changing it.", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}, "strict": True},
        {"type": "function", "name": "create_task", "description": "Create a task when the user explicitly asks to create one.", "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "project": {"type": ["string", "null"]}, "priority": {"type": ["integer", "null"], "minimum": 1, "maximum": 3}, "due_date": {"type": ["string", "null"]}, "tags": {"type": ["array", "null"], "items": {"type": "string"}}}, "required": ["title", "project", "priority", "due_date", "tags"], "additionalProperties": False}, "strict": True},
        {"type": "function", "name": "update_task", "description": "Edit an existing task by id. First list tasks if its id is unknown.", "parameters": {"type": "object", "properties": {"task_id": {"type": "integer"}, "title": {"type": ["string", "null"]}, "project": {"type": ["string", "null"]}, "priority": {"type": ["integer", "null"], "minimum": 1, "maximum": 3}, "due_date": {"type": ["string", "null"]}, "tags": {"type": ["array", "null"], "items": {"type": "string"}}}, "required": ["task_id", "title", "project", "priority", "due_date", "tags"], "additionalProperties": False}, "strict": True},
        {"type": "function", "name": "complete_task", "description": "Mark the specified task complete when explicitly asked.", "parameters": {"type": "object", "properties": {"task_id": {"type": "integer"}}, "required": ["task_id"], "additionalProperties": False}, "strict": True},
        {"type": "function", "name": "delete_task", "description": "Permanently delete a task only when the user explicitly asks to delete it.", "parameters": {"type": "object", "properties": {"task_id": {"type": "integer"}}, "required": ["task_id"], "additionalProperties": False}, "strict": True},
        {"type": "function", "name": "timer_status", "description": "Read the current local PomoShell timer state.", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}, "strict": True},
        {"type": "function", "name": "start_timer", "description": "Start a focus timer when explicitly requested. Link it to a task when appropriate.", "parameters": {"type": "object", "properties": {"minutes": {"type": "integer", "minimum": 1, "maximum": 240}, "task_id": {"type": ["integer", "null"]}}, "required": ["minutes", "task_id"], "additionalProperties": False}, "strict": True},
        {"type": "function", "name": "stop_timer", "description": "Stop and save the active timer when explicitly requested.", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}, "strict": True},
        {"type": "function", "name": "reset_timer", "description": "Discard the active timer without recording a session when explicitly requested.", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}, "strict": True},
    ]

    def __init__(self, env_file: str | Path | None = None) -> None:
        # Prefer a caller-supplied location, then the directory from which the
        # app is launched, then the editable project root. The final fallback
        # lets `pomoshell` work when called through PATH outside this folder.
        package_root_env = Path(__file__).resolve().parents[2] / ".env.local"
        candidates = [Path(env_file)] if env_file else [Path.cwd() / ".env.local", package_root_env]
        for candidate in candidates:
            if candidate.is_file():
                load_dotenv(candidate, override=False)
                break
        self.api_key = os.getenv("OPENAI_API_KEY", "")

    @property
    def ready(self) -> bool:
        return bool(self.api_key and self.api_key != "your_openai_api_key_here")

    def stream(self, message: str, context: dict[str, str] | None = None, sources: list[dict[str, str]] | None = None, memory: str = "", tool_handler: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None) -> Iterator[str]:
        if not self.ready:
            raise RuntimeError("Add a real OPENAI_API_KEY to .env.local to enable the Study Assistant.")
        from openai import OpenAI

        safe_context = "\n".join(f"{key}: {value}" for key, value in (context or {}).items() if value)
        excerpts = "\n\n".join(f"[{item['source']}#{item['chunk']}]\n{item['text']}" for item in (sources or []))
        prompt = f"User question:\n{message}\n\nConversation memory:\n{memory or 'No previous session turns.'}\n\nSelected PomoShell context:\n{safe_context or 'None'}\n\nReference excerpts:\n{excerpts or 'No document sources selected.'}"
        client = OpenAI(api_key=self.api_key)
        if tool_handler:
            response = client.responses.create(
                model=os.getenv("POMOSHELL_MODEL", "gpt-4.1-mini"), instructions=self.INSTRUCTIONS,
                input=prompt, tools=self.TOOLS,
            )
            # A response may request several independent local operations. Each result is
            # returned through the official function-call output channel before the model speaks.
            for _ in range(4):
                calls = [item for item in response.output if item.type == "function_call"]
                if not calls:
                    if response.output_text:
                        yield response.output_text
                    return
                outputs = []
                for call in calls:
                    try:
                        result = tool_handler(call.name, json.loads(call.arguments))
                    except Exception as error:  # Keep tool failures visible to the model, never fabricated.
                        result = {"ok": False, "error": str(error)}
                    outputs.append({"type": "function_call_output", "call_id": call.call_id, "output": json.dumps(result)})
                response = client.responses.create(
                    model=os.getenv("POMOSHELL_MODEL", "gpt-4.1-mini"), instructions=self.INSTRUCTIONS,
                    previous_response_id=response.id, input=outputs, tools=self.TOOLS,
                )
            yield "I couldn't complete the requested action because the local tool limit was reached."
            return

        stream = client.responses.create(model=os.getenv("POMOSHELL_MODEL", "gpt-4.1-mini"), instructions=self.INSTRUCTIONS, input=prompt, stream=True)
        for event in stream:
            if event.type == "response.output_text.delta":
                yield event.delta

    def summarize(self, previous_summary: str, turns: list[tuple[str, str]]) -> str:
        if not self.ready:
            return previous_summary
        from openai import OpenAI
        transcript = "\n".join(f"User: {question}\nTutor: {answer}" for question, answer in turns)
        response = OpenAI(api_key=self.api_key).responses.create(
            model=os.getenv("POMOSHELL_MODEL", "gpt-4.1-mini"),
            instructions="Summarize this study conversation for future context. Preserve learning goals, established facts, unresolved questions, and task decisions. Be concise.",
            input=f"Prior summary:\n{previous_summary or 'None'}\n\nNew turns:\n{transcript}",
        )
        return response.output_text
