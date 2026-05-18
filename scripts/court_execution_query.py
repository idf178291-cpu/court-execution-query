#!/usr/bin/env python3
"""
中国执行信息公开网查询工具 - agent-browser 版本

基于 agent-browser CLI 的浏览器自动化脚本
"""

import subprocess
import json
import re
import time
import random
import os
import base64
import argparse
import sys

COURT_URL = "https://zxgk.court.gov.cn/zhzxgk/"

def run_agent_browser(cmd, check=True):
    """执行 agent-browser 命令并返回 JSON 结果"""
    full_cmd = f"agent-browser {cmd}"
    result = subprocess.run(full_cmd, shell=True, capture_output=True, text=True)
    
    if check and result.returncode != 0:
        print(f"✗ 命令失败: {full_cmd}")
        print(f"错误: {result.stderr}")
        return None
    
    if not result.stdout.strip():
        return None
    
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return result.stdout.strip()

def find_ref_by_name(refs, pattern):
    """通过名称模式查找 ref"""
    for ref_id, info in refs.items():
        name = info.get("name", "")
        if pattern in name:
            return ref_id
    return None

def find_ref_by_role(refs, role):
    """通过角色查找 ref"""
    for ref_id, info in refs.items():
        if info.get("role") == role:
            return ref_id
    return None

def get_vision_config():
    """获取 vision 模型配置（直接读取配置文件）"""
    import os
    
    config_path = os.path.expanduser("~/.openclaw/openclaw.json")
    
    try:
        with open(config_path, 'r') as f:
            config = json.load(f)
        
        # 获取默认模型
        primary_model = config.get('agents', {}).get('defaults', {}).get('model', {}).get('primary', '')
        if not primary_model:
            return None
        
        provider_key = primary_model.split("/")[0]
        model_id = primary_model.split("/")[1]
        
        # 获取 provider 配置
        providers = config.get('models', {}).get('providers', {})
        provider_config = providers.get(provider_key, {})
        
        return {
            "baseUrl": provider_config.get("baseUrl"),
            "apiKey": provider_config.get("apiKey"),
            "model": model_id
        }
    except Exception as e:
        print(f"✗ 读取配置失败: {e}")
        return None


def call_vision_ocr(image_path, max_retries=3):
    """调用多模态模型识别验证码，带重试机制"""
    print("\n正在调用多模态模型识别验证码...")
    
    # 获取配置
    vision_config = get_vision_config()
    if not vision_config or not vision_config.get("apiKey"):
        print("✗ 无法获取 API 配置")
        return None
    
    # 读取图片并转为 base64
    with open(image_path, "rb") as f:
        image_data = f.read()
    base64_data = base64.b64encode(image_data).decode("utf-8")
    
    # 调用 API
    headers = {
        "Authorization": f"Bearer {vision_config['apiKey']}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": vision_config["model"],
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "识别图片中的验证码。验证码是4个字符，包含字母和数字，有彩色干扰线。请仔细辨认每个字符，只返回4个字符的验证码，不要任何其他内容。"},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{base64_data}"}}
                ]
            }
        ],
        "max_tokens": 20
    }
    
    import requests
    
    for attempt in range(max_retries):
        try:
            print(f"  尝试 {attempt + 1}/{max_retries}...")
            session = requests.Session()
            response = session.post(
                f"{vision_config['baseUrl']}/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=60
            )
            response.raise_for_status()
            
            result = response.json()
            text = result["choices"][0]["message"]["content"].strip()
            text = text.replace(" ", "").replace("\n", "")
            
            print(f"✓ OCR结果: {text}")
            return text
        except requests.Timeout:
            print(f"  ⚠ 第 {attempt + 1} 次请求超时")
            if attempt < max_retries - 1:
                time.sleep(2)
                continue
            else:
                print(f"✗ 所有重试都超时")
                return None
        except Exception as e:
            print(f"  ⚠ 第 {attempt + 1} 次请求失败: {e}")
            if attempt < max_retries - 1:
                time.sleep(2)
                continue
            else:
                print(f"✗ 所有重试都失败")
                return None
    
    return None

