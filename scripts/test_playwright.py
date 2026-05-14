#!/usr/bin/env python3
"""
使用 Playwright 直接测试查询功能
"""

from playwright.sync_api import sync_playwright
import time
import base64
import requests
import json
import os

def get_vision_config():
    """获取 vision 模型配置"""
    config_path = os.path.expanduser("~/.openclaw/openclaw.json")
    
    try:
        with open(config_path, 'r') as f:
            config = json.load(f)
        
        primary_model = config.get('agents', {}).get('defaults', {}).get('model', {}).get('primary', '')
        if not primary_model:
            return None
        
        provider_key = primary_model.split("/")[0]
        model_id = primary_model.split("/")[1]
        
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

def call_vision_ocr(image_path):
    """调用多模态模型识别验证码"""
    print("\n正在调用多模态模型识别验证码...")
    
    vision_config = get_vision_config()
    if not vision_config or not vision_config.get("apiKey"):
        print("✗ 无法获取 API 配置")
        return None
    
    with open(image_path, "rb") as f:
        image_data = f.read()
    base64_data = base64.b64encode(image_data).decode("utf-8")
    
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
    
    try:
        response = requests.post(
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
    except Exception as e:
        print(f"✗ 识别失败: {e}")
        return None

def main():
    company_name = "厦门建发股份有限公司"
    
    print("=" * 70)
    print("中国执行信息公开网查询工具 - Playwright版本")
    print("=" * 70)
    
    with sync_playwright() as p:
        # 启动有头浏览器
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        
        try:
            # 打开页面
            print("\n打开网站...")
            page.goto("https://zxgk.court.gov.cn/zhzxgk/")
            page.wait_for_load_state("networkidle")
            print("✓ 页面已打开")
            
            # 填写企业名称
            print("\n填写企业名称...")
            page.fill("#pName", company_name)
            print(f"✓ 企业名称已填写: {company_name}")
            
            # 获取验证码图片
            print("\n获取验证码...")
            captcha_img = page.query_selector("#captchaImg")
            if captcha_img:
                # 截图验证码区域
                captcha_box = captcha_img.bounding_box()
                page.screenshot(path="/tmp/captcha.png", clip=captcha_box)
                print("✓ 验证码图片已保存")
                
                # 复制到 workspace 以便查看
                import shutil
                ts = int(time.time())
                shutil.copy("/tmp/captcha.png", os.path.expanduser(f"~/.openclaw/workspace/captcha_{ts}.png"))
                print(f"✓ 验证码图片已复制到 workspace/captcha_{ts}.png")
                
                # 识别验证码
                captcha = call_vision_ocr("/tmp/captcha.png")
                if not captcha:
                    print("✗ 验证码识别失败")
                    return
                
                # 填写验证码
                print("\n填写验证码...")
                page.fill("#yzm", captcha)
                print(f"✓ 验证码已填写: {captcha}")
            
            # 点击查询按钮，支持验证码错误重试
            max_retries = 5
            for attempt in range(max_retries):
                print(f"\n点击查询按钮 (尝试 {attempt + 1}/{max_retries})...")
                page.click("button:has-text('查询')")
                print("✓ 已点击查询")
                
                # 等待结果加载
                print("\n等待结果加载...")
                page.wait_for_timeout(5000)
                
                # 检查页面内容
                print("\n检查页面内容...")
                page_text = page.inner_text("body")
                
                # 检查验证码错误
                if "验证码错误" in page_text or "验证码已过期" in page_text:
                    print(f"✗ 验证码错误，准备重试...")
                    if attempt < max_retries - 1:
                        # 刷新验证码
                        print("刷新验证码...")
                        page.click("#captchaImg")
                        page.wait_for_timeout(2000)
                        
                        # 等待验证码图片更新
                        print("等待验证码图片更新...")
                        page.wait_for_timeout(1000)
                        
                        # 重新获取验证码图片
                        captcha_img = page.query_selector("#captchaImg")
                        if captcha_img:
                            # 等待验证码图片加载完成
                            page.wait_for_timeout(1000)
                            captcha_box = captcha_img.bounding_box()
                            page.screenshot(path="/tmp/captcha.png", clip=captcha_box)
                            
                            # 重新识别验证码
                            captcha = call_vision_ocr("/tmp/captcha.png")
                            if not captcha:
                                # 手动输入验证码
                                captcha = input("请输入验证码: ").strip()
                            if captcha:
                                page.fill("#yzm", captcha)
                                print(f"✓ 新验证码已填写: {captcha}")
                        continue
                    else:
                        print("✗ 验证码错误，已达最大重试次数")
                        break
                
                # 检查无数据
                if "相关的结果" in page_text and "没有找到" in page_text:
                    print("✓ 查询成功：暂无执行信息")
                    print(f"\n企业: {company_name}")
                    print("结果: 暂无执行信息")
                    break
                
                # 检查有数据
                elif "姓名" in page_text and "案号" in page_text:
                    print("✓ 查询成功：找到执行信息")
                    print(page_text[:1000])
                    break
                else:
                    print("⚠ 无法判断查询结果")
                    print(f"页面内容: {page_text[:500]}")
                    break
            
        except Exception as e:
            print(f"\n✗ 异常: {e}")
            import traceback
            traceback.print_exc()
        finally:
            # 保持浏览器打开，方便查看
            print("\n按 Enter 键关闭浏览器...")
            input()
            browser.close()

if __name__ == "__main__":
    main()
