"""Gemini adapter with a manual function-calling loop (automatic calling disabled).

Same shape as the Claude loop: call -> run requested functions -> send all
responses back in one turn -> repeat until the model answers with text.
"""

import copy
import logging
import time

from google.genai import errors, types

from .chat import ChatError
from .prompts import SYSTEM_PROMPT
from .tools import TOOL_SPECS, ToolExecutor

logger = logging.getLogger(__name__)


def _timeout_types() -> tuple[type[BaseException], ...]:
    """Timeout classes the SDK may raise: httpx and its httpx2 fork are unrelated hierarchies.

    A timeout is not an OSError, so it needs its own handler.
    """
    found: list[type[BaseException]] = []
    for name in ("httpx", "httpx2"):
        try:
            module = __import__(name)
        except ImportError:
            continue
        found.append(module.TimeoutException)
    return tuple(found)


_TIMEOUT_ERRORS = _timeout_types()

_LIMIT_MSG = "Sorry, I couldn't complete that request. Could you rephrase or try again?"
_EMPTY_MSG = "Sorry, I couldn't generate an answer. Please try again."
_TRANSIENT_CODES = {429, 503}  # rate limit / overloaded: retrying elsewhere can help
_COOLDOWN_SECONDS = 60.0  # skip a model this long after a transient error
_TIMEOUT_MSG = "The assistant took too long to answer. Please try again."


def _message_for_status(code: int | None) -> str:
    """Separate config errors (fix the setup, retrying won't help) from transient ones."""
    if code == 404:
        return "Model not found. Check GEMINI_MODEL in your .env."
    if code in (401, 403):
        return "The Gemini API key is invalid or lacks access. Check GEMINI_API_KEY."
    if code in _TRANSIENT_CODES:
        return "The assistant is busy right now. Please try again shortly."
    return "The assistant had a problem. Please try again."


def _gemini_schema(schema: dict) -> dict:
    """Copy without additionalProperties: not all Gemini endpoints accept it."""
    clean = copy.deepcopy(schema)
    clean.pop("additionalProperties", None)
    return clean


def _build_tool() -> types.Tool:
    return types.Tool(function_declarations=[
        types.FunctionDeclaration(
            name=s.name, description=s.description,
            parameters_json_schema=_gemini_schema(s.input_schema),
        )
        for s in TOOL_SPECS
    ])


class GeminiChatSession:
    def __init__(self, client, model: str, executor: ToolExecutor, max_iterations: int,
                 fallback_model: str | None = None, clock=time.monotonic,
                 cooldowns: dict[str, float] | None = None):
        self._client = client
        self._clock = clock
        # Pass one dict to several sessions so a model known to be down is skipped by all.
        self._cooldown_until: dict[str, float] = {} if cooldowns is None else cooldowns
        self._model = model
        # Tried in order; the fallback only kicks in on transient capacity errors.
        self._models = [model] + ([fallback_model] if fallback_model and fallback_model != model else [])
        self.last_model = model
        self._executor = executor
        self._max_iterations = max_iterations
        self._history: list[types.Content] = []
        self._config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[_build_tool()],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    def send(self, user_text: str) -> str:
        checkpoint = len(self._history)
        self._history.append(
            types.Content(role="user", parts=[types.Part.from_text(text=user_text)])
        )
        try:
            return self._run_loop()
        except errors.APIError as exc:
            del self._history[checkpoint:]
            code = getattr(exc, "code", None)
            # Google's status/message describe the failure and never contain the key.
            logger.error(
                "Gemini API error: code=%s status=%s model=%s message=%s",
                code, getattr(exc, "status", None), self.last_model, getattr(exc, "message", None),
            )
            raise ChatError(_message_for_status(code), transient=code in _TRANSIENT_CODES) from None
        except _TIMEOUT_ERRORS:
            del self._history[checkpoint:]
            raise ChatError(_TIMEOUT_MSG, transient=True) from None
        except OSError as exc:  # ConnectionError/TimeoutError are OSError subclasses
            del self._history[checkpoint:]
            logger.error("Gemini network error: %s", type(exc).__name__)
            raise ChatError("Could not reach the assistant service. Please try again.") from None

    def _run_loop(self) -> str:
        for _ in range(self._max_iterations):
            response = self._generate()
            self._track_usage(response)
            if not response.candidates or response.candidates[0].content is None:
                return _EMPTY_MSG
            self._history.append(response.candidates[0].content)  # unchanged
            calls = response.function_calls
            if not calls:
                return response.text or _EMPTY_MSG
            parts = []
            for call in calls:
                result = self._executor.execute(call.name, dict(call.args or {}))
                payload = ({"error": result.content} if result.is_error
                           else {"result": result.content})
                parts.append(types.Part.from_function_response(
                    name=call.name, response=payload))
            # Function responses go back as a user turn: the API only accepts user/model roles.
            self._history.append(types.Content(role="user", parts=parts))
        return _LIMIT_MSG

    def _generate(self):
        """Call the primary model; on 429/503 retry once on the fallback model.

        Capacity errors are transient and model-specific, so another model usually
        answers. Config errors (400/401/403/404) are re-raised: switching won't fix them.
        A model that just failed is skipped for a cooldown, so every call doesn't pay
        for a request we already expect to fail.
        """
        now = self._clock()
        available = [m for m in self._models if self._cooldown_until.get(m, 0.0) <= now]
        models = available or self._models  # all cooling down: try them anyway
        for i, model in enumerate(models):
            self.last_model = model
            started = self._clock()
            logger.info("Gemini %s request started", model)
            try:
                response = self._client.models.generate_content(
                    model=model, contents=self._history, config=self._config,
                )
                logger.info("Gemini %s answered in %.1fs", model, self._clock() - started)
                return response
            except _TIMEOUT_ERRORS:
                logger.warning("Gemini %s timed out after %.1fs", model, self._clock() - started)
                self._cooldown_until[model] = self._clock() + _COOLDOWN_SECONDS
                if i == len(models) - 1:
                    raise
            except errors.APIError as exc:
                logger.info("Gemini %s failed in %.1fs (code=%s)",
                            model, self._clock() - started, getattr(exc, "code", None))
                if getattr(exc, "code", None) not in _TRANSIENT_CODES:
                    raise
                self._cooldown_until[model] = self._clock() + _COOLDOWN_SECONDS
                if i == len(models) - 1:
                    raise
                logger.warning("Gemini %s unavailable (code=%s); falling back to %s",
                               model, exc.code, models[i + 1])
        raise AssertionError("unreachable: _models is never empty")

    def _track_usage(self, response) -> None:
        meta = getattr(response, "usage_metadata", None)
        self.usage["input_tokens"] += getattr(meta, "prompt_token_count", 0) or 0
        self.usage["output_tokens"] += getattr(meta, "candidates_token_count", 0) or 0
