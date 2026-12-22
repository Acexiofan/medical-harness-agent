import os

from openai import OpenAI


class LLMConfigurationError(RuntimeError):
    """Raised when the model provider is not configured."""


class LLMAdapter:
    def __init__(self):
        api_key = (os.getenv("DEEPSEEK_API_KEY") or "").strip()
        if not api_key:
            raise LLMConfigurationError("DEEPSEEK_API_KEY 未配置")
        self.client = OpenAI(
            api_key=api_key,
            base_url=(os.getenv("DEEPSEEK_BASE_URL") or "https://api.deepseek.com").strip(),
            timeout=float(os.getenv("LLM_TIMEOUT_SECONDS", "90")),
            max_retries=1,
        )
        self.model = os.getenv("MODEL_NAME", "deepseek-chat")

    def _request_options(self, messages, tools=None, stream=False):
        options = {
            "model": self.model,
            "messages": messages,
            "stream": stream,
        }
        if tools:
            options["tools"] = tools
            options["tool_choice"] = "auto"
        return options

    def chat(self, messages, tools=None):
        return self.client.chat.completions.create(**self._request_options(messages, tools))

    def chat_stream(self, messages, tools=None):
        """Return the provider's incremental chat-completion stream."""
        return self.client.chat.completions.create(
            **self._request_options(messages, tools, stream=True)
        )
