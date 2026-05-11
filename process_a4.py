# -*- coding: utf-8 -*-
"""
处理a4文件夹下的图片OCR
"""
import os
import sys

# 添加父目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from baidu_ocr import init_ocr_client, recognize_image, resize_image

def process_a4_folder():
    base_dir = r"d:\桌面\ai测试用例整理包\剧本杀智能体\剧本列表\死者在幻夜中醒来（无水印版）"
    a4_dir = os.path.join(base_dir, "a4")
    result_dir = os.path.join(base_dir, "分析结果", "a4")
    
    client = init_ocr_client()
    
    # 处理单面
    single_dir = os.path.join(a4_dir, "单面")
    single_result = os.path.join(result_dir, "单面")
    os.makedirs(single_result, exist_ok=True)
    
    print("=== 处理单面 ===")
    process_images(single_dir, single_result, client)
    
    # 处理双面
    double_dir = os.path.join(a4_dir, "双面")
    double_result = os.path.join(result_dir, "双面")
    os.makedirs(double_result, exist_ok=True)
    
    print("\n=== 处理双面 ===")
    process_images(double_dir, double_result, client)

def process_images(folder, output_dir, client):
    """处理文件夹中的所有图片"""
    files = [f for f in os.listdir(folder) if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
    files.sort()
    
    output_file = os.path.join(output_dir, "识别结果.txt")
    if os.path.exists(output_file):
        os.remove(output_file)
    
    print(f"找到 {len(files)} 张图片")
    
    for i, filename in enumerate(files, 1):
        filepath = os.path.join(folder, filename)
        print(f"[{i}/{len(files)}] {filename}...", end=" ")
        
        result = recognize_image(filepath)
        
        with open(output_file, 'a', encoding='utf-8') as f:
            f.write(f"\n\n## {filename}\n")
            if result['success'] and result['text'].strip():
                print(f"[OK] ({result['count']} 行)")
                f.write(result['text'] + '\n')
            else:
                print(f"[FAIL] {result.get('error', 'unknown')[:50]}")
                f.write(f"[失败] {result.get('error', 'unknown')}\n")
    
    print(f"完成，结果保存到: {output_file}")

if __name__ == '__main__':
    process_a4_folder()
    print("\n=== 全部完成 ===")
