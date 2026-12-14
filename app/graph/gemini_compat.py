"""Compatibility wrapper preserving Gemini thought_signature metadata in LangChain 0.3 / GenAI 2.1.x."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from typing import Any, Optional, Union

from google.ai.generativelanguage_v1beta.types import (
    GenerateContentRequest,
    GenerateContentResponse,
)
from google.ai.generativelanguage_v1beta.types import Tool as GoogleTool
from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult
from langchain_google_genai.chat_models import (
    ChatGoogleGenerativeAI,
    _achat_with_retry,
    _chat_with_retry,
    _FunctionDeclarationType,
    _response_to_result,
    _ToolChoiceType,
    _ToolConfigDict,
    _ToolDict,
)


def _capture_thought_signatures(
    response: GenerateContentResponse,
    result: ChatResult,
) -> None:
    """Attach Gemini-returned Part.thought_signature bytes (base64) onto AIMessage metadata."""
    candidates = getattr(response, "candidates", None) or []
    for candidate, generation in zip(candidates, result.generations):
        msg = generation.message
        if not isinstance(msg, AIMessage):
            continue
        content = getattr(candidate, "content", None)
        parts = getattr(content, "parts", None) or []
        fc_signatures: list[str | None] = []
        for part in parts:
            if getattr(part, "function_call", None):
                sig_bytes = getattr(part, "thought_signature", b"") or b""
                fc_signatures.append(
                    base64.b64encode(sig_bytes).decode("ascii") if sig_bytes else None
                )

        if any(fc_signatures):
            msg.additional_kwargs["thought_signatures"] = fc_signatures
            by_id = {
                tc["id"]: sig
                for tc, sig in zip(msg.tool_calls, fc_signatures)
                if sig and tc.get("id")
            }
            if by_id:
                msg.additional_kwargs["thought_signatures_by_id"] = by_id


def _restore_thought_signatures(
    messages: Sequence[BaseMessage],
    request: GenerateContentRequest,
) -> None:
    """Restore saved thought_signature bytes onto outgoing FunctionCall parts."""
    ai_tool_messages = [
        msg for msg in messages if isinstance(msg, AIMessage) and bool(msg.tool_calls)
    ]
    model_fc_contents = [
        content
        for content in request.contents
        if content.role == "model"
        and any(getattr(part, "function_call", None) for part in content.parts)
    ]

    for ai_msg, content in zip(ai_tool_messages, model_fc_contents):
        sigs: list[str | None] | None = ai_msg.additional_kwargs.get("thought_signatures")
        by_id: dict[str, str] = ai_msg.additional_kwargs.get("thought_signatures_by_id") or {}
        fc_parts = [part for part in content.parts if getattr(part, "function_call", None)]

        for idx, part in enumerate(fc_parts):
            sig_b64: str | None = None
            if sigs and idx < len(sigs):
                sig_b64 = sigs[idx]
            elif idx < len(ai_msg.tool_calls):
                tc_id = ai_msg.tool_calls[idx].get("id")
                if tc_id:
                    sig_b64 = by_id.get(tc_id)

            if sig_b64:
                part.thought_signature = base64.b64decode(sig_b64)


class ThoughtSignatureChatGoogleGenerativeAI(ChatGoogleGenerativeAI):
    """ChatGoogleGenerativeAI subclass that preserves Gemini thought_signature across tool calls."""

    def _prepare_request(
        self,
        messages: list[BaseMessage],
        *,
        stop: Optional[list[str]] = None,
        tools: Optional[Sequence[Union[_ToolDict, GoogleTool]]] = None,
        functions: Optional[Sequence[_FunctionDeclarationType]] = None,
        safety_settings: Optional[dict[Any, Any]] = None,
        tool_config: Optional[Union[dict, _ToolConfigDict]] = None,
        tool_choice: Optional[Union[_ToolChoiceType, bool]] = None,
        generation_config: Optional[dict[str, Any]] = None,
        cached_content: Optional[str] = None,
        **kwargs: Any,
    ) -> GenerateContentRequest:
        request = super()._prepare_request(
            messages,
            stop=stop,
            tools=tools,
            functions=functions,
            safety_settings=safety_settings,
            tool_config=tool_config,
            tool_choice=tool_choice,
            generation_config=generation_config,
            cached_content=cached_content,
            **kwargs,
        )
        _restore_thought_signatures(messages, request)
        return request

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        *,
        tools: Optional[Sequence[Union[_ToolDict, GoogleTool]]] = None,
        functions: Optional[Sequence[_FunctionDeclarationType]] = None,
        safety_settings: Optional[dict[Any, Any]] = None,
        tool_config: Optional[Union[dict, _ToolConfigDict]] = None,
        generation_config: Optional[dict[str, Any]] = None,
        cached_content: Optional[str] = None,
        tool_choice: Optional[Union[_ToolChoiceType, bool]] = None,
        **kwargs: Any,
    ) -> ChatResult:
        request = self._prepare_request(
            messages,
            stop=stop,
            tools=tools,
            functions=functions,
            safety_settings=safety_settings,
            tool_config=tool_config,
            generation_config=generation_config,
            cached_content=cached_content or self.cached_content,
            tool_choice=tool_choice,
            **kwargs,
        )
        if self.timeout is not None and "timeout" not in kwargs:
            kwargs["timeout"] = self.timeout
        if "max_retries" not in kwargs:
            kwargs["max_retries"] = self.max_retries
        response: GenerateContentResponse = _chat_with_retry(
            request=request,
            **kwargs,
            generation_method=self.client.generate_content,
            metadata=self.default_metadata,
        )
        result = _response_to_result(response)
        _capture_thought_signatures(response, result)
        return result

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        *,
        tools: Optional[Sequence[Union[_ToolDict, GoogleTool]]] = None,
        functions: Optional[Sequence[_FunctionDeclarationType]] = None,
        safety_settings: Optional[dict[Any, Any]] = None,
        tool_config: Optional[Union[dict, _ToolConfigDict]] = None,
        generation_config: Optional[dict[str, Any]] = None,
        cached_content: Optional[str] = None,
        tool_choice: Optional[Union[_ToolChoiceType, bool]] = None,
        **kwargs: Any,
    ) -> ChatResult:
        if not self.async_client:
            return await super()._agenerate(
                messages,
                stop=stop,
                run_manager=run_manager,
                tools=tools,
                functions=functions,
                safety_settings=safety_settings,
                tool_config=tool_config,
                generation_config=generation_config,
                cached_content=cached_content,
                tool_choice=tool_choice,
                **kwargs,
            )

        request = self._prepare_request(
            messages,
            stop=stop,
            tools=tools,
            functions=functions,
            safety_settings=safety_settings,
            tool_config=tool_config,
            generation_config=generation_config,
            cached_content=cached_content or self.cached_content,
            tool_choice=tool_choice,
            **kwargs,
        )
        if self.timeout is not None and "timeout" not in kwargs:
            kwargs["timeout"] = self.timeout
        if "max_retries" not in kwargs:
            kwargs["max_retries"] = self.max_retries
        response: GenerateContentResponse = await _achat_with_retry(
            request=request,
            **kwargs,
            generation_method=self.async_client.generate_content,
            metadata=self.default_metadata,
        )
        result = _response_to_result(response)
        _capture_thought_signatures(response, result)
        return result
