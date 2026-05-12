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
import json
import threading
from flask import Flask, render_template, request, jsonify, send_file
from io import BytesIO
from PIL import Image

# 配置 ffmpeg 路径（使用 imageio-ffmpeg 提供的 ffmpeg）
try:
    import imageio_ffmpeg
    os.environ['FFMPEG_BINARY'] = imageio_ffmpeg.get_ffmpeg_exe()
except ImportError:
    pass

# ==================== 配置 ====================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_LIST_DIR = os.path.join(BASE_DIR, '剧本列表')
CONFIG_FILE = os.path.join(BASE_DIR, 'ocr_config.json')

app = Flask(__name__)
app.secret_key = 'juben_sha_ai_agent_2024'
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024 * 1024  # 最大上传5GB
app.config['UPLOAD_FOLDER'] = SCRIPT_LIST_DIR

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

# OCR处理状态存储
_processing_scripts = {}  # {script_name: {"status": "processing"|"done"|"error", "progress": 0-100, "message": ""}}

# ==================== OCR处理模块 ====================

def load_ocr_config():
    """加载OCR配置"""
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None

def init_ocr_client():
    """初始化百度OCR客户端"""
    config = load_ocr_config()
    if config and config.get('baidu_app_id'):
        from aip import AipOcr
        return AipOcr(
            config['baidu_app_id'],
            config['baidu_api_key'],
            config['baidu_secret_key']
        )
    return None

def init_paddleocr_reader():
    """初始化PaddleOCR阅读器（懒加载）"""
    global _paddleocr_reader
    if _paddleocr_reader is None:
        try:
            from paddleocr import PaddleOCR
            _paddleocr_reader = PaddleOCR(use_angle_cls=True, lang='ch', use_gpu=False, verbose=False)
            print('[OCR] PaddleOCR 初始化成功')
        except Exception as e:
            print(f'[OCR] PaddleOCR 初始化失败: {e}')
            _paddleocr_reader = False  # False表示不可用
    return _paddleocr_reader if _paddleocr_reader else None

_paddleocr_reader = None

def resize_image(image_bytes, max_pixels=4096 * 4096):
    """调整图片大小
    
    Args:
        image_bytes: 可以是 bytes 或 BytesIO 对象
    """
    Image.MAX_IMAGE_PIXELS = None
    
    # 如果已经是 BytesIO，直接使用；否则包装成 BytesIO
    if isinstance(image_bytes, BytesIO):
        img = Image.open(image_bytes)
        # 重置读取位置
        image_bytes.seek(0)
    else:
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

def recognize_image_paddle(image_bytes):
    """使用PaddleOCR识别图片（本地OCR，优先使用）"""
    try:
        reader = init_paddleocr_reader()
        if not reader:
            return {'success': False, 'text': '', 'error': 'PaddleOCR not available'}

        # 确保image_bytes是字节数据
        if isinstance(image_bytes, BytesIO):
            image_bytes = image_bytes.getvalue()

        result = reader.ocr(image_bytes, cls=True)
        if result and result[0]:
            texts = []
            for line in result[0]:
                if line and len(line) >= 2:
                    texts.append(line[1][0])  # 获取识别文字
            if texts:
                return {'success': True, 'text': '\n'.join(texts), 'count': len(result[0])}
        return {'success': False, 'text': '', 'error': 'No text found'}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def recognize_image_baidu(image_bytes, client):
    """使用百度OCR识别图片（云端OCR，备用方案）"""
    try:
        if isinstance(image_bytes, str):
            with open(image_bytes, 'rb') as f:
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

