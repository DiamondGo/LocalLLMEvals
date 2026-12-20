"""Versioned answer extraction. Only final content, never hidden reasoning, is graded."""

from __future__ import annotations

import re


def separate_reasoning(
    content: str, reasoning_content: str = "", *, strip: bool = True
) -> tuple[str, str]:
    """Separate protocol reasoning; strict graders must preserve final-channel whitespace."""
    thoughts = re.findall(r"<think>(.*?)</think>", content, flags=re.S)
    clean = re.sub(r"<think>.*?</think>", "", content, flags=re.S)
    if "</think>" in clean:
        before, clean = clean.rsplit("</think>", 1)
        thoughts.append(before.removeprefix("<think>"))
    if "<think>" in clean:
        before, thought = clean.split("<think>", 1)
        thoughts.append(thought)
        clean = before
    return (clean.strip() if strip else clean), reasoning_content or "\n".join(
        t.strip() for t in thoughts
    ).strip()


def boxed(text: str) -> list[str]:
    """Balanced braces preserve nested fractions, sets, and radicals."""
    result = []
    for match in re.finditer(r"\\boxed\s*\{", text):
        depth, start = 1, match.end()
        for pos in range(start, len(text)):
            char = text[pos]
            if char == "{" and (pos == 0 or text[pos - 1] != "\\"):
                depth += 1
            elif char == "}" and (pos == 0 or text[pos - 1] != "\\"):
                depth -= 1
                if depth == 0:
                    result.append(text[start:pos].strip())
                    break
    return result