def step_1_open():
    """打开网站"""
    print("\n" + "=" * 70)
    print("步骤1: 打开网站")
    print("=" * 70)
    
    # 先关闭可能存在的旧页面和 session
    run_agent_browser("close", check=False)
    time.sleep(1)
    
    # 使用 --headed 显示浏览器窗口，并禁用自动化检测
    import os
    os.environ['AGENT_BROWSER_HEADED'] = 'true'
    result = run_agent_browser(f"--headed --args '--disable-blink-features=AutomationControlled' open {COURT_URL}")
    if not result:
        print("✗ 打开页面失败")
        return False
    
    # 等待页面加载
    time.sleep(2)
    print("✓ 页面已打开")
    return True

def step_2_snapshot():
    """获取页面结构和 refs"""
    print("\n" + "=" * 70)
    print("步骤2: 获取页面结构")
    print("=" * 70)
    
    result = run_agent_browser("snapshot -i --json")
    if not result or "data" not in result:
        print("✗ 获取 snapshot 失败")
        return None
    
    refs = result["data"].get("refs", {})
    print(f"✓ 找到 {len(refs)} 个交互元素")
    
    # 打印所有 refs 帮助调试
    print("\n页面元素列表:")
    for ref_id, info in refs.items():
        role = info.get("role", "unknown")
        name = info.get("name", "")
        print(f"  {ref_id}: [{role}] {name[:50] if name else '(无名称)'}")
    
    return refs

def step_3_find_elements(refs):
    """定位关键元素"""
    print("\n" + "=" * 70)
    print("步骤3: 定位关键元素")
    print("=" * 70)
    
    elements = {}
    
    # 查找企业名称输入框
    company_ref = find_ref_by_name(refs, "被执行人")
    if not company_ref:
        company_ref = find_ref_by_name(refs, "名称")
    if company_ref:
        elements["company_input"] = company_ref
        print(f"✓ 企业输入框: @{company_ref}")
    
    # 查找验证码输入框 - 无名称的 textbox
    captcha_input_ref = None
    for ref_id, info in refs.items():
        name = info.get("name", "")
        role = info.get("role", "")
        if role == "textbox" and not name:
            captcha_input_ref = ref_id
            break
    if captcha_input_ref:
        elements["captcha_input"] = captcha_input_ref
        print(f"✓ 验证码输入框: @{captcha_input_ref}")
    
    # 查找验证码图片 - 用于刷新验证码
    captcha_img_ref = None
    for ref_id, info in refs.items():
        role = info.get("role", "")
        name = info.get("name", "")
        # img 元素，且不是链接
        if role == "img":
            captcha_img_ref = ref_id
            break
    if captcha_img_ref:
        elements["captcha_img"] = captcha_img_ref
        print(f"✓ 验证码图片: @{captcha_img_ref}")
    else:
        # 如果没找到 img，尝试用其他方式
        print("⚠ 未找到验证码图片元素")
    
    # 查找查询按钮
    query_ref = find_ref_by_name(refs, "查询")
    if query_ref:
        elements["query_button"] = query_ref
        print(f"✓ 查询按钮: @{query_ref}")
    
    # 检查必需元素
    required = ["company_input", "captcha_input", "query_button"]
    missing = [r for r in required if r not in elements]
    
    if missing:
        print(f"✗ 缺少必需元素: {missing}")
        return None
    
    return elements

def step_4_fill_company(elements, company_name):
    """填写企业名称"""
    print("\n" + "=" * 70)
    print("步骤4: 填写企业名称")
    print("=" * 70)
    
    ref = elements["company_input"]
    result = run_agent_browser(f'fill @{ref} "{company_name}"')
    
    if result:
        print(f"✓ 企业名称已填写: {company_name}")
        return True
    else:
        print("✗ 填写企业名称失败")
        return False