def recognize_image_easyocr(image_bytes, reader):
    """使用EasyOCR识别图片"""
    try:
        result = reader.readtext(image_bytes)
        if result:
            texts = [item[1] for item in result]
            return {'success': True, 'text': '\n'.join(texts), 'count': len(result)}
        else:
            return {'success': False, 'text': '', 'error': 'No text found'}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def process_pdf_with_pymupdf(pdf_path, baidu_client, easyocr_reader, update_callback=None):
    """使用PyMuPDF处理PDF，优先使用本地PaddleOCR"""
    try:
        import fitz
        Image.MAX_IMAGE_PIXELS = None
        doc = fitz.open(pdf_path)
        all_texts = []
        total_pages = len(doc)
        file_name = os.path.basename(pdf_path)

        if update_callback:
            update_callback({
                "message": f"开始处理PDF: {file_name}",
                "fileName": file_name,
                "page": 0,
                "totalPages": total_pages
            })

        for j, page in enumerate(doc):
            text = page.get_text()
            if text and text.strip():
                # 有文字，直接提取，不发OCR日志
                all_texts.append(f'=== 第 {j+1} 页 ===')
                all_texts.append(text)
            else:
                # 无文字，需要OCR识别
                if update_callback:
                    update_callback({
                        "message": f"正在OCR识别第 {j+1}/{total_pages} 页",
                        "fileName": file_name,
                        "page": j + 1,
                        "totalPages": total_pages,
                        "progress": int((j + 1) / total_pages * 100)
                    })

                try:
                    pix = page.get_pixmap(dpi=100)
                    img_data = pix.tobytes("jpeg")

                    # 优先使用本地PaddleOCR（最快）
                    res = recognize_image_paddle(img_data)

                    # 如果PaddleOCR失败，尝试百度OCR
                    if not res['success'] and baidu_client:
                        res = recognize_image_baidu(img_data, baidu_client)

                    # 如果百度也失败，尝试EasyOCR
                    if not res['success'] and easyocr_reader:
                        res = recognize_image_easyocr(img_data, easyocr_reader)

                    if res['success'] and res['text'].strip():
                        all_texts.append(f'=== 第 {j+1} 页 (OCR) ===')
                        all_texts.append(res['text'])
                    else:
                        all_texts.append(f'=== 第 {j+1} 页 (识别失败) ===')
                        all_texts.append(f'[识别失败] {res.get("error", "未知错误")}')
                except Exception as ocr_error:
                    all_texts.append(f'=== 第 {j+1} 页 (识别失败) ===')
                    all_texts.append(f'[识别失败] {str(ocr_error)}')

        doc.close()
        return {
            'success': True,
            'text': '\n\n'.join(all_texts),
            'count': len(all_texts)
        }
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def _is_output_file_valid(output_file):
    """检查输出文件是否有效（成功识别）"""
    if not os.path.exists(output_file):
        return False, "文件不存在"
    
    try:
        file_size = os.path.getsize(output_file)
        if file_size == 0:
            return False, "文件为空"
        
        with open(output_file, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read(100)  # 只读前100字符检查
        
        # 检查是否是失败标记文件
        if '[识别失败]' in content or '[错误]' in content:
            return False, "上次识别失败，需要重试"
        
        if not content.strip():
            return False, "文件内容为空"
        
        return True, "有效"
    except Exception as e:
        return False, f"文件损坏: {str(e)}"


def process_file(file_path, file_index, total_files, baidu_client, easyocr_reader, update_callback=None):
    """处理单个文件，结果保存为与原文件同名的独立txt文件
    支持断点续传：自动跳过已成功处理的文件，重试失败的文件
    """
    ext = os.path.splitext(file_path)[1].lower()
    file_name = os.path.basename(file_path)

    # 检查文件是否存在
    if not os.path.exists(file_path):
        if update_callback:
            update_callback({
                "message": f"[跳过] 文件不存在: {file_name}",
                "fileName": file_name,
                "current": file_index,
                "total": total_files
            })
        return False

    # 确定输出文件路径
    output_file = None
    SCRIPT_LIST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '剧本列表')

    try:
        for script_name in os.listdir(SCRIPT_LIST_DIR):
            script_path = os.path.join(SCRIPT_LIST_DIR, script_name)
            if os.path.isdir(script_path) and file_path.startswith(script_path):
                rel_path = os.path.relpath(file_path, script_path)
                rel_name = os.path.splitext(rel_path)[0]
                result_dir = os.path.join(script_path, '分析结果')
                output_file = os.path.join(result_dir, rel_name + '.txt')
                break
    except:
        pass

    if not output_file:
        if update_callback:
            update_callback({
                "message": f"[跳过] 无法确定输出路径: {file_name}",
                "fileName": file_name,
                "current": file_index,
                "total": total_files
            })
        return False

    # 检查是否已成功处理过（断点续传）
    is_valid, valid_msg = _is_output_file_valid(output_file)
    if is_valid:
        if update_callback:
            update_callback({
                "message": f"[跳过] 已处理完成: {file_name}",
                "fileName": file_name,
                "current": file_index,
                "total": total_files
            })
        return True  # 已成功处理，跳过

    # 之前失败过或中断，需要重试
    was_incomplete = not is_valid and valid_msg != "文件不存在"
    if was_incomplete:
        if update_callback:
            update_callback({
                "message": f"[重试] {file_name}（上次: {valid_msg}）",
                "fileName": file_name,
                "current": file_index,
                "total": total_files
            })
        # 删除旧的不完整/失败文件
        try:
            if os.path.exists(output_file):
                os.remove(output_file)
        except:
            pass

    if update_callback:
        update_callback({
            "message": f"处理文件 {file_index}/{total_files}",
            "fileName": file_name,
            "current": file_index,
            "total": total_files
        })

    result = None

    try:
        # PDF处理
        if ext == '.pdf':
            result = process_pdf_with_pymupdf(file_path, baidu_client, easyocr_reader, update_callback)
        # 图片处理 - 优先使用本地PaddleOCR
        elif ext in ['.jpg', '.jpeg', '.png', '.bmp', '.gif', '.webp']:
            try:
                with open(file_path, 'rb') as f:
                    image_bytes = f.read()

                if update_callback:
                    update_callback({
                        "message": f"OCR识别图片: {file_name}",
                        "fileName": file_name,
                        "current": file_index,
                        "total": total_files
                    })

                # 优先使用本地PaddleOCR
                result = recognize_image_paddle(image_bytes)

                # 如果PaddleOCR失败，尝试百度OCR
                if not result['success'] and baidu_client:
                    result = recognize_image_baidu(image_bytes, baidu_client)

                # 如果百度也失败，尝试EasyOCR
                if not result['success'] and easyocr_reader:
                    result = recognize_image_easyocr(image_bytes, easyocr_reader)

                if not result['success']:
                    result = {'success': False, 'text': '', 'error': result.get('error', 'All OCR engines failed')}
            except Exception as img_err:
                result = {'success': False, 'text': '', 'error': f'图片读取失败: {str(img_err)}'}
        # 文档处理
        elif ext in ['.txt', '.md', '.markdown']:
            result = process_text_file(file_path)
        elif ext in ['.docx']:
            result = process_docx_file(file_path)
        elif ext in ['.doc']:
            result = process_doc_file(file_path)
        elif ext in ['.xlsx', '.xls']:
            result = process_excel_file(file_path)
        elif ext in ['.pptx', '.ppt']:
            result = process_pptx_file(file_path)
        # 音视频处理（语音识别）
        elif ext in ['.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac', '.wma']:
            result = process_audio_file(file_path, update_callback)
        elif ext in ['.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.webm']:
            result = process_video_file(file_path, update_callback)
        else:
            result = {'success': False, 'text': '', 'error': f'不支持的文件格式: {ext}'}
    except Exception as process_err:
        # 捕获处理过程中的任何异常，确保批处理不会中断
        result = {'success': False, 'text': '', 'error': f'处理过程出错: {str(process_err)}'}
        if update_callback:
            update_callback({
                "message": f"[警告] 处理 {file_name} 时出错，继续处理: {str(process_err)}",
                "fileName": file_name,
                "current": file_index,
                "total": total_files
            })

    # 保存结果为独立文件
    if output_file:
        try:
            os.makedirs(os.path.dirname(output_file), exist_ok=True)
            with open(output_file, 'w', encoding='utf-8') as f:
                if result and result.get('success') and result.get('text', '').strip():
                    f.write(result['text'] + '\n')
                    return True
                else:
                    error_msg = result.get('error', 'unknown') if result else 'unknown'
                    f.write(f'[识别失败] {error_msg}\n')
                    return False
        except Exception as save_err:
            if update_callback:
                update_callback({
                    "message": f"[错误] 保存结果失败 {file_name}: {str(save_err)}",
                })
            return False
    
    return False

