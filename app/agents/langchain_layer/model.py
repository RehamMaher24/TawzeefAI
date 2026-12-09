"""Local LLM through Ollama (needs `pip install langchain-ollama` and a running Ollama)."""


def get_model():
    from langchain_ollama import ChatOllama

    return ChatOllama(
        model="qwen3-cpu",
        reasoning=False,
    )
