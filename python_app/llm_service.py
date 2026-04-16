import os
from openai import AsyncOpenAI
from dotenv import load_dotenv

# 加载 .env 文件中的环境变量
load_dotenv()

AVAILABLE_MODELS = {
    "grok-4": {"provider": "grok", "model_name": "grok-4-latest", "cost": 2, "desc": "Grok 4 (均衡)"},
    "grok-4-fast": {"provider": "grok", "model_name": "grok-4-1-fast-reasoning", "cost": 2, "desc": "Grok 4 Fast Reasoning"},
    "gpt-4o-mini": {"provider": "openai", "model_name": "gpt-4o-mini", "cost": 1, "desc": "GPT-4o Mini (超高性价比)"},
    "gpt-4o": {"provider": "openai", "model_name": "gpt-4o", "cost": 5, "desc": "GPT-4o (顶级旗舰, 极度聪明)"},
    "gemini-2.5-flash": {"provider": "gemini", "model_name": "gemini-2.5-flash", "cost": 1, "desc": "Gemini Flash (极速)"}
}

class LLMManager:
    """
    统一的 LLM 调用管理器 (工厂模式/策略模式)
    支持 Grok, OpenAI, Gemini
    """
    def __init__(self):
        self.clients = {}
        
        # 初始化 Grok
        grok_key = os.getenv("GROK_API_KEY")
        if grok_key:
            self.clients["grok"] = AsyncOpenAI(api_key=grok_key, base_url="https://api.x.ai/v1")
            
        # 初始化 OpenAI
        openai_key = os.getenv("OPENAI_API_KEY")
        if openai_key:
            self.clients["openai"] = AsyncOpenAI(api_key=openai_key, base_url="https://api.openai.com/v1")
            
        # 初始化 Gemini
        gemini_key = os.getenv("GEMINI_API_KEY")
        if gemini_key:
            self.clients["gemini"] = AsyncOpenAI(api_key=gemini_key, base_url="https://generativelanguage.googleapis.com/v1beta/openai/")

    async def generate_response(self, model_id: str, messages: list, max_tokens: int = 0, temperature: float = 0.3) -> tuple[str, dict]:
        """
        统一的异步生成回复方法
        """
        if model_id not in AVAILABLE_MODELS:
            return f"不支持的模型 ID: {model_id}", {}
            
        model_info = AVAILABLE_MODELS[model_id]
        provider = model_info["provider"]
        model_name = model_info["model_name"]
        
        if provider not in self.clients:
            return f"未配置 {provider.upper()} 的 API Key，请检查 .env 文件。", {}
            
        client = self.clients[provider]
        
        try:
            # 构造请求参数，不强制指定 max_tokens，让模型使用默认最大值
            # 这对于 reasoning 模型特别重要，因为它们需要消耗大量 token 用于思考
            kwargs = {
                "model": model_name,
                "messages": messages,
                "temperature": temperature
            }
            
            # 只有当 max_tokens 大于 0 时才传递
            if max_tokens > 0:
                kwargs["max_tokens"] = max_tokens
                
            response = await client.chat.completions.create(**kwargs)
            content = response.choices[0].message.content
            usage = response.usage
            usage_dict = {
                "prompt_tokens": usage.prompt_tokens if usage else 0,
                "completion_tokens": usage.completion_tokens if usage else 0,
                "total_tokens": usage.total_tokens if usage else 0
            }
            return content, usage_dict
        except Exception as e:
            return f"调用大模型 API 时发生错误: {str(e)}", {}