def process_text_file(file_path):
    """处理文本文件 (txt, md)"""
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            text = f.read()
        return {'success': True, 'text': text, 'count': len(text.split('\n'))}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def process_docx_file(file_path):
    """处理 Word .docx 文件"""
    try:
        from docx import Document
        doc = Document(file_path)
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        
        # 提取表格
        tables_text = []
        for table in doc.tables:
            for row in table.rows:
                row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_text:
                    tables_text.append(' | '.join(row_text))
        
        full_text = '\n'.join(paragraphs)
        if tables_text:
            full_text += '\n\n### 表格内容\n' + '\n'.join(tables_text)
        
        return {'success': True, 'text': full_text, 'count': len(paragraphs)}
    except ImportError:
        return {'success': False, 'text': '', 'error': 'python-docx 未安装，请运行: pip install python-docx'}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def process_doc_file(file_path):
    """处理 Word .doc 文件 (旧版格式)"""
    try:
        import subprocess
        import tempfile
        
        # 尝试使用 libreoffice 转换
        try:
            with tempfile.NamedTemporaryFile(suffix='.docx', delete=False) as tmp:
                tmp_path = tmp.name
            
            subprocess.run([
                'soffice', '--headless', '--convert-to', 'docx', 
                '--outdir', os.path.dirname(tmp_path), file_path
            ], check=True, capture_output=True)
            
            docx_path = file_path + 'x'
            if os.path.exists(docx_path):
                result = process_docx_file(docx_path)
                os.remove(docx_path)
                return result
        except:
            pass
        
        # 回退方案：使用 antiword 或 catdoc
        try:
            import subprocess
            result = subprocess.run(['antiword', file_path], capture_output=True, text=True)
            if result.returncode == 0 and result.stdout:
                return {'success': True, 'text': result.stdout, 'count': len(result.stdout.split('\n'))}
        except:
            pass
        
        return {'success': False, 'text': '', 'error': '.doc 格式需要 LibreOffice 或 antiword 支持'}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def process_excel_file(file_path):
    """处理 Excel 文件 (.xlsx, .xls)"""
    try:
        import openpyxl
        from openpyxl import load_workbook
        
        wb = load_workbook(file_path, data_only=True)
        all_text = []
        
        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            all_text.append(f'=== 工作表: {sheet_name} ===')
            
            for row in sheet.iter_rows(values_only=True):
                row_text = [str(cell) if cell is not None else '' for cell in row]
                if any(cell.strip() for cell in row_text):
                    all_text.append(' | '.join(row_text))
            
            all_text.append('')
        
        return {'success': True, 'text': '\n'.join(all_text), 'count': len(all_text)}
    except ImportError:
        return {'success': False, 'text': '', 'error': 'openpyxl 未安装，请运行: pip install openpyxl'}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def process_pptx_file(file_path):
    """处理 PowerPoint 文件 (.pptx, .ppt)"""
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        
        prs = Presentation(file_path)
        all_text = []
        
        for i, slide in enumerate(prs.slides, 1):
            all_text.append(f'=== 幻灯片 {i} ===')
            
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    all_text.append(shape.text)
                
                # 处理表格
                if shape.has_table:
                    for row in shape.table.rows:
                        row_text = []
                        for cell in row.cells:
                            if cell.text.strip():
                                row_text.append(cell.text.strip())
                        if row_text:
                            all_text.append(' | '.join(row_text))
            
            all_text.append('')
        
        return {'success': True, 'text': '\n'.join(all_text), 'count': len(prs.slides)}
    except ImportError:
        return {'success': False, 'text': '', 'error': 'python-pptx 未安装，请运行: pip install python-pptx'}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}