def step_5_screenshot_and_recognize(elements, company_name=""):
    """截图并识别验证码 - 通过浏览器截图获取验证码区域"""
    print("\n" + "=" * 70)
    print("步骤5: 截图识别验证码")
    print("=" * 70)
    
    # 生成带时间戳和企业名称的截图路径
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    safe_name = re.sub(r'[^\w\u4e00-\u9fff]', '_', company_name) if company_name else "unknown"
    screenshot_path = f"/tmp/court_captcha_{safe_name}_{timestamp}.png"
    full_page_path = f"/tmp/court_fullpage_{safe_name}_{timestamp}.png"
    
    # 获取验证码图片元素的位置和src
    js_code = """
    (function() {
        var img = document.querySelector('#captchaImg');
        if (!img) return 'NO_IMG';
        var rect = img.getBoundingClientRect();
        return JSON.stringify({
            x: rect.x,
            y: rect.y,
            width: rect.width,
            height: rect.height,
            src: img.src
        });
    })()
    """
    
    result = run_agent_browser(f'eval "{js_code}"', check=False)
    captcha_url = None
    
    if result and result != 'NO_IMG':
        try:
            import json
            rect_info = json.loads(result)
            x, y, w, h = rect_info['x'], rect_info['y'], rect_info['width'], rect_info['height']
            captcha_url = rect_info.get('src')
            print(f"✓ 验证码位置: x={x}, y={y}, w={w}, h={h}")
            print(f"✓ 验证码URL: {captcha_url}")
            
            # 等待验证码图片完全加载
            time.sleep(0.5)
            
            # 截图整个页面
            run_agent_browser(f'screenshot {full_page_path}', check=False)
            
            # 用 PIL 裁剪出验证码区域
            from PIL import Image
            img = Image.open(full_page_path)
            # 增加一些边距确保完整
            left = max(0, int(x) - 5)
            top = max(0, int(y) - 5)
            right = min(img.width, int(x + w) + 5)
            bottom = min(img.height, int(y + h) + 5)
            cropped = img.crop((left, top, right, bottom))
            cropped.save(screenshot_path)
            print(f"✓ 验证码图片已裁剪: {screenshot_path} ({cropped.width}x{cropped.height})")
        except Exception as e:
            print(f"⚠ 裁剪验证码失败: {e}，尝试其他方式")
            result = None
    else:
        result = None
    
    # 方式2: 直接下载验证码图片
    if not result and captcha_url:
        try:
            import requests
            response = requests.get(captcha_url, 
                                  headers={
                                      "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                                      "Referer": "https://zxgk.court.gov.cn/zhzxgk/"
                                  },
                                  timeout=10)
            if response.status_code == 200:
                with open(screenshot_path, "wb") as f:
                    f.write(response.content)
                print(f"✓ 验证码图片已下载: {screenshot_path}")
            else:
                print(f"✗ 下载验证码图片失败: {response.status_code}")
                return None
        except Exception as e:
            print(f"✗ 下载验证码图片失败: {e}")
            return None
    
    if not result and not captcha_url:
        print("⚠ 无法获取验证码图片")
        return None
    
    # 使用 vision API 识别验证码（带重试）
    captcha = call_vision_ocr(screenshot_path)
    if not captcha:
        print("✗ 验证码识别失败")
        return None
    
    print(f"✓ 验证码识别结果: {captcha}")
    return captcha

def step_6_fill_captcha(elements, captcha):
    """填写验证码"""
    print("\n" + "=" * 70)
    print("步骤6: 填写验证码")
    print("=" * 70)
    
    ref = elements["captcha_input"]
    result = run_agent_browser(f'fill @{ref} "{captcha}"')
    
    if result:
        print(f"✓ 验证码已填写")
        return True
    else:
        print("✗ 填写验证码失败")
        return False

def step_7_click_query(elements):
    """点击查询按钮"""
    print("\n" + "=" * 70)
    print("步骤7: 点击查询按钮")
    print("=" * 70)
    
    ref = elements["query_button"]
    result = run_agent_browser(f'click @{ref}')
    
    if result:
        print("✓ 已点击查询")
        # 增加等待时间，让页面加载结果
        time.sleep(5)
        return True
    else:
        print("✗ 点击查询失败")
        return False

def refresh_captcha(elements):
    """刷新验证码 - 点击验证码图片触发刷新，并清空输入框"""
    print("\n" + "=" * 70)
    print("刷新验证码")
    print("=" * 70)
    
    # 清空验证码输入框
    captcha_input_ref = elements.get("captcha_input")
    if captcha_input_ref:
        run_agent_browser(f'fill @{captcha_input_ref} ""', check=False)
        print("✓ 已清空验证码输入框")
    
    # 方式1: 如果有 ref，点击验证码图片
    captcha_img_ref = elements.get("captcha_img")
    if captcha_img_ref:
        run_agent_browser(f'click @{captcha_img_ref}', check=False)
        time.sleep(1)
        print("✓ 已点击验证码图片刷新(ref)")
        return True
    
    # 方式2: 用 JavaScript 点击验证码图片（img 不是交互元素，snapshot -i 中无 ref）
    result = run_agent_browser('eval "document.querySelector(\'#captchaImg\').click()"', check=False)
    if result:
        time.sleep(1)
        print("✓ 已点击验证码图片刷新(JS)")
        return True
    
    # 备用方案：点击输入框（不会刷新验证码，只是重新聚焦）
    if captcha_input_ref:
        run_agent_browser(f'click @{captcha_input_ref}', check=False)
        time.sleep(3)
        print("⚠ 已点击验证码输入框（不会刷新验证码）")
        return True
    
    print("✗ 刷新验证码失败")
    return False


