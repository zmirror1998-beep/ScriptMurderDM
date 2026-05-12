#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
OCR批量识别工具
- 图片使用百度OCR
- PDF使用PaddleOCR（默认），EasyOCR作为备用
用法: 
  python baidu_ocr.py --list                    # 列出可用剧本
  python baidu_ocr.py "剧本名称"                # 处理指定剧本
  python baidu_ocr.py --all                     # 处理所有剧本
  python baidu_ocr.py "剧本名称" --engine easyocr  # 强制使用EasyOCR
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
import easyocr
from paddleocr import PaddleOCR

# 读取配置
CONFIG_FILE = 'ocr_config.json'

# OCR引擎选择: 'paddleocr' (默认) 或 'easyocr'
OCR_ENGINE = 'paddleocr'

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

def init_easyocr_reader():
    """初始化EasyOCR阅读器"""
    return easyocr.Reader(['ch_sim', 'en'], gpu=True, verbose=False)

# 懒加载easyocr reader
_easyocr_reader = None

def get_easyocr_reader():
    """获取easyocr reader实例（单例）"""
    global _easyocr_reader
    if _easyocr_reader is None:
        _easyocr_reader = init_easyocr_reader()
    return _easyocr_reader

def init_paddleocr_reader():
    """初始化PaddleOCR阅读器"""
    return PaddleOCR(use_angle_cls=True, lang='ch', use_gpu=False, verbose=False)

# 懒加载paddleocr reader
_paddleocr_reader = None

def get_paddleocr_reader():
    """获取paddleocr reader实例（单例）"""
    global _paddleocr_reader
    if _paddleocr_reader is None:
        _paddleocr_reader = init_paddleocr_reader()
    return _paddleocr_reader

def ocr_with_easyocr(image_bytes):
    """使用EasyOCR识别图片"""
    reader = get_easyocr_reader()
    result = reader.readtext(image_bytes)
    if result:
        texts = [item[1] for item in result]
        return '\n'.join(texts), len(result)
    return '', 0

def ocr_with_paddleocr(image_bytes):
    """使用PaddleOCR识别图片"""
    reader = get_paddleocr_reader()
    result = reader.ocr(image_bytes, cls=True)
    if result and result[0]:
        texts = []
        for line in result[0]:
            if line and len(line) >= 2:
                texts.append(line[1][0])  # 获取识别文字
        return '\n'.join(texts), len(result[0])
    return '', 0

def process_pdf_images_paddle(pdf_path):
    """将PDF转换为图片后使用PaddleOCR识别"""
    try:
        from pdf2image import convert_from_path
        
        # Windows需要指定poppler路径
        poppler_path = None
        if platform.system() == 'Windows':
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
            
            # 使用PaddleOCR识别
            text, line_count = ocr_with_paddleocr(img_bytes.getvalue())
            
            if text:
                all_texts.append(f'=== 第 {i} 页 ===')
                all_texts.append(text)
                print(f'[OK] ({line_count} lines)')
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

def process_pdf_with_pymupdf(pdf_path, use_engine='paddleocr'):
    """使用PyMuPDF处理PDF，图片部分使用OCR引擎识别
    use_engine: 'paddleocr' (默认) 或 'easyocr'
    """
    try:
        import fitz  # PyMuPDF
        from PIL import Image
        
        # 增加PIL的像素限制警告阈值（PDF图片可能很大）
        Image.MAX_IMAGE_PIXELS = None  # 完全禁用限制
        
        engine_name = 'PaddleOCR' if use_engine == 'paddleocr' else 'EasyOCR'
        print(f'    Trying PyMuPDF + {engine_name}...')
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
                # 转为图片使用OCR识别
                pix = page.get_pixmap(dpi=100)
                img_data = pix.tobytes("jpeg")
                
                if use_engine == 'paddleocr':
                    text, line_count = ocr_with_paddleocr(img_data)
                else:
                    text, line_count = ocr_with_easyocr(img_data)
                
                if text:
                    all_texts.append(f'=== 第 {i+1} 页 ===')
                    all_texts.append(text)
                    print(f'[OK] ({line_count} lines)')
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

def process_file(file_path, file_index, total_files, result_dir, use_engine='paddleocr'):
    """处理单个文件（图片使用百度OCR，PDF使用PaddleOCR或EasyOCR），输出为独立txt文件
    use_engine: 'paddleocr' (默认) 或 'easyocr'
    """
    ext = os.path.splitext(file_path)[1].lower()
    file_name = os.path.basename(file_path)
    base_name = os.path.splitext(file_name)[0]
    
    # 输出文件：与原文件同名
    output_file = os.path.join(result_dir, f'{base_name}.txt')
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    
    print(f'  [{file_index}/{total_files}] {file_name}', end=' ')
    
    result = None
    engine_name = 'PaddleOCR' if use_engine == 'paddleocr' else 'EasyOCR'
    
    if ext in ['.pdf']:
        # PDF使用PaddleOCR（默认）或EasyOCR
        print(f'\n    PDF using {engine_name}...')
        
        # 1. 先尝试pdfplumber（纯文字PDF）
        print('    Trying pdfplumber...')
        result = process_pdf_plumber(file_path)
        
        if not result['success'] or not result['text'].strip():
            # 2. 尝试PyMuPDF + OCR
            print(f'    pdfplumber no text, trying PyMuPDF + {engine_name}...')
            result = process_pdf_with_pymupdf(file_path, use_engine)
        
        if not result['success'] or not result['text'].strip():
            # 3. 尝试pdf2image + OCR
            print(f'    PyMuPDF failed, trying pdf2image + {engine_name}...')
            if use_engine == 'paddleocr':
                result = process_pdf_images_paddle(file_path)
            else:
                result = process_pdf_images(file_path)
    else:
        # 图片使用百度OCR
        result = recognize_image(file_path)
    
    # 保存结果为独立文件
    with open(output_file, 'w', encoding='utf-8') as f:
        if result['success'] and result['text'].strip():
            print(f' [OK] ({result["count"]} lines)' if result['count'] else ' [OK]', end='')
            print()
            f.write(result['text'] + '\n')
            return True
        else:
            print(f' [FAIL] {result.get("error", "unknown")[:60]}')
            f.write(f'[识别失败] {result.get("error", "unknown")}\n')
            return False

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

