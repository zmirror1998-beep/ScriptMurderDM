#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
剧本杀智能体 - Web服务
纯网页版，支持电脑和手机浏览器访问
调用大模型分析剧本内容回答问题
"""
import os
import glob
import re
from flask import Flask, render_template, request, jsonify

# ==================== 配置 ====================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_LIST_DIR = os.path.join(BASE_DIR, '剧本列表')

app = Flask(__name__)
app.secret_key = 'juben_sha_ai_agent_2024'

# 导入LLM客户端
try:
    from agent.llm_client import get_llm_client, LLMClient
    LLM_AVAILABLE = True
except ImportError:
    LLM_AVAILABLE = False
    print("[警告] LLM客户端导入失败，大模型功能不可用")

# 全局变量存储QA实例
_current_qa = None
_qa_lock = __import__('threading').Lock()

# ==================== 辅助函数 ====================

def get_script_status(script_name):
    """获取剧本处理状态"""
    result_dir = os.path.join(SCRIPT_LIST_DIR, script_name, '分析结果')
    
    if not os.path.exists(result_dir):
        return {"status": "未处理", "files": 0}
    
    txt_files = glob.glob(os.path.join(result_dir, '**', '*.txt'), recursive=True)
    md_files = glob.glob(os.path.join(result_dir, '**', '*.md'), recursive=True)
    
    total_files = len(txt_files) + len(md_files)
    if total_files > 0:
        return {"status": "已处理", "files": total_files}
    
    return {"status": "未处理", "files": 0}

def get_all_scripts():
    """获取所有剧本列表"""
    if not os.path.exists(SCRIPT_LIST_DIR):
        return []
    
    scripts = []
    for name in os.listdir(SCRIPT_LIST_DIR):
        path = os.path.join(SCRIPT_LIST_DIR, name)
        if os.path.isdir(path):
            status = get_script_status(name)
            scripts.append({
                "name": name,
                "status": status["status"],
                "files": status["files"]
            })
    
    return sorted(scripts, key=lambda x: x["name"])

# ==================== 增强版QA系统 ====================

class SimpleQA:
    """问答系统 - 调用大模型分析剧本内容回答问题"""
    
    def __init__(self):
        self.current_script = None
        self.script_content = {}      # 存储剧本内容
        self.clue_content = {}        # 存储线索内容
        self.full_context = ""        # 合并的完整上下文
        self.llm_client = None        # LLM客户端
        self.conversation_history = []  # 对话历史
    
    def init_llm(self):
        """初始化LLM客户端"""
        if not LLM_AVAILABLE:
            return False
        try:
            self.llm_client = get_llm_client()
            return self.llm_client.is_configured()
        except Exception as e:
            print(f"[SimpleQA] LLM初始化失败: {e}")
            return False
    
    def load_script(self, script_name):
        """加载剧本内容"""
        self.current_script = script_name
        result_dir = os.path.join(SCRIPT_LIST_DIR, script_name, '分析结果')
        
        if not os.path.exists(result_dir):
            raise FileNotFoundError(f"剧本分析结果目录不存在: {result_dir}")
        
        self.script_content = {}
        self.clue_content = {}
        self.full_context = ""
        
        # 读取所有分析结果文件
        txt_files = glob.glob(os.path.join(result_dir, '**', '*.txt'), recursive=True)
        md_files = glob.glob(os.path.join(result_dir, '**', '*.md'), recursive=True)
        all_files = txt_files + md_files
        
        print(f"[SimpleQA] 找到 {len(all_files)} 个文件")
        
        context_parts = []
        
        for file_path in all_files:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                if not content.strip():
                    continue
                
                rel_path = os.path.relpath(file_path, result_dir)
                
                # 区分剧本内容和线索内容
                if '线索' in rel_path or 'clue' in rel_path.lower():
                    self.clue_content[rel_path] = content
                else:
                    self.script_content[rel_path] = content
                
                # 构建完整上下文，标注来源
                file_label = self._format_source(rel_path)
                context_parts.append(f"【{file_label}】\n{content}")
                
            except Exception as e:
                print(f"[SimpleQA] 读取文件出错 {file_path}: {e}")
        
        # 合并所有内容
        self.full_context = "\n\n" + "="*50 + "\n\n".join(context_parts)
        
        print(f"[SimpleQA] 已加载 {len(self.script_content)} 个剧本文档, {len(self.clue_content)} 个线索文档")
        
        # 初始化LLM
        self.init_llm()
    
    def _format_source(self, path):
        """格式化来源路径为易读形式"""
        name = os.path.basename(path)
        if name.endswith('.txt') or name.endswith('.md'):
            name = name[:-4]
        return name
    
    def ask(self, question):
        """问答 - 调用大模型分析剧本内容回答"""
        if not self.current_script:
            return "请先选择一个剧本"
        
        if not self.full_context:
            return "剧本内容未加载，请重新选择剧本"
        
        # 检查LLM是否可用
        if not self.llm_client or not self.llm_client.is_configured():
            return "大模型未配置，请检查LLM设置"
        
        try:
            # 构建对话历史（最近3轮）
            history_msgs = []
            for q, a in self.conversation_history[-3:]:
                history_msgs.append({'role': 'user', 'content': q})
                history_msgs.append({'role': 'assistant', 'content': a})
            
            # 构建系统提示词
            # 上下文限制提升到 150000 字符（Claude Sonnet 4 支持约 200K tokens）
            max_context = 150000
            actual_context = self.full_context[:max_context] if len(self.full_context) > max_context else self.full_context
            
            print(f"[SimpleQA] 上下文长度: {len(actual_context):,} 字符 (原始: {len(self.full_context):,} 字符)")
            
            system_prompt = f"""你是一个严格的剧本杀DM助手。