def step_8_check_result(elements, company_name=""):
    """点击查询后判断结果，支持验证码错误重试（最多5次）"""
    max_retries = 5
    
    for attempt in range(max_retries):
        print(f"\n{'=' * 70}")
        print(f"步骤8: 判断查询结果 (第{attempt + 1}次尝试)")
        print(f"{'=' * 70}")
        
        # 等待页面响应（给结果页面加载时间）
        time.sleep(6)
        
        # 重新获取 snapshot（先获取完整内容，再获取交互元素）
        result_full = run_agent_browser("snapshot --json")
        result_interactive = run_agent_browser("snapshot -i --json")
        
        if not result_full:
            print("✗ 获取结果失败")
            if attempt < max_retries - 1:
                continue
            return None, "error"
        
        # 使用完整 snapshot 进行文本判断
        full_snapshot_text = result_full["data"].get("snapshot", "")
        # 使用交互 snapshot 获取 refs
        interactive_snapshot_text = result_interactive["data"].get("snapshot", "") if result_interactive else ""
        
        # 调试：打印页面内容片段
        print(f"页面内容片段: {full_snapshot_text[:500]}")
        
        # 情况1: 查询成功但无数据（优先判断，避免与验证码错误混淆）
        # 页面显示："在全国范围内没有找到相关的结果" 或类似文本
        if "相关的结果" in full_snapshot_text and "没有找到" in full_snapshot_text:
            print("✓ 查询成功：暂无执行信息")
            return full_snapshot_text, "no_data"
        
        # 情况2: 查询成功，有执行信息
        # 查询成功后页面会有"查看"链接和分页按钮
        has_view_links = "查看" in interactive_snapshot_text
        has_pagination = "首页" in interactive_snapshot_text or "上一页" in interactive_snapshot_text or "下一页" in interactive_snapshot_text
        
        if has_view_links and has_pagination:
            print("✓ 查询成功：找到执行信息")
            return full_snapshot_text, "has_data"
        
        # 情况3: 验证码错误
        if "验证码错误" in full_snapshot_text or "验证码已过期" in full_snapshot_text:
            print(f"✗ 检测到验证码错误或已过期")
            
            if attempt < max_retries - 1:
                print(f"准备第{attempt + 2}次尝试...")
                
                # 刷新验证码
                if not refresh_captcha(elements):
                    continue
                
                # 重新识别验证码
                new_captcha = step_5_screenshot_and_recognize(elements, company_name)
                if not new_captcha:
                    continue
                
                # 重新填写验证码
                if not step_6_fill_captcha(elements, new_captcha):
                    continue
                
                # 重新触发查询
                if not step_7_click_query(elements):
                    continue
                
                # 继续下一次循环判断结果
                continue
            else:
                print(f"✗ 验证码错误，已达最大重试次数({max_retries}次)")
                return snapshot_text, "captcha_error"
        
        # 情况4: 页面还是表单（查询未生效）
        # 注意：查询后页面结构可能变化，需要更精确的判断
        has_form = "被执行人姓名/名称:" in interactive_snapshot_text and "查询" in interactive_snapshot_text
        # 检查是否没有结果表格的特征
        has_result_table = "姓名" in full_snapshot_text and "案号" in full_snapshot_text
        # 已经查询成功但无数据的情况（避免误判为页面未变化）
        is_no_data = "相关的结果" in full_snapshot_text and "没有找到" in full_snapshot_text
        
        if has_form and not has_result_table and not is_no_data:
            print("⚠ 页面未变化，查询未生效（可能验证码错误）")
            
            if attempt < max_retries - 1:
                print(f"准备第{attempt + 2}次尝试...")
                
                # 等待一下再刷新验证码
                time.sleep(1)
                
                # 刷新验证码
                if not refresh_captcha(elements):
                    continue
                
                # 重新识别验证码
                new_captcha = step_5_screenshot_and_recognize(elements, company_name)
                if not new_captcha:
                    continue
                
                # 重新填写验证码
                if not step_6_fill_captcha(elements, new_captcha):
                    continue
                
                # 短暂等待后点击查询
                time.sleep(0.5)
                
                # 重新触发查询
                if not step_7_click_query(elements):
                    continue
                
                # 继续下一次循环判断结果
                continue
            else:
                print(f"✗ 查询未生效，已达最大重试次数({max_retries}次)")
                return snapshot_text, "no_change"
        
        # 情况5: 页面无交互元素（可能是查询结果页面加载中或无数据）
        if "(no interactive elements)" in interactive_snapshot_text:
            print("⚠ 页面无交互元素，等待页面加载...")
            time.sleep(3)
            
            # 重新获取完整 snapshot
            result = run_agent_browser("snapshot --json")
            if result and "data" in result:
                full_snapshot = result["data"].get("snapshot", "")
                print(f"完整页面内容片段: {full_snapshot[:500]}")
                
                # 检查是否有"没有找到相关的结果"文本
                if "相关的结果" in full_snapshot and "没有找到" in full_snapshot:
                    print("✓ 查询成功：暂无执行信息")
                    return full_snapshot, "no_data"
                
                # 检查是否有结果表格
                if "姓名" in full_snapshot and "案号" in full_snapshot:
                    print("✓ 查询成功：找到执行信息")
                    return full_snapshot, "has_data"
            
            print("⚠ 页面加载后仍无法判断")
            return full_snapshot_text, "unknown"
        
        # 未知情况
        print("⚠ 无法判断查询结果")
        print(f"页面内容片段: {full_snapshot_text[:500]}")
        return full_snapshot_text, "unknown"
    
    return None, "max_retries"


