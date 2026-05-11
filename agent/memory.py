#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
对话记忆管理 - 维护多轮对话上下文
"""
import os
import json
from datetime import datetime

class ConversationMemory:
    """对话记忆管理器"""
    
    def __init__(self, max_history=10):
        self.history = []
        self.max_history = max_history
        self.context = {}
    
    def add_user_message(self, message):
        """添加用户消息"""
        self.history.append({
            'role': 'user',
            'content': message,
            'timestamp': datetime.now().isoformat()
        })
        self._trim_history()
    
    def add_ai_message(self, message):
        """添加AI回复"""
        self.history.append({
            'role': 'assistant',
            'content': message,
            'timestamp': datetime.now().isoformat()
        })
        self._trim_history()
    
    def _trim_history(self):
        """修剪历史记录"""
        if len(self.history) > self.max_history:
            self.history = self.history[-self.max_history:]
    
    def get_context(self):
        """获取对话上下文"""
        if not self.history:
            return ""
        
        context_parts = []
        for msg in self.history[-5:]:  # 最近5轮对话
            role = "用户" if msg['role'] == 'user' else "AI"
            context_parts.append(f"{role}: {msg['content'][:200]}")
        
        return "\n".join(context_parts)
    
    def clear(self):
        """清空记忆"""
        self.history = []
        self.context = {}
    
    def get_last_question(self):
        """获取上一个问题"""
        for msg in reversed(self.history):
            if msg['role'] == 'user':
                return msg['content']
        return None
    
    def get_conversation_turns(self):
        """获取对话轮次"""
        user_count = sum(1 for msg in self.history if msg['role'] == 'user')
        return user_count

class ScriptMemoryManager:
    """剧本记忆管理器 - 持久化存储"""
    
    def __init__(self, memory_dir=None):
        if memory_dir is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            memory_dir = os.path.join(base_dir, '.memory')
        
        self.memory_dir = memory_dir
        os.makedirs(memory_dir, exist_ok=True)
    
    def save_script_summary(self, script_name, summary):
        """保存剧本摘要"""
        summary_file = os.path.join(self.memory_dir, f"{script_name}_summary.json")
        
        data = {
            'script_name': script_name,
            'summary': summary,
            'updated_at': datetime.now().isoformat()
        }
        
        with open(summary_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def load_script_summary(self, script_name):
        """加载剧本摘要"""
        summary_file = os.path.join(self.memory_dir, f"{script_name}_summary.json")
        
        if not os.path.exists(summary_file):
            return None
        
        try:
            with open(summary_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return data.get('summary')
        except:
            return None
    
    def list_summaries(self):
        """列出所有已保存的摘要"""
        summaries = []
        
        for filename in os.listdir(self.memory_dir):
            if filename.endswith('_summary.json'):
                script_name = filename.replace('_summary.json', '')
                summary = self.load_script_summary(script_name)
                summaries.append({
                    'script_name': script_name,
                    'summary': summary
                })
        
        return summaries

if __name__ == '__main__':
    # 测试
    memory = ConversationMemory()
    memory.add_user_message("角色有哪些？")
    memory.add_ai_message("剧本中有5个主要角色。")
    memory.add_user_message("谁是凶手？")
    
    print("对话历史:")
    for msg in memory.history:
        print(f"  {msg['role']}: {msg['content']}")
    
    print(f"\n上下文:\n{memory.get_context()}")
