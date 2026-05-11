#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
剧本杀智能体 - 主程序
支持两种使用方式：
1. 已上传的剧本列表可以直接询问问题
2. 支持上传剧本列表，执行OCR转文字后询问问题
"""
import os
import sys
import json
import glob

# 添加项目根目录到路径
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

# Windows控制台编码处理
if sys.platform == 'win32':
    try:
        import codecs
        sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'replace')
        sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'replace')
    except:
        pass

from agent.ocr_processor import OCRProcessor
from agent.qa_system import QASystem
from agent.memory import ConversationMemory

SCRIPT_LIST_DIR = os.path.join(BASE_DIR, '剧本列表')
CONFIG_FILE = os.path.join(BASE_DIR, 'ocr_config.json')

def clear_screen():
    """清屏"""
    os.system('cls' if os.name == 'nt' else 'clear')

def print_banner():
    """打印标题"""
    print("""
============================================================
            剧本杀智能体 - 您的剧本问答助手
============================================================
  功能说明：
  1. 已上传的剧本列表可以直接询问问题
  2. 支持上传剧本列表，执行OCR转文字后询问问题
    """)

def list_scripts():
    """列出所有剧本及其处理状态"""
    print("\n" + "=" * 60)
    print("剧本列表")
    print("=" * 60)
    
    if not os.path.exists(SCRIPT_LIST_DIR):
        print("[错误] 剧本列表目录不存在")
        return []
    
    scripts = [d for d in os.listdir(SCRIPT_LIST_DIR) 
               if os.path.isdir(os.path.join(SCRIPT_LIST_DIR, d))]
    
    if not scripts:
        print("[错误] 暂无剧本，请先将剧本文件夹放入【剧本列表/】目录")
        return []
    
    print(f"\n{'序号':<4} {'剧本名称':<40} {'状态':<10}")
    print("-" * 60)
    
    for i, name in enumerate(sorted(scripts), 1):
        status = get_script_status(name)
        print(f"{i:<4} {name:<40} {status:<10}")
    
    print("-" * 60)
    return sorted(scripts)

def get_script_status(script_name):
    """获取剧本处理状态"""
    result_dir = os.path.join(SCRIPT_LIST_DIR, script_name, '分析结果')
    
    if not os.path.exists(result_dir):
        return "[未处理]"
    
    # 检查是否有OCR结果文件
    ocr_files = glob.glob(os.path.join(result_dir, '**', '*.txt'), recursive=True)
    if ocr_files:
        total_chars = 0
        for f in ocr_files:
            try:
                with open(f, 'r', encoding='utf-8') as fp:
                    total_chars += len(fp.read())
            except:
                pass
        return f"[已处理] {len(ocr_files)}个文件"
    
    return "[未处理]"

def scan_script(ocr_processor, script_name=None):
    """扫描/OCR处理剧本"""
    print("\n" + "=" * 60)
    print("剧本OCR识别")
    print("=" * 60)
    
    if script_name:
        # 处理指定剧本
        scripts = [script_name]
    else:
        # 让用户选择
        scripts = list_scripts()
        if not scripts:
            return
        print("\n请输入剧本序号或名称 (输入0返回): ", end="")
        choice = input().strip()
        if choice == '0':
            return
        if choice.isdigit() and 1 <= int(choice) <= len(scripts):
            scripts = [scripts[int(choice) - 1]]
        else:
            # 尝试按名称匹配
            matched = [s for s in scripts if choice in s]
            if matched:
                scripts = matched
            else:
                print(f"[错误] 未找到剧本: {choice}")
                return
    
    for script in scripts:
        print(f"\n> 正在处理: {script}")
        try:
            success, total = ocr_processor.process_script(script)
            if success > 0:
                print(f"[完成] 处理完成: {success}/{total} 文件成功")
            else:
                print("[警告] 未处理任何文件，请检查剧本目录结构")
        except Exception as e:
            print(f"[错误] 处理失败: {e}")

def fuzzy_search(query, script_list):
    """模糊搜索剧本"""
    if not query:
        return script_list
    
    query_lower = query.lower()
    results = []
    
    for script in script_list:
        # 完全包含
        if query in script:
            results.append((script, 100))
        # 忽略括号内容后匹配
        elif query in script.replace('（', '').replace('）', ''):
            results.append((script, 90))
        # 首字母匹配
        elif ''.join([c for c in script if c.isalnum()])[:len(query)].lower() == query_lower:
            results.append((script, 80))
        # 任意位置包含
        elif query_lower in script.lower():
            results.append((script, 70))
        # 模糊匹配（所有字符都在）
        elif all(c.lower() in script.lower() for c in query):
            results.append((script, 60))
    
    # 按分数排序
    results.sort(key=lambda x: x[1], reverse=True)
    return [r[0] for r in results]

def qa_session(qa_system, script_name=None):
    """问答会话"""
    print("\n" + "=" * 60)
    print("剧本问答")
    print("=" * 60)
    
    # 获取所有剧本
    scripts = list_scripts()
    processed_scripts = []
    unprocessed_scripts = []
    
    # 分类处理状态
    for s in scripts:
        status = get_script_status(s)
        if "已处理" in status:
            processed_scripts.append(s)
        else:
            unprocessed_scripts.append(s)
    
    if not processed_scripts:
        print("\n[错误] 暂无已处理的剧本，请先进行OCR识别")
        return
    
    selected = None
    
    # 如果有指定剧本或只有一个剧本，直接使用
    if script_name:
        matched = fuzzy_search(script_name, processed_scripts)
        if matched:
            selected = matched[0]
        else:
            print(f"[提示] 未找到完全匹配的剧本，将显示列表供选择")
    
    if not selected:
        # 显示已处理剧本列表（默认展示）
        print("\n" + "=" * 60)
        print("已上传剧本列表（已处理）")
        print("=" * 60)
        print(f"\n{'序号':<4} {'剧本名称':<45} {'状态':<8}")
        print("-" * 60)
        
        for i, name in enumerate(processed_scripts, 1):
            status = get_script_status(name)
            print(f"{i:<4} {name:<45} {status:<8}")
        
        print("-" * 60)
        print(f"共 {len(processed_scripts)} 个剧本\n")
        
        # 模糊搜索提示
        print("提示: 可输入序号(1-9)、剧名关键词或模糊搜索")
        print("      例如: '幻夜'、'死者'、'1'")
        
        # 自动选择逻辑
        while True:
            print("\n请选择剧本: ", end="")
            choice = input().strip()
            
            if not choice:
                # 默认选择第一个
                if processed_scripts:
                    selected = processed_scripts[0]
                    break
                continue
            
            # 退出命令
            if choice in ['0', '退出', 'exit', 'q']:
                print("返回主菜单")
                return
            
            # 序号选择
            if choice.isdigit():
                idx = int(choice)
                if 1 <= idx <= len(processed_scripts):
                    selected = processed_scripts[idx - 1]
                    break
                else:
                    print(f"[错误] 请输入 1-{len(processed_scripts)} 之间的数字")
                    continue
            
            # 模糊搜索
            matched = fuzzy_search(choice, processed_scripts)
            if matched:
                if len(matched) == 1:
                    selected = matched[0]
                else:
                    print(f"\n搜索 '{choice}' 找到 {len(matched)} 个结果:")
                    for i, m in enumerate(matched[:5], 1):
                        print(f"  {i}. {m}")
                    if len(matched) > 5:
                        print(f"  ... 还有 {len(matched) - 5} 个结果")
                    print("请输入序号确认: ", end="")
                    confirm = input().strip()
                    if confirm.isdigit() and 1 <= int(confirm) <= min(5, len(matched)):
                        selected = matched[int(confirm) - 1]
                    elif confirm and not confirm.isdigit():
                        # 继续搜索
                        continue
                    else:
                        selected = matched[0]
                break
            else:
                print(f"[错误] 未找到包含 '{choice}' 的剧本")
    
    print(f"\n已选择剧本: {selected}")
    print("=" * 60)
    print("提示: 输入问题进行问答")
    print("      输入 '切换' 更换剧本")
    print("      输入 '退出' 返回主菜单")
    print("-" * 60)
    
    # 加载剧本内容
    qa_system.load_script(selected)
    print(f"已加载剧本内容\n")
    
    # 创建对话记忆
    memory = ConversationMemory()
    
    while True:
        try:
            print("\n你: ", end="")
            question = input().strip()
            
            if not question:
                continue
            
            if question in ['退出', 'exit', 'q']:
                print("\n退出问答会话")
                break
            
            if question in ['切换', 'switch']:
                # 重新进入选择流程
                qa_system.reload()
                qa_session(qa_system)
                return
            
            # 添加到对话历史
            memory.add_user_message(question)
            
            # 获取回答
            print("\nAI: ", end="")
            answer = qa_system.ask(question, memory)
            print(answer)
            
            # 添加AI回复到历史
            memory.add_ai_message(answer)
            
        except KeyboardInterrupt:
            print("\n\n退出问答会话")
            break
        except Exception as e:
            print(f"\n出错: {e}")

def show_summary():
    """显示系统状态汇总"""
    print("\n" + "=" * 60)
    print("系统状态汇总")
    print("=" * 60)
    
    if not os.path.exists(SCRIPT_LIST_DIR):
        print("[错误] 剧本列表目录不存在")
        return
    
    scripts = [d for d in os.listdir(SCRIPT_LIST_DIR) 
               if os.path.isdir(os.path.join(SCRIPT_LIST_DIR, d))]
    
    total_scripts = len(scripts)
    processed = 0
    unprocessed = 0
    
    for s in scripts:
        status = get_script_status(s)
        if "已处理" in status:
            processed += 1
        else:
            unprocessed += 1
    
    print(f"\n剧本总数: {total_scripts}")
    print(f"已处理: {processed}")
    print(f"未处理: {unprocessed}")
    
    # 检查配置
    print("\n配置检查:")
    if os.path.exists(CONFIG_FILE):
        print("  [OK] ocr_config.json 存在")
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
            api_status = '已配置' if config.get('baidu_api_key') else '未配置'
            print(f"  [OK] 百度OCR: {api_status}")
        except:
            print("  [错误] 配置文件格式错误")
    else:
        print("  [错误] ocr_config.json 不存在")

def install_dependencies():
    """安装依赖"""
    print("\n" + "=" * 60)
    print("安装依赖")
    print("=" * 60)
    
    requirements_file = os.path.join(BASE_DIR, 'requirements.txt')
    
    if os.path.exists(requirements_file):
        print("\n正在安装依赖，请稍候...")
        os.system(f'pip install -r "{requirements_file}"')
        print("\n依赖安装完成")
    else:
        print("[错误] requirements.txt 不存在")

def main():
    """主函数"""
    # 解析命令行参数
    import argparse
    parser = argparse.ArgumentParser(description='剧本杀智能体')
    parser.add_argument('--scan', action='store_true', help='扫描剧本目录')
    parser.add_argument('--report', action='store_true', help='生成汇总报告')
    parser.add_argument('--list', action='store_true', help='列出剧本')
    parser.add_argument('--summary', action='store_true', help='显示状态汇总')
    parser.add_argument('--qa', metavar='SCRIPT', help='启动问答模式')
    parser.add_argument('--install', action='store_true', help='安装依赖')
    
    args = parser.parse_args()
    
    # 初始化组件
    ocr_processor = OCRProcessor()
    qa_system = QASystem()
    
    # 命令行模式
    if args.scan:
        scan_script(ocr_processor)
        return
    
    if args.report:
        list_scripts()
        return
    
    if args.list:
        list_scripts()
        return
    
    if args.summary:
        show_summary()
        return
    
    if args.qa:
        qa_system.reload()  # 重新加载剧本列表
        qa_session(qa_system, args.qa)
        return
    
    if args.install:
        install_dependencies()
        return
    
    # 交互模式
    while True:
        clear_screen()
        print_banner()
        
        print("""
============================================================
  1. [1] OCR识别剧本    - 对图片/PDF进行文字识别
  2. [2] 询问剧本问题    - 基于已识别内容进行问答
  3. [3] 列出剧本       - 查看所有剧本及处理状态
  4. [4] 系统状态       - 查看汇总信息
  5. [5] 安装依赖       - 安装Python依赖包
  0. [0] 退出           - 退出程序
============================================================
        """)
        
        choice = input("请选择操作 (0-5): ").strip()
        
        if choice == '1':
            scan_script(ocr_processor)
            input("\n按回车键继续...")
        elif choice == '2':
            qa_system.reload()  # 重新加载剧本列表
            qa_session(qa_system)
            input("\n按回车键继续...")
        elif choice == '3':
            list_scripts()
            input("\n按回车键继续...")
        elif choice == '4':
            show_summary()
            input("\n按回车键继续...")
        elif choice == '5':
            install_dependencies()
            input("\n按回车键继续...")
        elif choice == '0':
            print("\n再见!")
            break
        else:
            print("\n无效选择，请重新输入")
            input("\n按回车键继续...")

if __name__ == '__main__':
    main()
