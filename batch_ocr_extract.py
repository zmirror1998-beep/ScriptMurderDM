#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
批量OCR提取脚本 - 专门用于处理"死者在幻夜中醒来"剧本的剩余内容
- 图片使用百度OCR
- PDF使用easyocr
"""
import os
import sys
import json
from PIL import Image
from io import BytesIO
from aip import AipOcr
import easyocr

# 路径配置
BASE_DIR = r"d:\桌面\ai测试用例整理包\剧本杀智能体"
SCRIPT_DIR = os.path.join(BASE_DIR, "剧本列表", "死者在幻夜中醒来（无水印版）")
RESULT_DIR = os.path.join(SCRIPT_DIR, "分析结果")

# 加载OCR配置
CONFIG_FILE = os.path.join(BASE_DIR, 'ocr_config.json')

def load_config():
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def init_ocr_client():
    config = load_config()
    return AipOcr(
        config['baidu_app_id'],
        config['baidu_api_key'],
        config['baidu_secret_key']
    )

client = init_ocr_client()

# 初始化easyocr reader
easyocr_reader = easyocr.Reader(['ch_sim', 'en'], gpu=False, verbose=False)

def resize_image(image_bytes, max_pixels=4096 * 4096):
    Image.MAX_IMAGE_PIXELS = None
    img = Image.open(BytesIO(image_bytes))
    pixels = img.width * img.height
    if pixels > max_pixels:
        ratio = (max_pixels / pixels) ** 0.5
        new_width = int(img.width * ratio)
        new_height = int(img.height * ratio)
        img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
    if img.mode == 'RGBA':
        img = img.convert('RGB')
    output = BytesIO()
    img.save(output, format='JPEG', quality=95)
    return output.getvalue()

def recognize_image(image_path):
    """使用百度OCR识别图片"""
    try:
        with open(image_path, 'rb') as f:
            image_bytes = f.read()
        image_data = resize_image(image_bytes)
        result = client.basicAccurate(image_data)
        
        if 'error_code' in result:
            return {'success': False, 'text': '', 'error': f"API Error {result.get('error_code')}: {result.get('error_msg')}"}
        
        if 'words_result' in result and len(result['words_result']) > 0:
            texts = [item['words'] for item in result['words_result']]
            return {'success': True, 'text': '\n'.join(texts), 'count': len(texts)}
        else:
            return {'success': False, 'text': '', 'error': 'No text found'}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def recognize_image_easyocr(image_bytes):
    """使用EasyOCR识别图片"""
    try:
        result = easyocr_reader.readtext(image_bytes)
        if result:
            texts = [item[1] for item in result]
            return {'success': True, 'text': '\n'.join(texts), 'count': len(texts)}
        else:
            return {'success': False, 'text': '', 'error': 'No text found'}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def process_folder(folder_path, output_dir):
    """处理文件夹中的所有图片和PDF"""
    os.makedirs(output_dir, exist_ok=True)
    
    supported_exts = ['.jpg', '.jpeg', '.png', '.bmp', '.pdf']
    files = [f for f in os.listdir(folder_path) 
             if os.path.splitext(f)[1].lower() in supported_exts]
    files.sort()
    
    print(f'\n  文件夹: {folder_path}')
    print(f'  找到 {len(files)} 个文件')
    
    if not files:
        return 0, 0
    
    output_file = os.path.join(output_dir, '识别结果.txt')
    if os.path.exists(output_file):
        os.remove(output_file)
    
    success_count = 0
    for i, file_name in enumerate(files, 1):
        file_path = os.path.join(folder_path, file_name)
        ext = os.path.splitext(file_path)[1].lower()
        
        print(f'  [{i}/{len(files)}] {file_name}', end=' ')
        
        result = None
        if ext in ['.pdf']:
            # PDF使用EasyOCR
            try:
                import fitz
                Image.MAX_IMAGE_PIXELS = None
                print('\n    使用PyMuPDF + EasyOCR处理PDF...')
                doc = fitz.open(file_path)
                all_texts = []
                for j, page in enumerate(doc):
                    print(f'    处理第 {j+1}/{len(doc)} 页...', end=' ')
                    text = page.get_text()
                    if text and text.strip():
                        all_texts.append(f'=== 第 {j+1} 页 ===')
                        all_texts.append(text)
                        print('[OK]')
                    else:
                        pix = page.get_pixmap(dpi=100)
                        img_data = pix.tobytes("jpeg")
                        res = recognize_image_easyocr(img_data)
                        if res['success'] and res['text'].strip():
                            all_texts.append(f'=== 第 {j+1} 页 ===')
                            all_texts.append(res['text'])
                            print(f'[OK] ({res["count"]} 行)')
                        else:
                            print('[无文字]')
                doc.close()
                result = {'success': True, 'text': '\n\n'.join(all_texts), 'count': len(all_texts)}
            except Exception as e:
                result = {'success': False, 'text': '', 'error': str(e)}
        else:
            # 图片使用百度OCR
            result = recognize_image(file_path)
        
        # 保存结果
        with open(output_file, 'a', encoding='utf-8') as f:
            f.write(f'\n\n## {file_name}\n')
            if result['success'] and result['text'].strip():
                print(f' [OK] ({result["count"]} 行)' if result['count'] else ' [OK]')
                f.write(result['text'] + '\n')
                success_count += 1
            else:
                print(f' [失败] {result.get("error", "unknown")[:60]}')
                f.write(f'[Failed] {result.get("error", "unknown")}\n')
    
    return success_count, len(files)

def main():
    print('=' * 60)
    print('开始OCR批量提取 - 死者在幻夜中醒来')
    print('=' * 60)
    
    total_success = 0
    total_files = 0
    
    # 定义需要处理的目录结构
    tasks = [
        # 第一章其他角色
        ('剧本/第一章/戴着面具的人', '剧本/第一章/戴着面具的人'),
        ('剧本/第一章/脸上带痣的中年女人', '剧本/第一章/脸上带痣的中年女人'),
        ('剧本/第一章/年轻男人', '剧本/第一章/年轻男人'),
        ('剧本/第一章/青年女人', '剧本/第一章/青年女人'),
        ('剧本/第一章/长发中年女子', '剧本/第一章/长发中年女子'),
        ('剧本/第一章/中年男人', '剧本/第一章/中年男人'),
        
        # 第二章
        ('剧本/第二章/脸上带痣的中年女人', '剧本/第二章/脸上带痣的中年女人'),
        ('剧本/第二章/年轻男人', '剧本/第二章/年轻男人'),
        ('剧本/第二章/青年女人', '剧本/第二章/青年女人'),
        ('剧本/第二章/山背秋彦', '剧本/第二章/山背秋彦'),
        ('剧本/第二章/小男孩', '剧本/第二章/小男孩'),
        ('剧本/第二章/长发中年女子', '剧本/第二章/长发中年女子'),
        ('剧本/第二章/中年男人', '剧本/第二章/中年男人'),
        
        # 第三章
        ('剧本/第三章/安倍青月', '剧本/第三章/安倍青月'),
        ('剧本/第三章/悠山昭', '剧本/第三章/悠山昭'),
        ('剧本/第三章/御明龙武', '剧本/第三章/御明龙武'),
        ('剧本/第三章/御明神鹤', '剧本/第三章/御明神鹤'),
        ('剧本/第三章/御明水溯', '剧本/第三章/御明水溯'),
        ('剧本/第三章/御明香', '剧本/第三章/御明香'),
        ('剧本/第三章/御明真琴', '剧本/第三章/御明真琴'),
        
        # 诡计详解
        ('剧本/诡计详解', '诡计详解'),
        
        # 线索卡
        ('线索', '线索卡'),
    ]
    
    for src_rel, dest_rel in tasks:
        src_path = os.path.join(SCRIPT_DIR, src_rel)
        dest_path = os.path.join(RESULT_DIR, dest_rel)
        
        if os.path.exists(src_path):
            print(f'\n\n>>> 处理: {src_rel}')
            s, t = process_folder(src_path, dest_path)
            total_success += s
            total_files += t
        else:
            print(f'\n跳过（不存在）: {src_rel}')
    
    print('\n' + '=' * 60)
    print(f'提取完成: {total_success}/{total_files} 个文件成功处理')
    print('=' * 60)

if __name__ == '__main__':
    main()
