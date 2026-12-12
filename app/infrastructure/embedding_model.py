from langchain_openai import OpenAIEmbeddings

from app.config.model_config import embedding_model_config


def init_embedding_model() -> OpenAIEmbeddings:
    """
    初始化 OpenAI 兼容格式的 Embedding 模型（仅支持 OpenAI 格式 API）
    """
    return OpenAIEmbeddings(
        model=embedding_model_config.embedding_model,
        api_key=embedding_model_config.embedding_api_key,
        base_url=embedding_model_config.embedding_base_url,
        check_embedding_ctx_length=False,
    )