def process_audio_file(file_path, update_callback=None):
    """处理音频文件，使用语音识别"""
    import json
    import wave
    import tempfile
    import subprocess
    import base64
    import requests
    
    # 读取百度API配置
    config_path = os.path.join(os.path.dirname(__file__), 'ocr_config.json')
    with open(config_path, 'r', encoding='utf-8') as f:
        config = json.load(f)
    
    # 获取 Access Token
    def get_access_token():
        auth_url = f"https://aip.baidubce.com/oauth/2.0/token?grant_type=client_credentials&client_id={config['baidu_api_key']}&client_secret={config['baidu_secret_key']}"
        response = requests.get(auth_url, timeout=30)
        result = response.json()
        if 'access_token' in result:
            return result['access_token']
        else:
            raise Exception(f"获取Token失败: {result}")
    
    # 获取 ffmpeg 路径
    try:
        import imageio_ffmpeg
        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        ffmpeg_path = 'ffmpeg'
    
    # 转换为 WAV 格式
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in ['.wav', '.aiff', '.aif', '.flac']:
        if update_callback:
            update_callback(f'正在转换音频格式: {ext} -> WAV...')
        
        temp_wav = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
        temp_wav.close()
        
        result = subprocess.run([
            ffmpeg_path, '-i', file_path, '-vn', '-acodec', 'pcm_s16le',
            '-ar', '16000', '-ac', '1', '-y', temp_wav.name
        ], capture_output=True, timeout=300)
        
        if result.returncode != 0:
            return {'success': False, 'text': '', 'error': f'音频转换失败'}
        
        file_to_process = temp_wav.name
    else:
        file_to_process = file_path
        temp_wav = None
    
    try:
        # 获取百度 Access Token
        if update_callback:
            update_callback('正在获取语音识别权限...')
        
        token = get_access_token()
        
        # 读取音频信息
        with wave.open(file_to_process, 'rb') as wf:
            framerate = wf.getframerate()
            n_frames = wf.getnframes()
        
        # 分段处理（每段60秒）
        MAX_FRAMES = 60 * 16000
        total_segments = (n_frames + MAX_FRAMES - 1) // MAX_FRAMES
        all_texts = []
        
        if update_callback:
            update_callback(f'正在识别音频（共{total_segments}段）...')
        
        with wave.open(file_to_process, 'rb') as wf:
            for i in range(total_segments):
                wf.setpos(i * MAX_FRAMES)
                frames = wf.readframes(MAX_FRAMES)
                
                # 创建临时分段文件
                with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp:
                    tmp_name = tmp.name
                
                with wave.open(tmp_name, 'wb') as tmp_wf:
                    tmp_wf.setnchannels(1)
                    tmp_wf.setsampwidth(2)
                    tmp_wf.setframerate(framerate)
                    tmp_wf.writeframes(frames)
                
                with open(tmp_name, 'rb') as f:
                    audio_data = f.read()
                
                os.remove(tmp_name)
                
                # 调用百度语音识别API
                payload = {
                    'format': 'wav',
                    'rate': 16000,
                    'channel': 1,
                    'cuid': 'audio_recognizer',
                    'token': token,
                    'dev_pid': 1537,
                    'speech': base64.b64encode(audio_data).decode('utf-8'),
                    'len': len(audio_data)
                }
                
                response = requests.post(
                    "https://vop.baidu.com/server_api",
                    json=payload,
                    headers={'Content-Type': 'application/json'},
                    timeout=60
                )
                result = response.json()
                
                if result.get('err_no') == 0:
                    text = ''.join(result.get('result', ['']))
                    all_texts.append(text)
                else:
                    # 如果某段失败，继续处理其他段
                    pass
        
        final_text = ''.join(all_texts)
        
        if final_text:
            return {'success': True, 'text': final_text, 'count': len(all_texts)}
        else:
            return {'success': False, 'text': '', 'error': '未识别到语音内容'}
            
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}
    finally:
        # 清理临时文件
        if temp_wav and os.path.exists(temp_wav.name):
            try:
                os.remove(temp_wav.name)
            except:
                pass

def process_video_file(file_path, update_callback=None):
    """处理视频文件，提取音频后使用语音识别"""
    import tempfile
    import subprocess
    
    if update_callback:
        update_callback(f'正在提取视频音频: {os.path.basename(file_path)}...')
    
    # 获取 ffmpeg 路径
    try:
        import imageio_ffmpeg
        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        ffmpeg_path = 'ffmpeg'
    
    # 创建临时音频文件
    temp_audio = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
    temp_audio.close()
    
    try:
        # 使用 ffmpeg 提取音频
        result = subprocess.run([
            ffmpeg_path, '-i', file_path, '-vn', '-acodec', 'pcm_s16le',
            '-ar', '16000', '-ac', '1', '-y', temp_audio.name
        ], capture_output=True, timeout=300)
        
        if result.returncode != 0:
            return {'success': False, 'text': '', 'error': 'ffmpeg 未安装或视频无法解码'}
        
        # 使用音频处理函数（process_audio_file 会清理临时文件）
        return process_audio_file(temp_audio.name, update_callback)
    except subprocess.TimeoutExpired:
        return {'success': False, 'text': '', 'error': '视频处理超时'}
    except Exception as e:
        return {'success': False, 'text': '', 'error': str(e)}
    finally:
        # 清理临时文件（如果音频处理函数还没清理的话）
        import time
        time.sleep(0.5)  # 等待音频处理函数完成
        if os.path.exists(temp_audio.name):
            try:
                os.remove(temp_audio.name)
            except:
                pass

def process_folder(folder_path, output_dir, baidu_client, easyocr_reader, update_callback=None):
    """处理文件夹中的所有可识别文件，每个文件输出为独立txt
    支持断点续传：自动跳过已成功处理的文件，重试失败的文件
    """
    os.makedirs(output_dir, exist_ok=True)
    
    # 支持的所有文件类型
    supported_exts = [
        # 图片
        '.jpg', '.jpeg', '.png', '.bmp', '.gif', '.webp',
        # 文档
        '.pdf', '.txt', '.md', '.markdown', '.docx', '.doc', '.xlsx', '.xls', '.pptx', '.ppt',
        # 音视频
        '.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac', '.wma',
        '.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.webm'
    ]
    
    try:
        files = [f for f in os.listdir(folder_path) 
                 if os.path.splitext(f)[1].lower() in supported_exts]
    except Exception as e:
        if update_callback:
            update_callback({"message": f"[错误] 无法读取文件夹 {folder_path}: {str(e)}"})
        return 0, 0
    
    files.sort()
    
    if not files:
        return 0, 0
    
    success_count = 0
    error_count = 0
    
    for i, file_name in enumerate(files, 1):
        file_path = os.path.join(folder_path, file_name)
        try:
            if process_file(file_path, i, len(files), baidu_client, easyocr_reader, update_callback):
                success_count += 1
        except Exception as file_err:
            # 单个文件处理失败不影响其他文件
            error_count += 1
            if update_callback:
                update_callback({
                    "message": f"[跳过] 处理失败 {file_name}: {str(file_err)}，继续处理下一个",
                    "fileName": file_name,
                    "current": i,
                    "total": len(files)
                })
            continue
    
    if error_count > 0 and update_callback:
        update_callback({
            "message": f"[完成] 成功 {success_count}/{len(files)} 个，失败 {error_count} 个"
        })
    
    return success_count, len(files)

