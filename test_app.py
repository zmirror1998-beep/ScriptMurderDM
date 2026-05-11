#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""测试剧本杀智能体"""
import sys
sys.path.insert(0, '.')

from app import app, SimpleQA

print('=' * 50)
print('测试剧本杀智能体')
print('=' * 50)

# 测试1: 模块导入
print('\n[1] 模块导入: OK')

# 测试2: 健康检查
with app.test_client() as client:
    resp = client.get('/api/health')
    print(f'[2] 健康检查: {resp.get_json()}')

# 测试3: 剧本列表
with app.test_client() as client:
    resp = client.get('/api/scripts')
    scripts = resp.get_json()
    print(f'[3] 剧本列表: 共 {len(scripts)} 个')
    for s in scripts:
        print(f'    - {s["name"]} ({s["status"]}, {s["files"]}文件)')

# 测试4: 加载剧本
with app.test_client() as client:
    resp = client.post('/api/load', json={'script': '死者在幻夜中醒来（无水印版）'})
    result = resp.get_json()
    print(f'\n[4] 加载剧本: {result}')

# 测试5: 问答
with app.test_client() as client:
    # 先加载
    client.post('/api/load', json={'script': '死者在幻夜中醒来（无水印版）'})
    
    questions = ['玩家人数', '角色有哪些', '祭司是谁', '线索有哪些']
    print('\n[5] 问答测试:')
    for q in questions:
        resp = client.post('/api/ask', json={'question': q, 'history': []})
        ans = resp.get_json().get('answer', '无响应')
        print(f'\n    Q: {q}')
        preview = ans[:100] + '...' if len(ans) > 100 else ans
        print(f'    A: {preview}')

# 测试6: 前端资源
with app.test_client() as client:
    resp = client.get('/')
    assert resp.status_code == 200
    print('\n[6] HTML页面: OK')
    
    resp = client.get('/static/css/style.css')
    assert resp.status_code == 200
    print('[7] CSS样式: OK')
    
    resp = client.get('/static/js/app.js')
    assert resp.status_code == 200
    print('[8] JavaScript: OK')

print('\n' + '=' * 50)
print('所有测试通过！')
print('=' * 50)
