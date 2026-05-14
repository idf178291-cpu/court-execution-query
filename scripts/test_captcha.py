#!/usr/bin/env python3
"""
测试验证码大小写
"""

from playwright.sync_api import sync_playwright
import time

def test_captcha(captcha_text):
    """测试指定验证码"""
    company_name = "厦门建发股份有限公司"
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        
        try:
            page.goto("https://zxgk.court.gov.cn/zhzxgk/")
            page.wait_for_load_state("networkidle")
            
            # 填写企业名称
            page.fill("#pName", company_name)
            
            # 填写验证码
            page.fill("#yzm", captcha_text)
            
            # 点击查询
            page.click("button:has-text('查询')")
            page.wait_for_timeout(3000)
            
            # 检查页面内容
            page_text = page.inner_text("body")
            
            if "验证码错误" in page_text or "验证码已过期" in page_text:
                print(f"✗ 验证码 '{captcha_text}' 错误")
                return False
            elif "相关的结果" in page_text and "没有找到" in page_text:
                print(f"✓ 验证码 '{captcha_text}' 正确 - 暂无执行信息")
                return True
            elif "姓名" in page_text and "案号" in page_text:
                print(f"✓ 验证码 '{captcha_text}' 正确 - 找到执行信息")
                return True
            else:
                print(f"⚠ 验证码 '{captcha_text}' 结果未知")
                return False
            
        finally:
            browser.close()

def main():
    # 测试不同的大小写组合
    captcha = "7Wkx"
    
    print("测试验证码大小写...")
    print("=" * 70)
    
    # 测试原始大小写
    test_captcha(captcha)
    
    # 测试全部大写
    test_captcha(captcha.upper())
    
    # 测试全部小写
    test_captcha(captcha.lower())

if __name__ == "__main__":
    main()
