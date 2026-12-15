# 0004: The LLM layer: one interface, Claude and a local model

- **Status:** accepted
- **Date:** 2026-12-15
- **Milestone:** M3

## Context

The planner (M4) is an agent: a model that reads offers, the season and the pantry
through tools and hands back a week of meals. Claude is the main model. A local model in
Ollama runs the same task as a visible experiment, so the two can be compared on cost,
speed and quality. The layer between the planner and the models decides how fair that
comparison is, how the plan comes back, and what can be tested without a network.

## Decisions

1. **Our own small interface, not a framework.** `ChatModel` has one method,
   `complete(system, messages, tools)`, and returns a `Reply`. Messages, tool calls,
   tool results and token usage are our own types (`llm/types.py`), and each backend
   translates them to and from its API. Planner code never imports a vendor SDK. A
   framework (LangChain, LiteLLM, pydantic-ai) would save that translation code but
   hide exactly the mechanics this project is meant to show.

   Claude returns thinking blocks that must be sent back unchanged in later turns. A
   turn therefore keeps the backend's own copy (`AssistantMessage.raw`), which that
   backend replays; any other backend rebuilds the turn from its text and tool calls.

2. **Tools are described by Pydantic models.** One model gives the JSON schema the LLM
   sees, validation of the arguments it sends back, and a typed object for the code
   that runs the tool. Invalid arguments raise `ToolArgumentsError`, whose message is
   written to be returned to the model so it can correct itself.

3. **The plan will come back through a final `submit_plan` tool** (built in M4), with
   strict schemas on Claude so the arguments always match. Its validation can check
   content as well as shape (an offer that does not exist, a day without dinner) and
   send the errors back, which a JSON response format alone cannot. New Claude models
   cannot be forced to call a particular tool, so the loop reminds the model if it
   answers with text instead. Structured output (a JSON schema that constrains
   generation) is kept in reserve for local models that handle tools poorly.

4. **Claude Haiku 5.5 is the default model.** It costs $0.10 / $0.50 per million input
   / output tokens, a fraction of Sonnet or Opus, which matters for a plan made every
   week. The model is a setting, and evals will show whether a larger one plans
   noticeably better.

5. **Every call is logged in SQLite** (`llm_call`): backend, model, purpose, tokens by
   kind, time and cost. `LoggedModel` wraps any model, so backends know nothing about
   the log. Costs are computed in code from a price table (`llm/pricing.py`), never by
   a model. `gusteau llm usage` shows the totals.

6. **Tests never call a model.** `FakeModel` answers with scripted replies and records
   what it was asked, for testing the agent loop. Each backend's translation is tested
   against hand-built API responses. Calls to real models are opt-in tests that are
   skipped unless a key or a running Ollama is available, and never run in CI. Recorded
   responses (VCR cassettes) were rejected: they go stale when an API changes and could
   end up committing data.

7. **Ollama is called through its HTTP API with httpx**, not through the `ollama`
   package. The package rebuilds tool schemas with its own models and silently drops
   nested objects, unions (`anyOf`) and references (`$ref`), so a tool like
   `submit_plan` would reach the model without most of its schema. Posting to
   `/api/chat` sends the schema as it is, and httpx is already a dependency. The
   context size is set explicitly (32k tokens by default), because Ollama's default is a
   few thousand tokens and it drops older text without warning. The default local model,
   `qwen3.5:4b`, can call tools and runs on a laptop without a graphics card.

## Consequences

- Adding a backend means writing one translation module; the planner does not change.
- The comparison between models is fair: same prompts, same tools, same validation,
  same log.
- Our types are a lowest common denominator. Features only one API has (Claude's prompt
  caching, Ollama's context size) stay inside that backend.
