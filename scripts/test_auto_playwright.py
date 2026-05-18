#!/usr/bin/env python3
"""使用 Playwright 自动测试查询"""

from playwright.sync_api import sync_playwright
import time
import base64
import requests
import json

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

import os

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    page = browser.new_page()
    
    # 打开页面
    page.goto("https://zxgk.court.gov.cn/zhzxgk/")
    time.sleep(3)
    
    # 填写企业名称
    page.fill("#pName", "中国建设银行股份有限公司")
    print("✓ 企业名称已填写")
    
    # 获取验证码图片
    captcha_img = page.query_selector("#captchaImg")
    if captcha_img:
        # 截图验证码
        captcha_path = "/tmp/captcha_playwright_auto.png"
        captcha_img.screenshot(path=captcha_path)
        print(f"✓ 验证码已保存到 {captcha_path}")
        
        # 使用 vision API 识别
        captcha = call_vision_ocr(captcha_path)
        if captcha:
            page.fill("#yzm", captcha)
            print(f"✓ 验证码已填写: {captcha}")
            
            # 点击查询
            page.click("button.btn-zxgk.btn-block:not(.moible-btn)")
            print("✓ 已点击查询")
            time.sleep(5)
            
            # 检查结果
            print(f"当前URL: {page.url}")
            print(f"页面标题: {page.title()}")
            
            # 检查是否有错误信息
            alert = page.query_selector(".alert")
            if alert:
                print(f"错误信息: {alert.inner_text()}")
            
            # 检查页面内容
            content = page.inner_text("body")
            if "没有找到" in content and "相关的结果" in content:
                print("✓ 查询结果: 暂无执行信息")
            elif "查看" in content:
                print("✓ 查询结果: 有执行信息")
            else:
                print(f"页面内容: {content[:500]}")
        else:
            print("✗ 验证码识别失败")
    else:
        print("✗ 未找到验证码图片")
    
    browser.close()