def process_script_auto(script_dir, update_callback=None):
    """自动处理剧本的所有内容"""
    result_dir = os.path.join(script_dir, '分析结果')
    os.makedirs(result_dir, exist_ok=True)

    # 初始化OCR引擎
    baidu_client = init_ocr_client()
    easyocr_reader = None

    if not baidu_client:
        try:
            import easyocr
            easyocr_reader = easyocr.Reader(['ch_sim', 'en'], gpu=False, verbose=False)
            if update_callback:
                update_callback({"message": "使用EasyOCR进行文字识别..."})
        except ImportError:
            if update_callback:
                update_callback({"message": "警告：未配置百度OCR且EasyOCR未安装，部分功能可能不可用"})
        except Exception as e:
            if update_callback:
                update_callback({"message": f"EasyOCR初始化失败: {e}"})

    if baidu_client and update_callback:
        update_callback({"message": "使用本地PaddleOCR进行文字识别..."})

    total_success = 0
    total_files = 0

    # 支持的文件类型
    supported_exts = [
        '.jpg', '.jpeg', '.png', '.bmp', '.gif', '.webp',
        '.pdf', '.txt', '.md', '.markdown', '.docx', '.doc', '.xlsx', '.xls', '.pptx', '.ppt',
        '.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac', '.wma',
        '.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.webm'
    ]

    # 扫描所有需要处理的目录
    dirs_to_process = []

    for root, dirs, files in os.walk(script_dir):
        if '分析结果' in root:
            continue

        for dir_name in dirs:
            folder_path = os.path.join(root, dir_name)
            rel_path = os.path.relpath(folder_path, script_dir)

            has_files = any(
                os.path.splitext(f)[1].lower() in supported_exts
                for f in os.listdir(folder_path)
            )

            if has_files:
                output_subdir = os.path.join(result_dir, rel_path)
                dirs_to_process.append((folder_path, output_subdir, rel_path))

    # 处理所有找到的目录
    for i, (src_dir, out_dir, rel_path) in enumerate(dirs_to_process):
        if update_callback:
            update_callback({
                "message": f"处理目录: {rel_path}",
                "current": i + 1,
                "total": len(dirs_to_process)
            })

        s, t = process_folder(src_dir, out_dir, baidu_client, easyocr_reader, update_callback)
        total_success += s
        total_files += t
    
    # 处理根目录的文件
    root_files = [f for f in os.listdir(script_dir) 
                 if os.path.isfile(os.path.join(script_dir, f)) and 
                 os.path.splitext(f)[1].lower() in supported_exts]
    
    if root_files:
        if update_callback:
            update_callback(f'处理根目录文件...')
        s, t = process_folder(script_dir, result_dir, baidu_client, easyocr_reader, update_callback)
        total_success += s
        total_files += t
    
    return total_success, total_files

def background_process_script(script_name):
    """后台处理剧本"""
    global _processing_scripts

    script_dir = os.path.join(SCRIPT_LIST_DIR, script_name)

    def update_callback(data):
        # 支持两种格式：字符串消息 或 字典详情
        if isinstance(data, str):
            info = {"message": data}
        else:
            info = data

        _processing_scripts[script_name] = {
            "status": "processing",
            "fileName": info.get("fileName", ""),
            "page": info.get("page", 0),
            "totalPages": info.get("totalPages", 0),
            "current": info.get("current", 0),
            "total": info.get("total", 0),
            "progress": info.get("progress", -1),
            "message": info.get("message", "")
        }

    try:
        _processing_scripts[script_name] = {"status": "processing", "progress": 0, "message": "开始处理..."}

        success, total = process_script_auto(script_dir, update_callback)

        _processing_scripts[script_name] = {
            "status": "done",
            "progress": 100,
            "message": f"处理完成！成功 {success}/{total} 个文件"
        }
    except Exception as e:
        _processing_scripts[script_name] = {
            "status": "error",
            "progress": 0,
            "message": f"处理失败: {str(e)}"
        }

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