def step_9_click_first_view():
    """点击第一条记录的'查看'链接，打开详情页面"""
    print("\n" + "=" * 70)
    print("步骤9: 点击第一条记录查看详情")
    print("=" * 70)
    
    # 获取当前页面的 snapshot，找到第一个"查看"链接
    result = run_agent_browser("snapshot -i --json")
    if not result:
        print("✗ 获取页面结构失败")
        return False
    
    refs = result["data"].get("refs", {})
    
    # 查找第一个"查看"链接
    view_ref = None
    for ref_id, info in refs.items():
        if info.get("name") == "查看":
            view_ref = ref_id
            break
    
    if not view_ref:
        print("✗ 未找到'查看'链接")
        return False
    
    print(f"✓ 找到'查看'链接: @{view_ref}")
    
    # 点击"查看"链接
    click_result = run_agent_browser(f'click @{view_ref}')
    if not click_result:
        print("✗ 点击'查看'链接失败")
        return False
    
    print("✓ 已点击'查看'链接")
    
    # 等待新页面加载
    time.sleep(3)
    
    return True


def step_10_get_detail_content():
    """获取详情页面的所有内容"""
    print("\n" + "=" * 70)
    print("步骤10: 获取详情页面内容")
    print("=" * 70)
    
    # 获取页面完整内容（包括非交互元素）
    result = run_agent_browser("snapshot --json")
    if not result:
        print("✗ 获取详情页面失败")
        return None
    
    snapshot_text = result["data"].get("snapshot", "")
    
    # 同时获取页面 URL
    url_result = run_agent_browser("eval 'document.location.href'", check=False)
    current_url = url_result if url_result else "未知URL"
    
    print(f"✓ 详情页面已获取")
    print(f"✓ 页面URL: {current_url}")
    
    return {
        "url": current_url,
        "content": snapshot_text
    }


def step_11_save_to_md(company_name, detail_data):
    """将详情内容保存为 Markdown 文件"""
    print("\n" + "=" * 70)
    print("步骤11: 保存结果到 Markdown 文件")
    print("=" * 70)
    
    # 生成文件名（使用公司名+时间戳）
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    safe_name = re.sub(r'[^\w\u4e00-\u9fff]', '_', company_name)
    filename = f"{safe_name}_{timestamp}.md"
    
    # 保存到 workspace/downloads 目录
    downloads_dir = os.path.expanduser("~/.openclaw/workspace/downloads")
    os.makedirs(downloads_dir, exist_ok=True)
    filepath = os.path.join(downloads_dir, filename)
    
    # 构建 Markdown 内容
    md_content = f"""# 执行信息查询结果

## 查询企业
{company_name}

## 查询时间
{time.strftime("%Y-%m-%d %H:%M:%S")}

## 详情页面URL
{detail_data['url']}

## 页面内容

```
{detail_data['content']}
```

---
*数据来源于中国执行信息公开网*
"""
    
    # 保存文件
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(md_content)
        print(f"✓ 结果已保存: {filepath}")
        return filepath
    except Exception as e:
        print(f"✗ 保存文件失败: {e}")
        return None

