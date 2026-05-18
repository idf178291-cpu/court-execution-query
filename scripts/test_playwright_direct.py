#!/usr/bin/env python3
"""使用 Playwright 直接测试查询"""

from playwright.sync_api import sync_playwright
import time

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    page = browser.new_page()
    
    # 打开页面
    page.goto("https://zxgk.court.gov.cn/zhzxgk/")
    time.sleep(3)
    
    # 填写企业名称
    page.fill("#pName", "中国建设银行股份有限公司")
    
    # 获取验证码图片
    captcha_img = page.query_selector("#captchaImg")
    if captcha_img:
        # 截图验证码
        captcha_img.screenshot(path="/tmp/captcha_playwright.png")
        print("验证码已保存到 /tmp/captcha_playwright.png")
        
        # 这里需要手动输入验证码
        captcha = input("请输入验证码: ")
        page.fill("#yzm", captcha)
        
        # 点击查询
        page.click("button.btn-zxgk.btn-block:not(.moible-btn)")
        time.sleep(5)
        
        # 检查结果
        print("当前URL:", page.url)
        print("页面标题:", page.title())
        
        # 检查是否有错误信息
        alert = page.query_selector(".alert")
        if alert:
            print("错误信息:", alert.inner_text())
        
        # 检查页面内容
        content = page.inner_text("body")
        if "没有找到" in content:
            print("查询结果: 暂无执行信息")
        elif "查看" in content:
            print("查询结果: 有执行信息")
        else:
            print("页面内容:", content[:500])
    
    browser.close()