@app.route('/api/script_files/<script_name>')
def api_script_files(script_name):
    """获取剧本的文件目录结构（按源文件格式展示）"""
    from urllib.parse import unquote
    # URL解码路径（处理中文和特殊字符）
    script_name = unquote(script_name)

    script_dir = os.path.join(SCRIPT_LIST_DIR, script_name)

    # 调试日志
    print(f"[DEBUG] api_script_files: script_name={script_name}")
    print(f"[DEBUG] api_script_files: script_dir={script_dir}, exists={os.path.exists(script_dir)}")

    if not os.path.exists(script_dir):
        return jsonify({"success": False, "error": "剧本不存在"})

    def get_file_type(ext):
        """根据扩展名确定文件类型"""
        ext = ext.lower()
        if ext in ['.pdf']:
            return 'pdf'
        elif ext in ['.jpg', '.jpeg', '.png', '.bmp', '.gif', '.webp']:
            return 'image'
        elif ext in ['.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac', '.wma']:
            return 'audio'
        elif ext in ['.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.webm']:
            return 'video'
        elif ext in ['.txt', '.md', '.markdown']:
            return 'text'
        elif ext in ['.docx', '.doc']:
            return 'word'
        elif ext in ['.xlsx', '.xls']:
            return 'excel'
        elif ext in ['.pptx', '.ppt']:
            return 'ppt'
        else:
            return 'other'

    def scan_directory(path, relative_path=''):
        """递归扫描目录"""
        items = []
        try:
            for item in sorted(os.listdir(path)):
                item_path = os.path.join(path, item)
                # 重要：使用正斜杠（URL兼容），避免Windows反斜杠问题
                item_rel_path = (os.path.join(relative_path, item) if relative_path else item).replace('\\', '/')

                if os.path.isdir(item_path):
                    # 跳过分析结果目录
                    if '分析结果' in item:
                        continue
                    children = scan_directory(item_path, item_rel_path)
                    if children:  # 只返回有内容的目录
                        items.append({
                            'name': item,
                            'path': item_rel_path,
                            'type': 'folder',
                            'children': children
                        })
                elif os.path.isfile(item_path):
                    ext = os.path.splitext(item)[1]
                    file_type = get_file_type(ext)
                    if file_type != 'other':  # 只返回支持的类型
                        print(f"[DEBUG] scan_directory: file found: name={item}, path={item_rel_path}")
                        items.append({
                            'name': item,
                            'path': item_rel_path,
                            'type': 'file',
                            'fileType': file_type,
                            'ext': ext.lower()
                        })
        except PermissionError:
            pass
        return items

    files = scan_directory(script_dir)
    return jsonify({
        "success": True,
        "scriptName": script_name,
        "files": files
    })

@app.route('/api/file/<script_name>/<path:file_path>')
def api_file(script_name, file_path):
    """获取剧本的原始文件（用于预览）"""
    from urllib.parse import unquote
    import urllib.parse

    # URL解码路径（处理中文和特殊字符）
    script_name = unquote(script_name)
    file_path = unquote(file_path)

    # 替换反斜杠为正斜杠（Windows路径兼容）
    file_path = file_path.replace('\\', '/')

    script_dir = os.path.join(SCRIPT_LIST_DIR, script_name)
    full_path = os.path.join(script_dir, file_path)

    # 规范化路径
    full_path = os.path.normpath(full_path)
    script_dir = os.path.normpath(script_dir)
    script_dir_abs = os.path.abspath(script_dir)
    full_path_abs = os.path.abspath(full_path)

    # 调试日志
    print(f"[DEBUG] api_file: script_name={script_name}, file_path={file_path}")
    print(f"[DEBUG] api_file: script_dir={script_dir_abs}")
    print(f"[DEBUG] api_file: full_path={full_path_abs}, exists={os.path.exists(full_path_abs)}")

    # 安全检查：确保文件在剧本目录内
    if not full_path_abs.startswith(script_dir_abs):
        print(f"安全检查失败: {full_path_abs} 不在 {script_dir_abs} 内")
        return "文件不存在", 404
    
    if not os.path.exists(full_path_abs):
        print(f"文件不存在: {full_path_abs}")
        return "文件不存在", 404

    # 根据文件类型设置MIME类型
    ext = os.path.splitext(file_path)[1].lower()
    mime_types = {
        '.pdf': 'application/pdf',
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.png': 'image/png',
        '.gif': 'image/gif',
        '.bmp': 'image/bmp',
        '.webp': 'image/webp',
        '.mp3': 'audio/mpeg',
        '.wav': 'audio/wav',
        '.m4a': 'audio/mp4',
        '.mp4': 'video/mp4',
        '.webm': 'video/webm',
        '.txt': 'text/plain',
        '.md': 'text/markdown',
    }

    mime_type = mime_types.get(ext, 'application/octet-stream')

    try:
        return send_file(full_path_abs, mimetype=mime_type)
    except Exception as e:
        print(f"发送文件失败: {full_path_abs}, 错误: {e}")
        return f"文件读取失败: {str(e)}", 500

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

def _decode_filename(filename):
    """尝试正确解码ZIP文件中的文件名（处理编码问题）"""
    if isinstance(filename, bytes):
        # 先尝试 UTF-8
        try:
            return filename.decode('utf-8')
        except UnicodeDecodeError:
            pass
        # 再尝试 GBK（Windows默认）
        try:
            return filename.decode('gbk')
        except UnicodeDecodeError:
            pass
        # 最后用 latin-1（不会抛异常）
        return filename.decode('latin-1')
    return filename

def _safe_extract_with_encoding(zip_ref, target_dir):
    """带编码处理的ZIP解压，修复乱码文件名"""
    for member in zip_ref.namelist():
        # 正确解码文件名
        correct_name = _decode_filename(member)
        # 获取原始成员信息
        member_info = zip_ref.getinfo(member)
        
        # 构造目标路径
        target_path = os.path.join(target_dir, correct_name)
        
        # 如果文件名被错误解码，需要重命名
        if member != correct_name:
            # 创建目录（如果需要）
            parent_dir = os.path.dirname(target_path)
            if parent_dir and not os.path.exists(parent_dir):
                os.makedirs(parent_dir, exist_ok=True)
            
            # 检查源文件/目录是否存在
            source_path = os.path.join(target_dir, member)
            if os.path.exists(source_path) and source_path != target_path:
                # 重命名
                try:
                    os.rename(source_path, target_path)
                except FileExistsError:
                    os.remove(target_path)
                    os.rename(source_path, target_path)
        else:
            # 正常解压
            zip_ref.extract(member, target_dir)

