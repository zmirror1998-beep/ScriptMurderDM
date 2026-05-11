#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
大模型客户端 - 支持多种LLM服务
"""
import os
import json
import time
import requests
from typing import Optional, List, Dict, Any

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(BASE_DIR, 'agent', 'llm_config.json')


class LLMClient:
    """统一的大模型客户端"""
    
    def __init__(self, config_file: str = None):
        self.config_file = config_file or CONFIG_FILE
        self.config = self._load_config()
        self.provider = self.config.get('provider', 'zhipu')
        self.timeout = self.config.get('timeout', 60)
        self.max_tokens = self.config.get('max_tokens', 2000)
        self.temperature = self.config.get('temperature', 0.7)
        self.system_prompt = self.config.get('system_prompt', '')
        
    def _load_config(self) -> Dict:
        """加载配置"""
        if os.path.exists(self.config_file):
            with open(self.config_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}
    
    def save_config(self):
        """保存配置"""
        with open(self.config_file, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, ensure_ascii=False, indent=4)
    
    def set_provider(self, provider: str):
        """设置提供商"""
        self.provider = provider
        self.config['provider'] = provider
        self.save_config()
    
    def update_api_key(self, provider: str, api_key: str, **kwargs):
        """更新API密钥"""
        if 'providers' not in self.config:
            self.config['providers'] = {}
        if provider not in self.config['providers']:
            self.config['providers'][provider] = {}
        
        self.config['providers'][provider]['api_key'] = api_key
        for k, v in kwargs.items():
            self.config['providers'][provider][k] = v
        
        self.config['provider'] = provider
        self.save_config()
    
    def get_provider_config(self) -> Dict:
        """获取当前提供商配置"""
        providers = self.config.get('providers', {})
        return providers.get(self.provider, {})
    
    def is_configured(self) -> bool:
        """检查是否已配置"""
        if not self.config.get('enabled', False):
            return False
        
        provider_config = self.get_provider_config()
        api_key = provider_config.get('api_key', '')
        
        # Ollama 本地模型不需要API key
        if self.provider == 'ollama':
            return True
        return bool(api_key)
    
    def chat(self, messages: List[Dict], model: str = None) -> str:
        """调用大模型"""
        if not self.is_configured():
            raise ValueError(f"LLM未配置，请先配置 {self.provider} 的API密钥")
        
        provider_config = self.get_provider_config()
        model = model or provider_config.get('model', '')
        
        if self.provider == 'openai':
            return self._call_openai(messages, model, provider_config)
        elif self.provider == 'anthropic':
            return self._call_anthropic(messages, model, provider_config)
        elif self.provider == 'zhipu':
            return self._call_zhipu(messages, model, provider_config)
        elif self.provider == 'baidu':
            return self._call_baidu(messages, model, provider_config)
        elif self.provider == 'dashscope':
            return self._call_dashscope(messages, model, provider_config)
        elif self.provider == 'ollama':
            return self._call_ollama(messages, model, provider_config)
        elif self.provider == 'deepseek':
            return self._call_deepseek(messages, model, provider_config)
        else:
            raise ValueError(f"不支持的提供商: {self.provider}")
    
    def _call_openai(self, messages: List[Dict], model: str, config: Dict) -> str:
        """调用 OpenAI API"""
        api_key = config.get('api_key')
        base_url = config.get('base_url', 'https://api.openai.com/v1')
        
        headers = {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json'
        }
        
        payload = {
            'model': model,
            'messages': messages,
            'temperature': self.temperature,
            'max_tokens': self.max_tokens
        }
        
        response = requests.post(
            f'{base_url}/chat/completions',
            headers=headers,
            json=payload,
            timeout=self.timeout
        )
        
        if response.status_code != 200:
            raise Exception(f"OpenAI API错误: {response.status_code} - {response.text}")
        
        result = response.json()
        return result['choices'][0]['message']['content']
    
    def _call_anthropic(self, messages: List[Dict], model: str, config: Dict) -> str:
        """调用 Anthropic (Claude) API - 兼容 aicoding.sh"""
        api_key = config.get('api_key')
        base_url = config.get('base_url', 'https://api.anthropic.com')
        
        headers = {
            'x-api-key': api_key,
            'Content-Type': 'application/json',
            'anthropic-version': '2023-06-01',
            'anthropic-dangerous-direct-browser-access': 'true'
        }
        
        # 分离system消息和对话消息
        system_content = ''
        chat_messages = []
        
        for msg in messages:
            if msg.get('role') == 'system':
                system_content = msg.get('content', '')
            else:
                role = 'user' if msg.get('role') == 'user' else 'assistant'
                chat_messages.append({'role': role, 'content': msg.get('content', '')})
        
        # 构建请求
        payload = {
            'model': model,
            'messages': chat_messages,
            'temperature': self.temperature,
            'max_tokens': self.max_tokens
        }
        
        if system_content:
            payload['system'] = system_content
        
        response = requests.post(
            f'{base_url}/v1/messages',
            headers=headers,
            json=payload,
            timeout=self.timeout
        )
        
        if response.status_code != 200:
            raise Exception(f"Anthropic API错误: {response.status_code} - {response.text}")
        
        result = response.json()
        return result['content'][0]['text']
    
    def _call_zhipu(self, messages: List[Dict], model: str, config: Dict) -> str:
        """调用智谱GLM API"""
        api_key = config.get('api_key')
        base_url = config.get('base_url', 'https://open.bigmodel.cn/api/paas/v4')
        
        headers = {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json'
        }
        
        payload = {
            'model': model,
            'messages': messages,
            'temperature': self.temperature,
            'max_tokens': self.max_tokens
        }
        
        response = requests.post(
            f'{base_url}/chat/completions',
            headers=headers,
            json=payload,
            timeout=self.timeout
        )
        
        if response.status_code != 200:
            raise Exception(f"智谱API错误: {response.status_code} - {response.text}")
        
        result = response.json()
        return result['choices'][0]['message']['content']
    
    def _call_baidu(self, messages: List[Dict], model: str, config: Dict) -> str:
        """调用百度文心一言 API"""
        import urllib.parse
        import urllib.request
        
        api_key = config.get('api_key')
        secret_key = config.get('secret_key')
        base_url = config.get('base_url', 'https://aip.baidubce.com')
        
        # 获取access token
        token_url = f"{base_url}/oauth/2.0/token"
        params = {
            'grant_type': 'client_credentials',
            'client_id': api_key,
            'client_secret': secret_key
        }
        
        token_response = requests.post(token_url, params=params, timeout=30)
        token_result = token_response.json()
        access_token = token_result.get('access_token')
        
        if not access_token:
            raise Exception(f"百度access_token获取失败: {token_result}")
        
        # 调用文心API
        chat_url = f"{base_url}/rpc/2.0/ai_custom/v1/wenxinworkshop/chat/completions"
        
        # 转换消息格式
        baidu_messages = []
        for msg in messages:
            role = msg.get('role', 'user')
            if role == 'system':
                role = 'user'  # 百度不支持system角色
            baidu_messages.append({'role': role, 'content': msg.get('content', '')})
        
        payload = {
            'messages': baidu_messages,
            'temperature': self.temperature
        }
        
        headers = {'Content-Type': 'application/json'}
        
        response = requests.post(
            f"{chat_url}?access_token={access_token}",
            headers=headers,
            json=payload,
            timeout=self.timeout
        )
        
        if response.status_code != 200:
            raise Exception(f"文心API错误: {response.status_code} - {response.text}")
        
        result = response.json()
        return result['result']
    
    def _call_dashscope(self, messages: List[Dict], model: str, config: Dict) -> str:
        """调用阿里通义千问 API"""
        api_key = config.get('api_key')
        base_url = config.get('base_url', 'https://dashscope.aliyuncs.com/api/v1')
        
        headers = {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json'
        }
        
        payload = {
            'model': model,
            'input': {'messages': messages},
            'parameters': {
                'temperature': self.temperature,
                'max_tokens': self.max_tokens
            }
        }
        
        response = requests.post(
            f'{base_url}/services/aigc/text-generation/generation',
            headers=headers,
            json=payload,
            timeout=self.timeout
        )
        
        if response.status_code != 200:
            raise Exception(f"通义API错误: {response.status_code} - {response.text}")
        
        result = response.json()
        return result['output']['text']
    
    def _call_ollama(self, messages: List[Dict], model: str, config: Dict) -> str:
        """调用Ollama本地模型"""
        base_url = config.get('base_url', 'http://localhost:11434/v1')
        
        # 转换消息格式
        ollama_messages = []
        for msg in messages:
            role = msg.get('role', 'user')
            if role == 'system':
                role = 'user'
            ollama_messages.append({'role': role, 'content': msg.get('content', '')})
        
        payload = {
            'model': model,
            'messages': ollama_messages,
            'stream': False
        }
        
        response = requests.post(
            f'{base_url}/chat/completions',
            json=payload,
            timeout=self.timeout
        )
        
        if response.status_code != 200:
            raise Exception(f"Ollama API错误: {response.status_code} - {response.text}")
        
        result = response.json()
        return result['choices'][0]['message']['content']
    
    def _call_deepseek(self, messages: List[Dict], model: str, config: Dict) -> str:
        """调用DeepSeek API"""
        api_key = config.get('api_key')
        base_url = config.get('base_url', 'https://api.deepseek.com/v1')
        
        headers = {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json'
        }
        
        payload = {
            'model': model,
            'messages': messages,
            'temperature': self.temperature,
            'max_tokens': self.max_tokens
        }
        
        response = requests.post(
            f'{base_url}/chat/completions',
            headers=headers,
            json=payload,
            timeout=self.timeout
        )
        
        if response.status_code != 200:
            raise Exception(f"DeepSeek API错误: {response.status_code} - {response.text}")
        
        result = response.json()
        return result['choices'][0]['message']['content']
    
    def ask(self, question: str, context: str, history: List[Dict] = None) -> str:
        """问答接口"""
        # 构建系统提示词
        system_content = self.system_prompt + f"\n\n当前剧本内容：\n{context}"
        
        messages = [{'role': 'system', 'content': system_content}]
        
        # 添加对话历史
        if history:
            for msg in history[-6:]:  # 保留最近6轮对话
                messages.append(msg)
        
        # 添加当前问题
        messages.append({'role': 'user', 'content': question})
        
        return self.chat(messages)
    
    def get_available_providers(self) -> List[Dict]:
        """获取可用的提供商列表"""
        providers = self.config.get('providers', {})
        result = []
        
        for key, value in providers.items():
            result.append({
                'id': key,
                'name': value.get('name', key),
                'configured': bool(value.get('api_key')) or key == 'ollama'
            })
        
        return result
    
    def test_connection(self) -> tuple:
        """测试连接"""
        try:
            test_messages = [{'role': 'user', 'content': '你好'}]
            response = self.chat(test_messages)
            return True, response[:100]
        except Exception as e:
            return False, str(e)


# 全局单例
_llm_client = None

def get_llm_client() -> LLMClient:
    """获取LLM客户端单例"""
    global _llm_client
    if _llm_client is None:
        _llm_client = LLMClient()
    return _llm_client


if __name__ == '__main__':
    # 测试代码
    client = LLMClient()
    
    print("=" * 50)
    print("LLM 客户端配置测试")
    print("=" * 50)
    
    # 显示可用提供商
    providers = client.get_available_providers()
    print("\n可用的大模型提供商:")
    for p in providers:
        status = "已配置" if p['configured'] else "未配置"
        print(f"  - {p['name']} ({p['id']}): {status}")
    
    # 检查当前配置
    print(f"\n当前提供商: {client.provider}")
    print(f"是否启用: {client.config.get('enabled', False)}")
    print(f"是否配置完成: {client.is_configured()}")
