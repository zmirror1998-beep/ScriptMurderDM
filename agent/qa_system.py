#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
问答系统 - 基于已识别的剧本内容进行问答
"""
import os
import re
import glob
import json
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_LIST_DIR = os.path.join(BASE_DIR, '剧本列表')

# 尝试导入LLM客户端
try:
    from agent.llm_client import get_llm_client
    LLM_AVAILABLE = True
except ImportError:
    LLM_AVAILABLE = False

class QASystem:
    """剧本问答系统 - 支持LLM"""
    
    def __init__(self):
        self.current_script = None
        self.script_content = {}
        self.script_index = {}
        self.use_llm = False
        self.llm_client = None
        self.conversation_history = []
        
        # 尝试初始化LLM
        if LLM_AVAILABLE:
            try:
                self.llm_client = get_llm_client()
                self.use_llm = self.llm_client.is_configured()
            except:
                pass
    
    def set_use_llm(self, use_llm: bool):
        """设置是否使用LLM"""
        if use_llm and not self.llm_client:
            if LLM_AVAILABLE:
                self.llm_client = get_llm_client()
        self.use_llm = use_llm and (self.llm_client.is_configured() if self.llm_client else False)
    
    def load_script(self, script_name):
        """加载剧本内容"""
        self.current_script = script_name
        result_dir = os.path.join(SCRIPT_LIST_DIR, script_name, '分析结果')
        
        if not os.path.exists(result_dir):
            raise FileNotFoundError(f"剧本分析结果目录不存在: {result_dir}")
        
        self.script_content = {}
        self.script_index = defaultdict(list)
        
        # 读取所有OCR结果文件（包括txt和md）
        txt_files = glob.glob(os.path.join(result_dir, '**', '*.txt'), recursive=True)
        md_files = glob.glob(os.path.join(result_dir, '**', '*.md'), recursive=True)
        all_files = txt_files + md_files
        
        for txt_file in all_files:
            try:
                with open(txt_file, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                # 按文件组织内容
                rel_path = os.path.relpath(txt_file, result_dir)
                self.script_content[rel_path] = content
                
                # 建立关键词索引
                self._build_index(content, rel_path)
                
            except Exception as e:
                print(f"读取文件出错 {txt_file}: {e}")
        
        print(f"已加载 {len(self.script_content)} 个文档")
    
    def _build_index(self, content, source):
        """构建关键词索引"""
        # 提取关键词（人名、名词等）
        words = re.findall(r'[\u4e00-\u9fa5]{2,}', content)
        
        for word in set(words):
            if len(word) >= 2:
                self.script_index[word].append(source)
    
    def reload(self):
        """重新加载剧本列表"""
        self.current_script = None
        self.script_content = {}
        self.script_index = {}
        self.conversation_history = []
        # 重新初始化LLM
        if LLM_AVAILABLE:
            try:
                self.llm_client = get_llm_client()
                self.use_llm = self.llm_client.is_configured()
            except:
                pass
    
    def find_relevant_content(self, question):
        """查找与问题相关的内容"""
        # 提取问题中的关键词
        keywords = self._extract_keywords(question)
        
        relevant_files = defaultdict(int)
        
        for keyword in keywords:
            # 查找包含关键词的文件
            for word, sources in self.script_index.items():
                if keyword in word or word in keyword:
                    for source in sources:
                        relevant_files[source] += 1
        
        # 按相关性排序
        sorted_files = sorted(relevant_files.items(), key=lambda x: x[1], reverse=True)
        
        return sorted_files[:5]  # 返回前5个最相关的文件
    
    def _extract_keywords(self, text):
        """提取关键词"""
        # 提取中文字符序列
        words = re.findall(r'[\u4e00-\u9fa5]+', text)
        # 过滤太短的词
        return [w for w in words if len(w) >= 2]
    
    def generate_answer(self, question, relevant_content):
        """基于相关内容生成回答"""
        if not relevant_content:
            return self._generate_no_answer_response(question)
        
        # 收集相关内容
        context_parts = []
        for rel_path, score in relevant_content:
            if rel_path in self.script_content:
                content = self.script_content[rel_path]
                # 截取前1000字作为上下文
                if len(content) > 1000:
                    content = content[:1000] + "..."
                context_parts.append(f"[来源: {rel_path}]\n{content}")
        
        context = "\n\n".join(context_parts)
        
        # 分析问题类型并生成回答
        answer = self._analyze_and_answer(question, context)
        
        return answer
    
    def _analyze_and_answer(self, question, context):
        """分析问题并生成回答"""
        question_lower = question.lower()
        context_preview = context[:500] if len(context) > 500 else context
        
        # 问题类型分析
        if any(k in question for k in ['是谁', '角色', '人物', '人物介绍']):
            return self._answer_about_character(question, context)
        elif any(k in question for k in ['时间', '几点', '什么时候']):
            return self._answer_about_time(question, context)
        elif any(k in question for k in ['地点', '在哪里', '场所']):
            return self._answer_about_location(question, context)
        elif any(k in question for k in ['做了', '行动', '干了']):
            return self._answer_about_action(question, context)
        elif any(k in question for k in ['是什么', '剧情', '故事']):
            return self._answer_about_plot(question, context)
        elif any(k in question for k in ['线索', '证据', '卡牌']):
            return self._answer_about_clue(question, context)
        elif any(k in question for k in ['为什么', '原因']):
            return self._answer_about_reason(question, context)
        else:
            return self._general_answer(question, context)
    
    def _answer_about_character(self, question, context):
        """回答关于角色的问题"""
        keywords = self._extract_keywords(question)
        
        # 在上下文中搜索人物信息
        for keyword in keywords:
            pattern = rf'{keyword}[^，。,\n]{{0,50}}'
            matches = re.findall(pattern, context)
            if matches:
                return f"关于「{keyword}」的信息：\n\n" + "\n".join(matches[:3])
        
        return f"在剧本中没有找到关于「{'」「'.join(keywords)}」的详细信息。"
    
    def _answer_about_time(self, question, context):
        """回答关于时间的问题"""
        time_patterns = [
            r'\d{1,2}时\d{0,2}分?',
            r'第[一二三四五六七八九十\d]+天',
            r'星期[一二三四五六日]',
            r'\d+年\d+月\d+日',
            r'案发当[天日早晚]'
        ]
        
        for pattern in time_patterns:
            matches = re.findall(pattern, context)
            if matches:
                return f"在剧本中提到的时间：\n\n" + "\n".join(set(matches))
        
        return "在剧本中没有找到明确的 时间 信息。"
    
    def _answer_about_location(self, question, context):
        """回答关于地点的问题"""
        location_keywords = ['在', '来到', '去了', '位于', '地点']
        
        for kw in location_keywords:
            pattern = rf'[\u4e00-\u9fa5]{{0,10}}{kw}[\u4e00-\u9fa5]+'
            matches = re.findall(pattern, context)
            if matches:
                return f"剧本中提到的地点信息：\n\n" + "\n".join(matches[:5])
        
        return "在剧本中没有找到明确的 地点 信息。"
    
    def _answer_about_action(self, question, context):
        """回答关于行动的问题"""
        keywords = self._extract_keywords(question)
        
        if keywords:
            for keyword in keywords:
                pattern = rf'{keyword}[^。\n]{{0,100}}'
                matches = re.findall(pattern, context)
                if matches:
                    return f"关于「{keyword}」的行为：\n\n" + "\n".join(matches[:3])
        
        return "我没有找到相关的行为描述。"
    
    def _answer_about_plot(self, question, context):
        """回答关于剧情的问题"""
        # 提取主要剧情段落
        paragraphs = context.split('\n')
        main_paragraphs = [p for p in paragraphs if len(p) > 50][:5]
        
        if main_paragraphs:
            return "根据剧本内容，主要剧情如下：\n\n" + "\n\n".join(main_paragraphs)
        
        return "剧本内容较短，无法提取完整剧情信息。"
    
    def _answer_about_clue(self, question, context):
        """回答关于线索的问题"""
        clue_keywords = ['线索', '证据', '发现', '找到']
        
        for kw in clue_keywords:
            pattern = rf'{kw}[^。\n]{{0,100}}'
            matches = re.findall(pattern, context)
            if matches:
                return f"剧本中的线索/证据：\n\n" + "\n".join(matches[:5])
        
        return "在剧本中没有找到明确的线索信息。"
    
    def _answer_about_reason(self, question, context):
        """回答关于原因的问题"""
        reason_keywords = ['因为', '所以', '由于', '为了', '原因', '目的']
        
        for kw in reason_keywords:
            pattern = rf'[^。\n]*{kw}[^。\n]+'
            matches = re.findall(pattern, context)
            if matches:
                return f"可能的原因：\n\n" + "\n".join(matches[:3])
        
        return "在剧本中没有找到明确的 原因 描述。"
    
    def _general_answer(self, question, context):
        """通用回答"""
        keywords = self._extract_keywords(question)
        
        if keywords:
            # 搜索包含关键词的段落
            results = []
            for keyword in keywords:
                for content in self.script_content.values():
                    if keyword in content:
                        # 找到包含关键词的段落
                        idx = content.find(keyword)
                        start = max(0, idx - 50)
                        end = min(len(content), idx + 100)
                        snippet = content[start:end]
                        if keyword in snippet:
                            results.append(snippet)
            
            if results:
                return f"根据剧本内容，我找到以下相关信息：\n\n" + "\n\n---\n\n".join(results[:3])
        
        return self._generate_no_answer_response(question)
    
    def _generate_no_answer_response(self, question):
        """生成无法回答时的回复"""
        responses = [
            "抱歉，我在当前剧本中没有找到与这个问题直接相关的内容。\n\n"
            "您可以尝试：\n"
            "1. 换一种方式描述您的问题\n"
            "2. 确认剧本是否已正确OCR识别\n"
            "3. 询问剧本中的其他内容",
            
            "这个问题在剧本中没有明确记载。\n\n"
            "建议您：\n"
            "1. 查看剧本原文获取更多细节\n"
            "2. 尝试询问其他方面的问题",
            
            "当前剧本中没有找到相关信息。\n\n"
            "也许您可以问问：\n"
            "- 角色介绍\n"
            "- 剧情梗概\n"
            "- 具体线索"
        ]
        import random
        return random.choice(responses)
    
    def _get_full_context(self, max_length=100000):
        """获取完整的剧本上下文 - 读取所有分析结果文件"""
        if not self.script_content:
            return ""
        
        # 按目录优先级排序：剧本 > 线索卡 > 卡牌 > 音频 > a4
        priority_map = {
            '剧本': 100,
            '诡计': 90,
            '线索': 80,
            '卡牌': 70,
            '卡': 60,
            '音频': 50,
            'a4': 40,
        }
        
        context_parts = []
        for rel_path, content in self.script_content.items():
            # 根据路径确定优先级
            priority = 1
            for key, p in priority_map.items():
                if key in rel_path:
                    priority = p
                    break
            context_parts.append((rel_path, content, priority))
        
        # 按优先级排序（优先读剧本内容）
        context_parts.sort(key=lambda x: x[2], reverse=True)
        
        # 合并所有内容（不限制长度）
        full_text = ""
        file_count = 0
        for rel_path, content, _ in context_parts:
            full_text += f"\n\n=== {rel_path} ===\n\n{content}"
            file_count += 1
        
        print(f"[DEBUG] 已加载 {file_count} 个文件，总计 {len(full_text)} 字符")
        
        return full_text[:max_length] if max_length > 0 else full_text
    
    def _ask_with_llm(self, question, context):
        """使用LLM进行问答"""
        # 构建对话历史（最近3轮）
        history_msgs = []
        for i, (q, a) in enumerate(self.conversation_history[-3:]):
            history_msgs.append({'role': 'user', 'content': q})
            history_msgs.append({'role': 'assistant', 'content': a})
        
        # 根据模型确定最大上下文长度（Claude Sonnet 4 支持约 200K tokens ≈ 50万字符）
        # 为了保险，使用 15万字符
        max_context = 150000
        actual_context = context[:max_context] if len(context) > max_context else context
        
        print(f"[DEBUG] 上下文长度: {len(actual_context):,} 字符 (原始: {len(context):,} 字符)")
        
        # 构建增强的系统提示
        enhanced_system = f"""你是剧本杀问答助手。请严格遵循以下规则：