def main():
    parser = argparse.ArgumentParser(description="中国执行信息公开网查询工具")
    parser.add_argument("--company", "-c", help="企业名称", default=None)
    args = parser.parse_args()

    print("=" * 70)
    print("中国执行信息公开网查询工具")
    print("=" * 70)
    
    if args.company:
        company_name = args.company.strip()
    else:
        company_name = input("\n请输入企业名称: ").strip()
    
    if not company_name:
        print("企业名称不能为空")
        return
    
    try:
        # 步骤1: 打开页面
        if not step_1_open():
            return
        
        # 步骤2: 获取页面结构
        refs = step_2_snapshot()
        if not refs:
            return
        
        # 步骤3: 定位元素
        elements = step_3_find_elements(refs)
        if not elements:
            return
        
        # 步骤4: 填写企业名称
        if not step_4_fill_company(elements, company_name):
            return
        
        # 步骤5: 截图识别验证码
        captcha = step_5_screenshot_and_recognize(elements, company_name)
        if not captcha:
            return
        
        # 步骤6: 填写验证码
        if not step_6_fill_captcha(elements, captcha):
            return
        
        # 短暂等待
        time.sleep(random.uniform(0.5, 1.0))
        
        # 步骤7: 点击查询
        if not step_7_click_query(elements):
            return
        
        # 步骤8: 判断结果（支持验证码错误重试，最多5次）
        result_text, status = step_8_check_result(elements, company_name)
        
        if status == "captcha_error":
            print(f"\n✗ 验证码错误，已重试5次，请检查验证码识别或手动查询")
            return
        
        if status == "no_data":
            print("\n" + "=" * 70)
            print("查询结果")
            print("=" * 70)
            print(f"企业: {company_name}")
            print("结果: 暂无执行信息")
            
            # 无数据时也生成 Markdown 文件
            no_data_content = f"""# 执行信息查询结果

## 查询企业
{company_name}

## 查询时间
{time.strftime("%Y-%m-%d %H:%M:%S")}

## 查询结果
在全国法院（包含地方各级法院）范围内没有找到 {company_name} 相关的结果。

该企业/个人当前暂无执行信息（被执行人、失信被执行人、限制消费人员等）。

---
*数据来源于中国执行信息公开网*
"""
            saved_path = step_11_save_to_md(company_name, {
                "url": COURT_URL,
                "content": no_data_content
            })
            if saved_path:
                print(f"\n✓ 查询完成，结果已保存到: {saved_path}")
            else:
                print("\n⚠ 查询完成，但保存文件失败")
            return
        
        if status == "has_data":
            print("\n" + "=" * 70)
            print("查询结果")
            print("=" * 70)
            print(result_text[:5000])
            
            # 步骤9: 点击第一条记录的"查看"链接
            if step_9_click_first_view():
                # 步骤10: 获取详情页面内容
                detail_data = step_10_get_detail_content()
                if detail_data:
                    # 步骤11: 保存到 Markdown 文件
                    saved_path = step_11_save_to_md(company_name, detail_data)
                    if saved_path:
                        print(f"\n✓ 查询完成，结果已保存到: {saved_path}")
                    else:
                        print("\n⚠ 查询完成，但保存文件失败")
                else:
                    print("\n⚠ 查询完成，但获取详情失败")
            else:
                print("\n⚠ 查询完成，但点击'查看'链接失败")
            return
        
        if status == "no_change":
            print("\n⚠ 查询未生效，页面无变化")
            print("可能原因：")
            print("1. 验证码识别错误")
            print("2. 网站需要其他操作")
            print("3. 网络延迟")
            return
        
        # 其他情况
        print("\n" + "=" * 70)
        print("查询结果")
        print("=" * 70)
        print(result_text[:5000])
        print(f"\n查询状态: {status}")
        
    except Exception as e:
        print(f"\n✗ 异常: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()