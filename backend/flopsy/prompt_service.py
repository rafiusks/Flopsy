"""Prompt expansion helpers for generation requests."""

from __future__ import annotations

from collections.abc import Mapping

from flopsy.utils import expand_prompt_variables, expand_prompt_wildcards


def expand_generation_prompts(
    prompt: str,
    negative_prompt: str,
    *,
    variables: Mapping[str, list[str]] | None,
    pins: dict[str, str] | None,
    seed: int,
) -> tuple[str, str]:
    """Apply library variable and wildcard expansion for one generation."""
    if variables and ("$" in prompt or "$" in negative_prompt):
        prompt = expand_prompt_variables(prompt, variables, pins=pins or {})
        if negative_prompt:
            negative_prompt = expand_prompt_variables(
                negative_prompt, variables, pins=pins or {},
            )

    prompt = expand_prompt_wildcards(prompt, seed)
    if negative_prompt:
        negative_prompt = expand_prompt_wildcards(negative_prompt, seed ^ 0x5AFE)
    return prompt, negative_prompt
