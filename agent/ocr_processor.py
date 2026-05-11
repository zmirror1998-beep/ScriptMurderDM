#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
OCR处理器 - 调用 baidu_ocr.py 进行剧本OCR识别
"""
import os
import sys
import subprocess
import json

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_LIST_DIR = os.path.join(BASE_DIR, '剧本列表')

class OCRProcessor:
    """OCR处理器"""
    
    def __init__(self):
        self.baidu_ocr_script = os.path.join(BASE_DIR, 'baidu_ocr.py')
        self.config_file = os.path.join(BASE_DIR, 'ocr_config.json')
    
    def check_config(self):
        """检查OCR配置"""
        if not os.path.exists(self.config_file):
            return False, "配置文件不存在"
        
        try:
            with open(self.config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
            
            required_keys = ['baidu_app_id', 'baidu_api_key', 'baidu_secret_key']
            for key in required_keys:
                if not config.get(key):
                    return False, f"配置缺少: {key}"
            
            return True, "配置正常"
        except Exception as e:
            return False, f"配置错误: {e}"
    
    def process_script(self, script_name):
        """处理指定剧本"""
        script_dir = os.path.join(SCRIPT_LIST_DIR, script_name)
        
        if not os.path.exists(script_dir):
            raise FileNotFoundError(f"剧本目录不存在: {script_name}")
        
        # 调用 baidu_ocr.py 进行处理
        print(f"\n正在调用OCR识别...")
        
        try:
            # 运行 baidu_ocr.py
            result = subprocess.run(
                [sys.executable, self.baidu_ocr_script, script_name],
                capture_output=True,
                text=True,
                encoding='utf-8',
                cwd=BASE_DIR
            )
            
            if result.returncode != 0:
                print(f"OCR处理出错:\n{result.stderr}")
                return 0, 0
            
            # 解析输出获取处理结果
            output = result.stdout
            print(output)
            
            # 统计处理结果
            success_count = 0
            total_files = 0
            
            for line in output.split('\n'):
                if '[OK]' in line:
                    success_count += 1
                elif '[' in line and '/' in line and 'files' in line:
                    # 解析 "Done: X/Y files processed"
                    parts = line.split('Done:')[1].split('files')[0].strip().split('/')
                    if len(parts) == 2:
                        success_count = int(parts[0])
                        total_files = int(parts[1])
            
            if total_files == 0:
                # 尝试另一种解析方式
                ok_count = output.count('[OK]')
                if ok_count > 0:
                    success_count = ok_count
                    total_files = ok_count
            
            return success_count, total_files
            
        except Exception as e:
            raise Exception(f"OCR处理失败: {e}")
    
    def list_scripts(self):
        """列出所有剧本"""
        if not os.path.exists(SCRIPT_LIST_DIR):
            return []
        
        return [d for d in os.listdir(SCRIPT_LIST_DIR) 
                if os.path.isdir(os.path.join(SCRIPT_LIST_DIR, d))]

if __name__ == '__main__':
    processor = OCRProcessor()
    ok, msg = processor.check_config()
    print(f"配置状态: {msg}")
