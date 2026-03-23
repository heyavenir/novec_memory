"""
LLM 클라이언트 — Ollama / OpenAI 호환 엔드포인트 공통 래퍼
"""
import json
import httpx
from asmr.config import LLM_BASE_URL, LLM_API_KEY, LLM_MODEL


async def chat(
    system: str,
    user: str,
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 2048,
) -> str:
    """비동기 chat completion. 텍스트 응답 반환."""
    url   = f"{LLM_BASE_URL.rstrip('/')}/chat/completions"
    model = model or LLM_MODEL

    payload = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system",  "content": system},
            {"role": "user",    "content": user},
        ],
    }

    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {LLM_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]


def parse_json(text: str) -> dict | list | None:
    """LLM 출력에서 JSON 안전하게 추출."""
    text = text.strip()
    # ```json ... ``` 블록 제거
    if "```" in text:
        import re
        m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if m:
            text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # 중괄호/대괄호 범위만 잘라서 재시도
        import re
        for pattern in (r"(\[[\s\S]*\])", r"(\{[\s\S]*\})"):
            m = re.search(pattern, text)
            if m:
                try:
                    return json.loads(m.group(1))
                except json.JSONDecodeError:
                    continue
    return None
