"""
Ollama API client for calling gemma3:1b.
"""
import requests
from typing import Dict

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "gemma3:1b"
TIMEOUT = 360


def call_ollama(system_prompt: str, user_prompt: str) -> str:
    """
    Call Ollama API with given prompts.
    Returns the model's response text.
    """
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "options": {"temperature": 0.0},
    }

    response = requests.post(OLLAMA_URL, json=payload, timeout=TIMEOUT)
    response.raise_for_status()
    result = response.json()["message"]["content"]
    return result.strip()
