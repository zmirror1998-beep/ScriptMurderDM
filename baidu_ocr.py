#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
百度OCR批量识别 - 支持图片和PDF
用法: 
  python baidu_ocr.py --list                    # 列出可用剧本
  python baidu_ocr.py "剧本名称"                # 处理指定剧本
  python baidu_ocr.py --all                     # 处理所有剧本
"""
import os
import sys
import json
import base64
import argparse
import platform
from PIL import Image
from io import BytesIO
from aip import AipOcr

# 读取配置
CONFIG_FILE = 'ocr_config.json'

def load_config():
    """加载OCR配置"""
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        config = json.load(f)
    return config

def init_ocr_client():
    """初始化百度OCR客户端"""
    config = load_config()
    return AipOcr(
        config['baidu_app_id'],
        config['baidu_api_key'],
        config['baidu_secret_key']
    )

client = init_ocr_client()

def resize_image(image_bytes, max_pixels=4096 * 4096):
    """调整图片大小，确保不超过限制"""
    # 禁用PIL的像素限制警告（PDF扫描件图片可能很大）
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
    """识别单张图片"""
    try:
        with open(image_path, 'rb') as f:
            image_bytes = f.read()
        
        image_data = resize_image(image_bytes)
        result = client.basicAccurate(image_data)
        
        if 'error_code' in result:
            return {
                'success': False,
                'text': '',
                'error': f"API Error {result.get('error_code')}: {result.get('error_msg')}"
            }
        
        if 'words_result' in result and len(result['words_result']) > 0:
            texts = [item['words'] for item in result['words_result']]
            return {
                'success': True,
                'text': '\n'.join(texts),
                'count': len(texts)
            }
        else:
            return {
                'success': False,
                'text': '',
                'error': 'No text found in image'
            }
    except Exception as e:
        return {
            'success': False,
            'text': '',
            'error': str(e)
        }

def process_pdf_plumber(pdf_path):
    """使用pdfplumber处理PDF文字（适合文字型PDF）"""
    try:
        import pdfplumber
        texts = []
        with pdfplumber.open(pdf_path) as pdf:
            for i, page in enumerate(pdf.pages):
                page_text = page.extract_text()
                if page_text:
                    texts.append(f'=== 第 {i+1} 页 ===')
                    texts.append(page_text)
        return {
            'success': True,
            'text': '\n\n'.join(texts),
            'count': len(texts) if texts else 0
        }
    except Exception as e:
        return {
            'success': False,
            'text': '',
            'error': str(e)
        }

def process_pdf_images(pdf_path, client):
    """将PDF转换为图片后OCR识别（适合扫描版PDF）"""
    try:
        from pdf2image import convert_from_path
        
        # Windows需要指定poppler路径
        poppler_path = None
        if platform.system() == 'Windows':
            # 尝试常见路径
            common_paths = [
                r'C:\poppler\Library\bin',
                r'C:\Program Files\poppler\Library\bin',
            ]
            for path in common_paths:
                if os.path.exists(path):
                    poppler_path = path
                    break
        
        print(f'    Converting PDF to images...')
        images = convert_from_path(pdf_path, dpi=200, poppler_path=poppler_path)
        
        all_texts = []
        for i, image in enumerate(images, 1):
            print(f'    Processing page {i}/{len(images)}...', end=' ')
            
            img_bytes = BytesIO()
            if image.mode == 'RGBA':
                image = image.convert('RGB')
            image.save(img_bytes, format='JPEG', quality=85)
            img_data = resize_image(img_bytes.getvalue())
            
            result = client.basicAccurate(img_data)
            
            if 'words_result' in result and len(result['words_result']) > 0:
                texts = [item['words'] for item in result['words_result']]
                all_texts.append(f'=== 第 {i} 页 ===')
                all_texts.append('\n'.join(texts))
                print(f'[OK] ({len(texts)} lines)')
            else:
                print(f'[No text]')
        
        return {
            'success': True,
            'text': '\n\n'.join(all_texts),
            'count': len(images)
        }
    except ImportError as e:
        return {
            'success': False,
            'text': '',
            'error': f'pdf2image not installed: {e}'
        }
    except Exception as e:
        return {
            'success': False,
            'text': '',
            'error': str(e)
        }

def process_pdf_with_pymupdf(pdf_path, client):
    """使用PyMuPDF处理PDF（备用方案）"""
    try:
        import fitz  # PyMuPDF
        from PIL import Image
        
        # 增加PIL的像素限制警告阈值（PDF图片可能很大）
        Image.MAX_IMAGE_PIXELS = None  # 完全禁用限制
        
        print(f'    Trying PyMuPDF...')
        doc = fitz.open(pdf_path)
        all_texts = []
        
        for i, page in enumerate(doc):
            print(f'    Processing page {i+1}/{len(doc)}...', end=' ')
            
            # 尝试直接提取文字
            text = page.get_text()
            if text and text.strip():
                all_texts.append(f'=== 第 {i+1} 页 ===')
                all_texts.append(text)
                print(f'[OK] (text extracted)')
            else:
                # 转为图片OCR（使用较低DPI避免内存问题）
                pix = page.get_pixmap(dpi=100)
                img_data = resize_image(pix.tobytes("jpeg"))
                
                result = client.basicAccurate(img_data)
                if 'words_result' in result and len(result['words_result']) > 0:
                    texts = [item['words'] for item in result['words_result']]
                    all_texts.append(f'=== 第 {i+1} 页 ===')
                    all_texts.append('\n'.join(texts))
                    print(f'[OK] ({len(result["words_result"])} lines)')
                else:
                    print(f'[No text]')
        
        doc.close()
        
        return {
            'success': True,
            'text': '\n\n'.join(all_texts),
            'count': len(all_texts)
        }
    except ImportError:
        return {
            'success': False,
            'text': '',
            'error': 'PyMuPDF not installed'
        }
    except Exception as e:
        return {
            'success': False,
            'text': '',
            'error': str(e)
        }

def process_file(file_path, output_file, file_index, total_files, category):
    """处理单个文件（图片或PDF）"""
    ext = os.path.splitext(file_path)[1].lower()
    file_name = os.path.basename(file_path)
    print(f'  [{file_index}/{total_files}] {file_name}', end=' ')
    
    result = None
    
    if ext in ['.pdf']:
        # 1. 先尝试pdfplumber（纯文字PDF）
        print('\n    Trying pdfplumber...')
        result = process_pdf_plumber(file_path)
        
        if not result['success'] or not result['text'].strip():
            # 2. 尝试PyMuPDF
            print('    pdfplumber no text, trying PyMuPDF...')
            result = process_pdf_with_pymupdf(file_path, client)
        
        if not result['success'] or not result['text'].strip():
            # 3. 尝试pdf2image图片OCR
            print('    PyMuPDF failed, trying image OCR...')
            result = process_pdf_images(file_path, client)
    else:
        result = recognize_image(file_path)
    
    # 保存结果
    with open(output_file, 'a', encoding='utf-8') as f:
        f.write(f'\n\n## {file_name}\n')
        if result['success'] and result['text'].strip():
            print(f' [OK] ({result["count"]} lines)' if result['count'] else ' [OK]', end='')
            print()
            f.write(result['text'] + '\n')
            return True
        else:
            print(f' [FAIL] {result.get("error", "unknown")[:60]}')
            f.write(f'[Failed] {result.get("error", "unknown")}\n')
            return False

def process_folder(folder_path, output_dir):
    """处理文件夹中的所有图片和PDF"""
    os.makedirs(output_dir, exist_ok=True)
    
    supported_exts = ['.jpg', '.jpeg', '.png', '.bmp', '.pdf']
    files = []
    for f in os.listdir(folder_path):
        ext = os.path.splitext(f)[1].lower()
        if ext in supported_exts:
            files.append(f)
    
    files.sort()
    
    print(f'\n  Folder: {folder_path}')
    print(f'  Found {len(files)} files')
    
    if not files:
        return 0, 0
    
    output_file = os.path.join(output_dir, '识别结果.txt')
    if os.path.exists(output_file):
        os.remove(output_file)
    
    success_count = 0
    for i, file_name in enumerate(files, 1):
        file_path = os.path.join(folder_path, file_name)
        if process_file(file_path, output_file, i, len(files), ''):
            success_count += 1
    
    return success_count, len(files)

def process_script(script_base, script_name):
    """处理单个剧本的所有目录"""
    script_dir = os.path.join(script_base, script_name)
    result_dir = os.path.join(script_dir, '分析结果')
    script_subdir = os.path.join(script_dir, '剧本')
    
    print('\n' + '='*60)
    print(f'Processing: {script_name}')
    print('='*60)
    
    total_success = 0
    total_files = 0
    
    # 1. 处理剧本正文目录（递归）
    if os.path.exists(script_subdir):
        for root, dirs, files in os.walk(script_subdir):
            for dir_name in dirs:
                folder_path = os.path.join(root, dir_name)
                folder_output = os.path.join(result_dir, '剧本', dir_name)
                os.makedirs(folder_output, exist_ok=True)
                
                folder_files = [f for f in os.listdir(folder_path) 
                              if os.path.splitext(f)[1].lower() in ['.jpg', '.jpeg', '.png', '.bmp', '.pdf']]
                if folder_files:
                    print(f'\n[{dir_name}]')
                    s, t = process_folder(folder_path, folder_output)
                    total_success += s
                    total_files += t
    
    # 2. 处理线索目录
    clue_dir = os.path.join(script_dir, '线索')
    if os.path.exists(clue_dir):
        print(f'\n--- Clue Cards ---')
        s, t = process_folder(clue_dir, os.path.join(result_dir, '线索卡'))
        total_success += s
        total_files += t
    
    # 3. 处理卡牌目录
    card_dir = os.path.join(script_dir, '卡')
    if os.path.exists(card_dir):
        print(f'\n--- Cards ---')
        s, t = process_folder(card_dir, os.path.join(result_dir, '卡牌'))
        total_success += s
        total_files += t
    
    # 4. 处理其他目录
    other_dirs = ['音频', '海报', 'a4', '测评']
    for dir_name in other_dirs:
        dir_path = os.path.join(script_dir, dir_name)
        if os.path.exists(dir_path):
            folder_files = [f for f in os.listdir(dir_path) 
                          if os.path.splitext(f)[1].lower() in ['.jpg', '.jpeg', '.png', '.bmp', '.pdf']]
            if folder_files:
                print(f'\n--- {dir_name} ---')
                s, t = process_folder(dir_path, os.path.join(result_dir, dir_name))
                total_success += s
                total_files += t
    
    print('\n' + '='*60)
    print(f'Done: {total_success}/{total_files} files processed')
    print('='*60)
    
    return total_success, total_files

def list_scripts(script_base):
    """列出可用的剧本"""
    if not os.path.exists(script_base):
        print('剧本列表目录不存在')
        return []
    
    scripts = [d for d in os.listdir(script_base) 
              if os.path.isdir(os.path.join(script_base, d))]
    
    if scripts:
        print('可用剧本:')
        for i, s in enumerate(scripts, 1):
            print(f'  {i}. {s}')
    else:
        print('暂无剧本，请先将剧本文件夹放入 剧本列表/ 目录')
    
    return scripts

def main():
    parser = argparse.ArgumentParser(description='百度OCR批量识别工具')
    parser.add_argument('script_name', nargs='?', help='剧本文件夹名称')
    parser.add_argument('--list', action='store_true', help='列出可用剧本')
    parser.add_argument('--all', action='store_true', help='处理所有剧本')
    
    args = parser.parse_args()
    
    script_base = os.path.join(os.path.dirname(os.path.abspath(__file__)), '剧本列表')
    
    if args.list or (not args.script_name and not args.all):
        list_scripts(script_base)
        return
    
    if args.all:
        scripts = list_scripts(script_base)
        for script_name in scripts:
            process_script(script_base, script_name)
    elif args.script_name:
        script_dir = os.path.join(script_base, args.script_name)
        if not os.path.exists(script_dir):
            print(f'剧本 "{args.script_name}" 不存在')
            print('\n可用剧本:')
            list_scripts(script_base)
            return
        process_script(script_base, args.script_name)

if __name__ == '__main__':
    main()