def _walk_and_fix_encoding(target_dir):
    """遍历目录，修复乱码的文件和目录名"""
    # 获取所有文件（递归）
    all_items = []
    for root, dirs, files in os.walk(target_dir):
        for d in dirs:
            all_items.append((os.path.join(root, d), 'dir'))
        for f in files:
            all_items.append((os.path.join(root, f), 'file'))
    
    # 按路径长度降序处理（先处理子目录）
    all_items.sort(key=lambda x: len(x[0]), reverse=True)
    
    for old_path, item_type in all_items:
        # 尝试用各种编码解码
        parent = os.path.dirname(old_path)
        old_basename = os.path.basename(old_path)
        
        # 如果看起来已经是正常的中文（包含合理字符），跳过
        # 检测乱码特征：全是不可见字符或特殊符号
        try:
            # 尝试检测是否是乱码
            is_garbled = False
            for c in old_basename:
                code = ord(c)
                # 检测是否是乱码字符范围
                if (0x2500 <= code <= 0x2777 or  # BOX DRAWINGS 和块元素
                    c in '╔╗║╝╚╠╣╦╩╬'):  # 常见乱码字符
                    is_garbled = True
                    break
            
            if is_garbled:
                # 尝试用 UTF-8 重新解码
                try:
                    # 把当前错误解码的路径的basename取出来，尝试用UTF-8重新解码原始bytes
                    encoded_bytes = old_basename.encode('latin-1')
                    correct_name = encoded_bytes.decode('utf-8')
                    
                    if correct_name != old_basename:
                        new_path = os.path.join(parent, correct_name)
                        if not os.path.exists(new_path):
                            os.rename(old_path, new_path)
                            print(f"[编码修复] {old_basename} -> {correct_name}")
                except Exception as e:
                    print(f"[编码修复失败] {old_basename}: {e}")
        except Exception as e:
            print(f"[编码检测失败] {old_path}: {e}")