def process_pdf_images(pdf_path):
    """将PDF转换为图片后使用EasyOCR识别"""
    try:
        from pdf2image import convert_from_path
        
        # Windows需要指定poppler路径
        poppler_path = None
        if platform.system() == 'Windows':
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
        
        reader = get_easyocr_reader()
        all_texts = []
        
        for i, image in enumerate(images, 1):
            print(f'    Processing page {i}/{len(images)}...', end=' ')
            
            img_bytes = BytesIO()
            if image.mode == 'RGBA':
                image = image.convert('RGB')
            image.save(img_bytes, format='JPEG', quality=85)
            
            # 使用easyocr识别
            result = reader.readtext(img_bytes.getvalue())
            
            if result:
                texts = [item[1] for item in result]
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

def process_pdf_with_pymupdf(pdf_path):
    """使用PyMuPDF处理PDF，图片部分使用EasyOCR"""
    try:
        import fitz  # PyMuPDF
        from PIL import Image
        
        # 增加PIL的像素限制警告阈值（PDF图片可能很大）
        Image.MAX_IMAGE_PIXELS = None  # 完全禁用限制
        
        print(f'    Trying PyMuPDF...')
        doc = fitz.open(pdf_path)
        all_texts = []
        reader = get_easyocr_reader()
        
        for i, page in enumerate(doc):
            print(f'    Processing page {i+1}/{len(doc)}...', end=' ')
            
            # 尝试直接提取文字
            text = page.get_text()
            if text and text.strip():
                all_texts.append(f'=== 第 {i+1} 页 ===')
                all_texts.append(text)
                print(f'[OK] (text extracted)')
            else:
                # 转为图片使用easyocr识别
                pix = page.get_pixmap(dpi=100)
                img_data = pix.tobytes("jpeg")
                
                result = reader.readtext(img_data)
                if result:
                    texts = [item[1] for item in result]
                    all_texts.append(f'=== 第 {i+1} 页 ===')
                    all_texts.append('\n'.join(texts))
                    print(f'[OK] ({len(result)} lines)')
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

def process_folder(folder_path, output_dir, use_engine='paddleocr'):
    """处理文件夹中的所有图片和PDF，每个文件输出为独立txt
    use_engine: 'paddleocr' (默认) 或 'easyocr'
    """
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
    
    success_count = 0
    for i, file_name in enumerate(files, 1):
        file_path = os.path.join(folder_path, file_name)
        if process_file(file_path, i, len(files), output_dir, use_engine):
            success_count += 1
    
    return success_count, len(files)

def process_script(script_base, script_name, use_engine='paddleocr'):
    """处理单个剧本的所有目录
    use_engine: 'paddleocr' (默认) 或 'easyocr'
    """
    script_dir = os.path.join(script_base, script_name)
    result_dir = os.path.join(script_dir, '分析结果')
    script_subdir = os.path.join(script_dir, '剧本')
    
    engine_name = 'PaddleOCR' if use_engine == 'paddleocr' else 'EasyOCR'
    print('\n' + '='*60)
    print(f'Processing: {script_name} (OCR Engine: {engine_name})')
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
                    s, t = process_folder(folder_path, folder_output, use_engine)
                    total_success += s
                    total_files += t
    
    # 2. 处理线索目录
    clue_dir = os.path.join(script_dir, '线索')
    if os.path.exists(clue_dir):
        print(f'\n--- Clue Cards ---')
        s, t = process_folder(clue_dir, os.path.join(result_dir, '线索卡'), use_engine)
        total_success += s
        total_files += t
    
    # 3. 处理卡牌目录
    card_dir = os.path.join(script_dir, '卡')
    if os.path.exists(card_dir):
        print(f'\n--- Cards ---')
        s, t = process_folder(card_dir, os.path.join(result_dir, '卡牌'), use_engine)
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
                s, t = process_folder(dir_path, os.path.join(result_dir, dir_name), use_engine)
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
    parser.add_argument('--engine', default='paddleocr', choices=['paddleocr', 'easyocr'], 
                        help='选择OCR引擎: paddleocr (默认, 2x速度) 或 easyocr')
    
    args = parser.parse_args()
    
    script_base = os.path.join(os.path.dirname(os.path.abspath(__file__)), '剧本列表')
    use_engine = args.engine
    
    if args.list or (not args.script_name and not args.all):
        list_scripts(script_base)
        return
    
    if args.all:
        scripts = list_scripts(script_base)
        for script_name in scripts:
            process_script(script_base, script_name, use_engine)
    elif args.script_name:
        script_dir = os.path.join(script_base, args.script_name)
        if not os.path.exists(script_dir):
            print(f'剧本 "{args.script_name}" 不存在')
            print('\n可用剧本:')
            list_scripts(script_base)
            return
        process_script(script_base, args.script_name, use_engine)

if __name__ == '__main__':
    main()
