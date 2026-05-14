#!/usr/bin/env python3
"""
手动输入验证码测试
"""

from playwright.sync_api import sync_playwright
import time

def main():
    company_name = "厦门建发股份有限公司"
    
    print("=" * 70)
    print("中国执行信息公开网查询工具 - 手动输入验证码")
    print("=" * 70)
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        
        try:
            print("\n打开网站...")
            page.goto("https://zxgk.court.gov.cn/zhzxgk/")
            page.wait_for_load_state("networkidle")
            print("✓ 页面已打开")
            
            print("\n填写企业名称...")
            page.fill("#pName", company_name)
            print(f"✓ 企业名称已填写: {company_name}")
            
            # 获取验证码图片
            print("\n获取验证码...")
            captcha_img = page.query_selector("#captchaImg")
            if captcha_img:
                captcha_box = captcha_img.bounding_box()
                page.screenshot(path="/tmp/captcha.png", clip=captcha_box)
                print("✓ 验证码图片已保存到 /tmp/captcha.png")
            
            # 手动输入验证码
            captcha = input("\n请输入验证码: ").strip()
            
            print("\n填写验证码...")
            page.fill("#yzm", captcha)
            print(f"✓ 验证码已填写: {captcha}")
            
            # 点击查询
            print("\n点击查询按钮...")
            page.click("button:has-text('查询')")
            print("✓ 已点击查询")
            
            # 等待结果
            print("\n等待结果加载...")
            page.wait_for_timeout(5000)
            
            # 检查页面内容
            print("\n检查页面内容...")
            page_text = page.inner_text("body")
            
            if "验证码错误" in page_text or "验证码已过期" in page_text:
                print("✗ 验证码错误")
            elif "相关的结果" in page_text and "没有找到" in page_text:
                print("✓ 查询成功：暂无执行信息")
            elif "姓名" in page_text and "案号" in page_text:
                print("✓ 查询成功：找到执行信息")
            else:
                print("⚠ 无法判断查询结果")
                print(f"页面内容: {page_text[:500]}")
            
            # 保持浏览器打开
            print("\n按 Enter 键关闭浏览器...")
            input()
            
        except Exception as e:
            print(f"\n✗ 异常: {e}")
            import traceback
            traceback.print_exc()
        finally:
            browser.close()

if __name__ == "__main__":
    main()
