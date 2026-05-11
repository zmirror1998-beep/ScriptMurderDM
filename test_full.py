#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""完整流程测试脚本"""
import sys
sys.path.insert(0, '.')
from app import app

print("=" * 60)
print("测试完整的前端请求流程")
print("=" * 60)

with app.test_client() as client:
    # 1. 获取剧本列表
    print("\n[1] 获取剧本列表...")
    resp = client.get('/api/scripts')
    scripts = resp.get_json()
    print(f"找到 {len(scripts)} 个剧本")
    
    # 2. 模拟前端loadScript请求
    print("\n[2] 模拟 loadScript('死者在幻夜中醒来（无水印版）')...")
    resp = client.post('/api/load', json={'script': '死者在幻夜中醒来（无水印版）'})
    print(f"API响应: {resp.get_json()}")
    
    # 3. 验证加载后状态
    print("\n[3] 验证加载后状态...")
    resp = client.get('/api/health')
    health = resp.get_json()
    print(f"当前剧本: {health.get('script_loaded')}")
    print(f"加载文档数: {health.get('docs_loaded')}")
    
    # 4. 模拟前端sendMessage请求（不传scriptName）
    print("\n[4] 模拟 sendMessage('玩家人数')...")
    resp = client.post('/api/ask', json={
        'question': '玩家人数',
        'history': []
    })
    result = resp.get_json()
    answer = result.get('answer', '')
    print(f"问答结果: {answer[:200]}...")

print("\n" + "=" * 60)
print("测试完成！")
print("=" * 60)
