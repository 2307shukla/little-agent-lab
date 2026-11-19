"""
API Integrations for Bull Agent
- Claude API for coding assistance
- Web Search API
"""

import os
import httpx
import json
import logging
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)

# ============================================
# CLAUDE API INTEGRATION
# ============================================

class ClaudeAPI:
    """Claude API client for code generation and assistance"""

    def __init__(self):
        self.api_key = os.getenv("CLAUDE_API_KEY")
        self.model = os.getenv("CLAUDE_MODEL", "claude-3-5-sonnet-20241022")
        self.base_url = "https://api.anthropic.com/v1"
        self.client = httpx.AsyncClient(
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            timeout=30.0,
        )

    async def generate_code(
        self,
        language: str,
        task: str,
        context: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate code using Claude API

        Args:
            language: Programming language (python, javascript, java, etc.)
            task: What to code (function, class, script, etc.)
            context: Optional context about the project/requirements

        Returns:
            Dict with code, explanation, and metadata
        """
        if not self.api_key:
            return {
                "error": "Claude API key not configured",
                "code": None,
                "status": "not_configured",
            }

        try:
            system_prompt = f"""You are a professional {language} code expert.
Write clean, production-ready code with:
- Proper error handling
- Clear variable names
- Comments for complex logic
- Type hints where applicable
- Best practices for {language}

Respond ONLY with the code block, no explanations."""

            user_message = f"Write {language} code for: {task}"
            if context:
                user_message += f"\n\nContext: {context}"

            response = await self.client.post(
                f"{self.base_url}/messages",
                json={
                    "model": self.model,
                    "max_tokens": 2048,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_message}],
                },
            )

            if response.status_code == 200:
                result = response.json()
                code = result["content"][0]["text"]
                return {
                    "code": code,
                    "language": language,
                    "model": self.model,
                    "status": "success",
                    "usage": {
                        "input_tokens": result.get("usage", {}).get("input_tokens"),
                        "output_tokens": result.get("usage", {}).get("output_tokens"),
                    },
                }
            else:
                logger.error(f"Claude API error: {response.status_code} - {response.text}")
                return {
                    "error": f"API returned {response.status_code}",
                    "code": None,
                    "status": "error",
                }

        except Exception as e:
            logger.error(f"Claude API exception: {str(e)}")
            return {
                "error": str(e),
                "code": None,
                "status": "exception",
            }

    async def debug_code(self, language: str, code: str) -> Dict[str, Any]:
        """Debug code and suggest fixes"""
        if not self.api_key:
            return {"error": "Claude API key not configured", "suggestions": []}

        try:
            response = await self.client.post(
                f"{self.base_url}/messages",
                json={
                    "model": self.model,
                    "max_tokens": 1024,
                    "messages": [
                        {
                            "role": "user",
                            "content": f"""Debug this {language} code and list issues:

```{language}
{code}
```

Format response as:
1. Issue 1: [description]
2. Issue 2: [description]

Then provide fixed code.""",
                        }
                    ],
                },
            )

            if response.status_code == 200:
                result = response.json()
                return {
                    "analysis": result["content"][0]["text"],
                    "status": "success",
                }
            else:
                return {"error": f"API error {response.status_code}", "analysis": None}

        except Exception as e:
            logger.error(f"Debug code exception: {str(e)}")
            return {"error": str(e), "analysis": None}

    async def close(self):
        """Close API client"""
        await self.client.aclose()


# ============================================
# WEB SEARCH INTEGRATION
# ============================================

class SearchAPI:
    """Web search integration (SearXNG or similar)"""

    def __init__(self):
        self.api_url = os.getenv("SEARCH_API_URL", "http://localhost:8888")
        self.api_key = os.getenv("SEARCH_API_KEY")
        self.client = httpx.AsyncClient(timeout=10.0)

    async def search(
        self,
        query: str,
        search_type: str = "general",
        limit: int = 5,
    ) -> Dict[str, Any]:
        """
        Perform web search

        Args:
            query: Search query
            search_type: Type of search (general, news, prices, local)
            limit: Number of results to return

        Returns:
            Dict with search results
        """
        try:
            params = {
                "q": query,
                "format": "json",
                "results": limit,
            }

            if search_type == "news":
                params["category"] = "news"
            elif search_type == "prices":
                params["category"] = "shopping"
            elif search_type == "local":
                params["category"] = "social media"

            response = await self.client.get(
                f"{self.api_url}/search",
                params=params,
                headers={"Authorization": f"Bearer {self.api_key}"} if self.api_key else {},
            )

            if response.status_code == 200:
                data = response.json()
                results = []

                for result in data.get("results", [])[:limit]:
                    results.append(
                        {
                            "title": result.get("title", ""),
                            "url": result.get("url", ""),
                            "snippet": result.get("content", ""),
                            "source": result.get("engine", "web"),
                        }
                    )

                return {
                    "query": query,
                    "results": results,
                    "count": len(results),
                    "status": "success",
                }
            else:
                logger.error(f"Search API error: {response.status_code}")
                return {
                    "error": f"Search failed: {response.status_code}",
                    "results": [],
                    "status": "error",
                }

        except Exception as e:
            logger.error(f"Search exception: {str(e)}")
            return {
                "error": str(e),
                "results": [],
                "status": "exception",
            }

    async def search_news(self, query: str, limit: int = 5) -> Dict[str, Any]:
        """Search for news"""
        return await self.search(query, search_type="news", limit=limit)

    async def search_prices(self, query: str, limit: int = 5) -> Dict[str, Any]:
        """Search for prices/products"""
        return await self.search(query, search_type="prices", limit=limit)

    async def close(self):
        """Close API client"""
        await self.client.aclose()


# ============================================
# INTEGRATION MANAGER
# ============================================

class IntegrationManager:
    """Manage all API integrations"""

    def __init__(self):
        self.claude = ClaudeAPI()
        self.search = SearchAPI()

    async def close_all(self):
        """Close all API connections"""
        await self.claude.close()
        await self.search.close()

    def health_check(self) -> Dict[str, Any]:
        """Check integration health"""
        return {
            "claude": {"configured": bool(os.getenv("CLAUDE_API_KEY"))},
            "search": {
                "configured": bool(os.getenv("SEARCH_API_URL")),
                "api_url": os.getenv("SEARCH_API_URL", "not configured"),
            },
        }


# Global integration manager instance
integrations = IntegrationManager()
