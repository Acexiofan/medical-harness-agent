from abc import ABC, abstractmethod
from typing import Any, Dict

class BasePlugin(ABC):
    name: str
    description: str

    @abstractmethod
    def execute(self, query: str, **kwargs) -> Dict[str, Any]:
        """统一执行入口"""
        pass

    def to_tool_schema(self) -> Dict[str, Any]:
        """转换为 LLM Function Calling 标准 Schema"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "查询关键词或患者ID"}
                    },
                    "required": ["query"]
                }
            }
        }