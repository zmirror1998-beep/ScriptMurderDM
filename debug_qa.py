#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""调试问答系统"""
import sys
sys.path.insert(0, '.')

from app import SimpleQA

result_dir = r'D:\桌面\ai测试用例整理包\剧本杀智能体\剧本列表\死者在幻夜中醒来（无水印版）\分析结果'

qa = SimpleQA()

# 调用load_script方法设置current_script
qa.load_script('死者在幻夜中醒来（无水印版）')

print('已加载 {} 个文档'.format(len(qa.script_content)))
print('索引词条数: {}'.format(len(qa.script_index)))

# 测试关键词
test_keywords = ['角色', '祭司', '御明翼', '玩家']
print('\n关键词测试:')
for kw in test_keywords:
    if kw in qa.script_index:
        print('  "{}" 存在于: {}'.format(kw, qa.script_index[kw][:2]))
    else:
        print('  "{}" 未找到'.format(kw))

# 测试问答
print('\n问答测试:')
questions = ['角色有哪些', '祭司是谁', '玩家人数', '御明翼']
for q in questions:
    answer = qa.ask(q)
    print('\nQ: {}'.format(q))
    print('A: {}'.format(answer[:200]))