@app.route('/api/upload', methods=['POST'])
def api_upload():
    """上传并解压压缩包"""
    import zipfile
    import tarfile
    import shutil
    import uuid
    
    if 'file' not in request.files:
        return jsonify({"success": False, "error": "没有上传文件"})
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({"success": False, "error": "文件名为空"})
    
        # 获取文件名（不含扩展名）作为文件夹名
    original_name = file.filename or 'unknown'
    name_without_ext = os.path.splitext(original_name)[0]
    
    # 清理文件名，移除非法字符
    safe_name = re.sub(r'[<>:"/\\|?*]', '_', name_without_ext).strip()
    if not safe_name:
        safe_name = f"upload_{uuid.uuid4().hex[:8]}"
    
    # 目标文件夹
    target_dir = os.path.join(SCRIPT_LIST_DIR, safe_name)
    
    # 如果已存在，添加序号
    counter = 1
    base_target_dir = target_dir
    while os.path.exists(target_dir):
        target_dir = f"{base_target_dir}_{counter}"
        counter += 1
    
    try:
        # 创建目标目录
        os.makedirs(target_dir, exist_ok=True)
        
        # 创建临时文件保存上传的压缩包
        temp_path = os.path.join(target_dir, f"temp_{uuid.uuid4().hex[:8]}_{original_name}")
        file.save(temp_path)
        
        extracted = False
        total_files = 0
        
        # 解压文件
        ext = original_name.lower()
        
        # ZIP格式
        if ext.endswith('.zip'):
            try:
                with zipfile.ZipFile(temp_path, 'r') as zip_ref:
                    # 检查是否有嵌套的zip文件
                    members = zip_ref.namelist()
                    for member in members:
                        # 移除危险路径遍历
                        member_name = os.path.basename(_decode_filename(member))
                        if member_name:
                            total_files += 1
                    
                    # 使用带编码处理的解压
                    _safe_extract_with_encoding(zip_ref, target_dir)
                    extracted = True
                    
                    # 修复乱码文件名
                    _walk_and_fix_encoding(target_dir)
            except zipfile.BadZipFile:
                return jsonify({"success": False, "error": "无效的ZIP文件"})
        
        # TAR / TAR.GZ / TGZ / TAR.BZ2 / XZ 格式
        elif ext.endswith(('.tar', '.tar.gz', '.tgz', '.tar.bz2', '.gz', '.bz2', '.tar.xz', '.txz')):
            try:
                if tarfile.is_tarfile(temp_path):
                    with tarfile.open(temp_path, 'r:*') as tar_ref:
                        members = tar_ref.getmembers()
                        for member in members:
                            if member.isfile():
                                total_files += 1
                        tar_ref.extractall(target_dir)
                        extracted = True
                        # 修复TAR压缩包的乱码文件名
                        _walk_and_fix_encoding(target_dir)
            except Exception:
                return jsonify({"success": False, "error": "无效的TAR/ZIP文件"})
        
        # 7Z格式
        elif ext.endswith('.7z'):
            try:
                import py7zr
                with py7zr.SevenZipFile(temp_path, 'r') as sz_ref:
                    # 使用 py7zr 的 extractall
                    sz_ref.extractall(target_dir)
                    extracted = True
                    # py7zr不提供文件计数，设为-1
                    total_files = -1
                    # 修复7z解压后的乱码文件名
                    _walk_and_fix_encoding(target_dir)
            except ImportError:
                # 检查是否可以通过命令行调用 7z
                import subprocess
                try:
                    # 尝试使用系统安装的 7z.exe
                    result = subprocess.run(
                        ['7z', 'x', '-y', f'-o{target_dir}', temp_path],
                        capture_output=True, text=True, timeout=300
                    )
                    if result.returncode == 0:
                        extracted = True
                        total_files = -1
                        _walk_and_fix_encoding(target_dir)
                    else:
                        raise Exception("7z command failed")
                except FileNotFoundError:
                    return jsonify({
                        "success": False,
                        "error": "7Z格式需要安装 py7zr 库。请运行: pip install py7zr"
                    })
                except Exception:
                    return jsonify({
                        "success": False,
                        "error": "7Z格式解压失败，请安装 py7zr 库：pip install py7zr"
                    })
            except Exception as e:
                return jsonify({"success": False, "error": f"无效的7Z文件: {str(e)}"})

        # XZ格式（单文件）
        elif ext.endswith('.xz'):
            try:
                import lzma
                # XZ通常是tar.xz的简写，先尝试作为tar.xz处理
                if tarfile.is_tarfile(temp_path):
                    with tarfile.open(temp_path, 'r:xz') as tar_ref:
                        tar_ref.extractall(target_dir)
                        extracted = True
                else:
                    raise Exception("不是有效的tar.xz文件")
            except Exception:
                return jsonify({
                    "success": False,
                    "error": "XZ格式解压失败，请先将文件转换为ZIP格式后重试"
                })

        # RAR格式（增强支持）
        elif ext.endswith('.rar'):
            try:
                import rarfile
                with rarfile.RarFile(temp_path, 'r') as rar_ref:
                    rar_ref.extractall(target_dir)
                    extracted = True
                    # 修复RAR解压后的乱码
                    _walk_and_fix_encoding(target_dir)
            except ImportError:
                # 尝试用命令行 rar
                import subprocess
                try:
                    result = subprocess.run(
                        ['unrar', 'x', '-y', temp_path, target_dir],
                        capture_output=True, text=True, timeout=300
                    )
                    if result.returncode == 0:
                        extracted = True
                        _walk_and_fix_encoding(target_dir)
                    else:
                        raise Exception("unrar failed")
                except FileNotFoundError:
                    return jsonify({
                        "success": False,
                        "error": "RAR格式暂不支持，请安装 rarfile 库：pip install rarfile\n或使用ZIP格式上传"
                    })
                except Exception:
                    return jsonify({
                        "success": False,
                        "error": "RAR格式解压失败，请使用ZIP格式上传"
                    })
            except Exception as e:
                return jsonify({
                    "success": False,
                    "error": f"RAR格式解压失败: {str(e)}，请使用ZIP格式上传"
                })
        
        # 不支持的格式
        else:
            # 删除临时文件和目录
            if os.path.exists(temp_path):
                os.remove(temp_path)
            if os.path.exists(target_dir) and not os.listdir(target_dir):
                os.rmdir(target_dir)
            return jsonify({
                "success": False,
                "error": f"不支持的压缩格式: {ext}\n\n支持的格式：\n• ZIP (.zip)\n• TAR (.tar)\n• TAR.GZ (.tar.gz, .tgz)\n• TAR.BZ2 (.tar.bz2)\n• GZIP (.gz)\n• BZIP2 (.bz2)\n• XZ (.xz)\n• RAR (.rar)\n• 7Z (.7z)\n\n请将文件转换为 ZIP 格式后重试。"
            })
        
        # 删除临时压缩包
        if os.path.exists(temp_path):
            os.remove(temp_path)
        
        # 移动解压内容到根目录（如果只有一个子文件夹）
        extracted_dirs = [d for d in os.listdir(target_dir) 
                        if os.path.isdir(os.path.join(target_dir, d))]
        if len(extracted_dirs) == 1:
            nested_dir = os.path.join(target_dir, extracted_dirs[0])
            # 检查是否所有文件都在这个嵌套目录里
            files_in_root = [f for f in os.listdir(target_dir) 
                           if os.path.isfile(os.path.join(target_dir, f))]
            if len(files_in_root) == 0 and len(extracted_dirs) == 1:
                # 合并嵌套目录的内容到父目录
                nested_contents = os.listdir(nested_dir)
                for item in nested_contents:
                    shutil.move(os.path.join(nested_dir, item), target_dir)
                os.rmdir(nested_dir)
        
        # 获取最终文件夹名
        final_name = os.path.basename(target_dir)
        
        # 自动开始后台OCR处理
        thread = threading.Thread(
            target=background_process_script,
            args=(final_name,)
        )
        thread.daemon = True
        thread.start()
        
        return jsonify({
            "success": True, 
            "message": f"解压成功！共提取 {total_files} 个文件，正在后台自动识别..." if total_files > 0 else "解压成功！正在后台自动识别...",
            "folder": final_name,
            "path": target_dir,
            "auto_processing": True
        })
        
    except Exception as e:
        # 清理失败的文件
        if os.path.exists(target_dir):
            try:
                shutil.rmtree(target_dir)
            except:
                pass
        return jsonify({"success": False, "error": f"解压失败: {str(e)}"})

@app.route('/api/process_status/<script_name>')
def api_process_status(script_name):
    """获取剧本处理状态"""
    global _processing_scripts
    
    if script_name in _processing_scripts:
        return jsonify(_processing_scripts[script_name])
    
    # 如果没有处理记录，检查是否已处理
    status = get_script_status(script_name)
    return jsonify({
        "status": "done" if status["status"] == "已处理" else "pending",
        "progress": 100 if status["status"] == "已处理" else 0,
        "message": f"已处理 {status['files']} 个文件" if status["status"] == "已处理" else "等待处理"
    })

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
            "llm_ready": llm_ready,
            "processing_scripts": _processing_scripts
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
    # 启用多线程支持后台OCR处理
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