你将获得一个剧本杀游戏的完整剧本内容和线索信息。请仔细阅读并理解这些内容。

回答规则：
1. 只能使用提供的剧本内容回答问题，绝不添加剧本外的信息
2. 如果剧本中没有明确提到答案，明确说"抱歉，剧本中没有提供这个信息"
3. 禁止编造、推测、从网上搜索内容
4. 玩家问什么角色的事，只能说该角色被公开的信息
5. 始终使用中文回答
6. 如果涉及凶手指控等关键问题，可以引导玩家去查看线索

下方是剧本内容（完整内容约 {len(self.full_context):,} 字符）：
{actual_context}

请仔细阅读上述剧本内容，然后回答用户的问题。"""
            
            # 构建消息
            messages = [{'role': 'user', 'content': system_prompt}]
            messages.extend(history_msgs)
            messages.append({'role': 'user', 'content': question})
            
            # 调用大模型
            answer = self.llm_client.chat(messages)
            
            # 保存到对话历史
            self.conversation_history.append((question, answer))
            
            return answer
            
        except Exception as e:
            print(f"[SimpleQA] 大模型调用失败: {e}")
            return f"抱歉，大模型调用失败：{str(e)}\n\n请检查网络连接或API配置。"

# ==================== Flask路由 ====================

@app.route('/')
def index():
    """主页"""
    return render_template('index.html')

@app.route('/api/scripts')
def api_scripts():
    """获取剧本列表"""
    scripts = get_all_scripts()
    return jsonify(scripts)

@app.route('/api/stats')
def api_stats():
    """获取统计信息"""
    scripts = get_all_scripts()
    total = len(scripts)
    processed = sum(1 for s in scripts if s["status"] == "已处理")
    return jsonify({
        "total": total,
        "processed": processed,
        "unprocessed": total - processed
    })

@app.route('/api/load', methods=['POST'])
def api_load():
    """加载剧本"""
    global _current_qa
    
    # 获取请求数据
    data = request.get_json(silent=True)
    if not data:
        print(f"错误: 无法解析JSON数据")
        return jsonify({"success": False, "error": "请求数据格式错误"})
    
    script_name = data.get('script', '').strip()
    
    if not script_name:
        print(f"错误: 剧本名称为空, 收到的数据: {data}")
        return jsonify({"success": False, "error": "未指定剧本"})
    
    try:
        print(f"\n{'='*50}")
        print(f"正在加载剧本: {script_name}")
        print(f"{'='*50}")
        
        with _qa_lock:
            _current_qa = SimpleQA()
            _current_qa.load_script(script_name)
        
        print(f"{'='*50}")
        print(f"加载完成！")
        print(f"{'='*50}\n")
        
        return jsonify({"success": True, "message": f"已加载 {len(_current_qa.script_content)} 个文档"})
    
    except Exception as e:
        print(f"加载失败: {e}")
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/ask', methods=['POST'])
def api_ask():
    """问答"""
    global _current_qa
    
    data = request.json
    question = data.get('question')
    
    if not question:
        return jsonify({"answer": "请输入问题"})
    
    with _qa_lock:
        if not _current_qa or not _current_qa.current_script:
            return jsonify({"answer": "请先选择一个剧本并等待加载完成"})
        
        try:
            print(f"\n问题: {question}")
            answer = _current_qa.ask(question)
            print(f"回答: {answer[:100]}...")
            return jsonify({"answer": answer})
        
        except Exception as e:
            print(f"问答出错: {e}")
            return jsonify({"answer": f"抱歉，发生错误：{str(e)}"})

@app.route('/api/health')
def api_health():
    """健康检查"""
    with _qa_lock:
        llm_ready = False
        if _current_qa and _current_qa.llm_client:
            llm_ready = _current_qa.llm_client.is_configured()
        
        return jsonify({
            "status": "ok",
            "script_loaded": _current_qa.current_script if _current_qa else None,
            "script_docs": len(_current_qa.script_content) if _current_qa else 0,
            "clue_docs": len(_current_qa.clue_content) if _current_qa else 0,
            "llm_available": LLM_AVAILABLE,
            "llm_ready": llm_ready
        })

# ==================== 启动 ====================

if __name__ == '__main__':
    print("""
╔════════════════════════════════════════════╗
║       剧本杀智能体 - Web服务                 ║
╠════════════════════════════════════════════╣
║  访问地址: http://127.0.0.1:5000            ║
║  手机访问: 请确保在同一局域网，使用电脑IP   ║
╠════════════════════════════════════════════╣
║  按 Ctrl+C 停止服务                         ║
╚════════════════════════════════════════════╝
    """)
    # 禁用多线程和多进程，确保全局变量正确共享
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=False, processes=1)