规则1：只能使用下方提供的剧本内容回答问题
规则2：如果剧本中没有答案，明确说"抱歉，剧本中没有提供这个信息"
规则3：禁止编造、推测、添加剧本中没有的内容
规则4：禁止从网上搜索或使用外部知识
规则5：玩家问什么角色的事，只能说该角色被公开的信息

下方是剧本内容（完整内容约 {len(context):} 字符）：
{actual_context}

请只根据以上剧本内容回答问题。"""
        
        # 构建消息
        messages = [{'role': 'user', 'content': enhanced_system}]
        messages.extend(history_msgs)
        messages.append({'role': 'user', 'content': question})
        
        try:
            answer = self.llm_client.chat(messages)
        except Exception as e:
            print(f"[QASystem] LLM调用失败: {e}")
            # 回退到规则匹配
            relevant = self.find_relevant_content(question)
            answer = self.generate_answer(question, relevant)
        
        # 保存到对话历史
        self.conversation_history.append((question, answer))
        
        return answer
    
    def ask(self, question, memory=None):
        """问答接口"""
        if not self.current_script:
            return "❌ 请先选择一个剧本"
        
        # 收集剧本全文内容作为上下文
        full_context = self._get_full_context()
        
        if not full_context:
            return self._no_answer_response()
        
        # 如果启用了LLM且已配置，优先使用LLM
        if self.use_llm and self.llm_client and self.llm_client.is_configured():
            try:
                return self._ask_with_llm(question, full_context)
            except Exception as e:
                print(f"[QASystem] LLM调用失败，回退到规则匹配: {e}")
        
        # 使用规则匹配
        relevant = self.find_relevant_content(question)
        answer = self.generate_answer(question, relevant)
        
        # 保存到对话历史
        self.conversation_history.append((question, answer))
        
        # 如果有对话历史，可以加入上下文
        if memory and len(memory.history) > 0:
            history_context = memory.get_context()
            if history_context:
                answer = f"[基于之前的对话]\n{answer}"
        
        return answer

if __name__ == '__main__':
    qa = QASystem()
    scripts = glob.glob(os.path.join(SCRIPT_LIST_DIR, '*'))
    if scripts:
        script_name = os.path.basename(scripts[0])
        print(f"加载剧本: {script_name}")
        qa.load_script(script_name)
        
        # 测试问答
        question = "角色有哪些"
        answer = qa.ask(question)
        print(f"\nQ: {question}\nA: {answer}")
