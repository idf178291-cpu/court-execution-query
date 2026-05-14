# Court Execution Query Skill - 详细设计文档

## 1. 项目概述

### 1.1 功能目标
自动化查询中国执行信息公开网（https://zxgk.court.gov.cn）的企业执行信息，包括：
- 被执行人信息
- 失信被执行人信息
- 限制消费人员信息
- 终本案件信息

### 1.2 技术栈
- **浏览器自动化**: agent-browser CLI（基于 Playwright）
- **验证码识别**: 多模态大模型（Vision API）
- **编程语言**: Python 3.x
- **依赖库**: Pillow（图像处理）、requests（HTTP请求）

---

## 2. 系统架构

### 2.1 整体流程

```
┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│  1. 打开页面  │ -> │ 2. 获取结构  │ -> │ 3. 定位元素  │
└─────────────┘    └─────────────┘    └─────────────┘
                                              │
┌─────────────┐    ┌─────────────┐    ┌─────▼───────┐
│ 6. 填写验证码 │ <- │ 5. 识别验证码 │ <- │ 4. 填写企业名 │
└─────────────┘    └─────────────┘    └─────────────┘
       │
┌─────▼───────┐    ┌─────────────┐    ┌─────────────┐
│ 7. 点击查询  │ -> │ 8. 判断结果  │ -> │ 9. 点击详情  │
└─────────────┘    └─────────────┘    └─────────────┘
                                              │
┌─────────────┐    ┌─────────────┐
│ 11. 保存MD  │ <- │ 10. 获取内容 │
└─────────────┘    └─────────────┘
```

### 2.2 核心模块

| 模块 | 函数 | 职责 |
|------|------|------|
| 浏览器控制 | `run_agent_browser()` | 执行 agent-browser CLI 命令 |
| 元素定位 | `find_ref_by_name()` / `find_ref_by_role()` | 通过名称/角色查找页面元素 |
| 验证码处理 | `call_vision_ocr()` | 调用大模型识别验证码 |
| 结果判断 | `step_8_check_result()` | 判断查询结果状态 |
| 数据保存 | `step_11_save_to_md()` | 保存结果为 Markdown 文件 |

---

## 3. 关键技术点

### 3.1 反爬虫绕过

**问题**: 网站检测自动化工具，页面 body 被清空

**解决方案**:
```bash
agent-browser --headed --args '--disable-blink-features=AutomationControlled' open <url>
```

- `--headed`: 显示浏览器窗口（避免 headless 检测）
- `--disable-blink-features=AutomationControlled`: 移除自动化标记

**代码实现**:
```python
def step_1_open():
    """打开网站"""
    # 先关闭可能存在的旧页面
    run_agent_browser("close", check=False)
    
    # 使用 --headed 显示浏览器窗口，并用 --args 隐藏自动化特征
    result = run_agent_browser(f"--headed --args '--disable-blink-features=AutomationControlled' open {COURT_URL}")
    if not result:
        print("✗ 打开页面失败")
        return False
    
    # 等待页面加载
    time.sleep(2)
    print("✓ 页面已打开")
    return True
```

### 3.2 验证码处理流程

```
获取验证码位置 (JS getBoundingClientRect)
        |
        ▼
截图整个页面 -> 裁剪验证码区域 (PIL)
        |
        ▼
调用 Vision API 识别验证码
        |
        ▼
填写验证码 -> 点击查询
        |
        ▼
   验证码错误?
        |
   是 -> 刷新验证码 -> 重新识别（最多5次）
   否 -> 继续查询
```

**验证码刷新机制**:
- 清空输入框（避免新旧验证码拼接）
- JavaScript 点击 `#captchaImg`（img 不是交互元素，无 ref）
- 等待 1 秒让验证码更新

**代码实现**:
```python
def refresh_captcha(elements):
    """刷新验证码 - 点击验证码图片触发刷新，并清空输入框"""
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
```

### 3.3 结果判断逻辑

**判断优先级**（从高到低）:

1. **验证码错误**: 包含"验证码错误"或"验证码已过期"
2. **查询成功有数据**: 包含"查看"链接 + 分页按钮
3. **查询成功无数据**: 包含"没有找到关键字"或"在全国范围内没有找到"
4. **查询未生效**: 页面仍有表单元素但无结果表格

**关键经验**: 优先判断成功条件，避免把成功误判为失败

**代码实现**:
```python
def step_8_check_result(elements, company_name):
    """点击查询后判断结果，支持验证码错误重试（最多5次）"""
    max_retries = 5
    
    for attempt in range(max_retries):
        # 等待页面响应（给结果页面加载时间）
        time.sleep(6)
        
        # 重新获取 snapshot
        result = run_agent_browser("snapshot -i --json")
        if not result:
            print("✗ 获取结果失败")
            if attempt < max_retries - 1:
                continue
            return None, "error"
        
        snapshot_text = result["data"].get("snapshot", "")
        
        # 情况1: 验证码错误 - 优先判断
        if "验证码错误" in snapshot_text or "验证码已过期" in snapshot_text:
            print(f"✗ 检测到验证码错误或已过期")
            
            if attempt < max_retries - 1:
                print(f"准备第{attempt + 2}次尝试...")
                
                # 刷新验证码
                if not refresh_captcha(elements):
                    continue
                
                # 重新识别验证码
                new_captcha = step_5_screenshot_and_recognize(elements)
                if not new_captcha:
                    continue
                
                # 重新填写验证码
                if not step_6_fill_captcha(elements, new_captcha):
                    continue
                
                # 重新点击查询
                if not step_7_click_query(elements):
                    continue
                
                # 继续下一次循环判断结果
                continue
            else:
                print(f"✗ 验证码错误，已达最大重试次数({max_retries}次)")
                return snapshot_text, "captcha_error"
        
        # 情况2: 查询成功，有执行信息（优先判断成功）
        # 查询成功后页面会有"查看"链接和分页按钮
        has_view_links = "查看" in snapshot_text
        has_pagination = "首页" in snapshot_text or "上一页" in snapshot_text or "下一页" in snapshot_text
        
        if has_view_links and has_pagination:
            print("✓ 查询成功：找到执行信息")
            return snapshot_text, "has_data"
        
        # 情况3: 查询成功但无数据
        if "没有找到关键字" in snapshot_text or "在全国范围内没有找到" in snapshot_text:
            print("✓ 查询成功：暂无执行信息")
            return snapshot_text, "no_data"
        
        # 情况4: 页面还是表单（查询未生效）
        has_form = "被执行人姓名/名称:" in snapshot_text and "查询" in snapshot_text
        has_result_table = "姓名" in snapshot_text and "案号" in snapshot_text
        
        if has_form and not has_result_table:
            print("⚠ 页面未变化，查询未生效（可能验证码错误）")
            
            if attempt < max_retries - 1:
                print(f"准备第{attempt + 2}次尝试...")
                
                # 等待一下再刷新验证码
                time.sleep(1)
                
                # 刷新验证码
                if not refresh_captcha(elements):
                    continue
                
                # 重新识别验证码
                new_captcha = step_5_screenshot_and_recognize(elements)
                if not new_captcha:
                    continue
                
                # 重新填写验证码
                if not step_6_fill_captcha(elements, new_captcha):
                    continue
                
                # 短暂等待后点击查询
                time.sleep(0.5)
                
                # 重新点击查询
                if not step_7_click_query(elements):
                    continue
                
                # 继续下一次循环判断结果
                continue
            else:
                print(f"✗ 查询未生效，已达最大重试次数({max_retries}次)")
                return snapshot_text, "no_change"
        
        # 未知情况
        print("⚠ 无法判断查询结果")
        return snapshot_text, "unknown"
    
    return None, "max_retries"
```

---

## 4. 函数详细设计

### 4.1 核心函数列表

| 函数 | 输入 | 输出 | 职责 |
|------|------|------|------|
| `step_1_open()` | 无 | bool | 打开网站，启用反检测 |
| `step_2_snapshot()` | 无 | dict | 获取页面交互元素结构 |
| `step_3_find_elements()` | refs | dict | 定位输入框、验证码、查询按钮 |
| `step_4_fill_company()` | elements, name | bool | 填写企业名称 |
| `step_5_screenshot_and_recognize()` | elements | str | 截图并识别验证码 |
| `step_6_fill_captcha()` | elements, captcha | bool | 填写验证码 |
| `step_7_click_query()` | elements | bool | 点击查询按钮 |
| `step_8_check_result()` | elements, name | (text, status) | 判断查询结果 |
| `step_9_click_first_view()` | 无 | bool | 点击第一条查看链接 |
| `step_10_get_detail_content()` | 无 | dict | 获取详情页面内容 |
| `step_11_save_to_md()` | name, data | str | 保存为 Markdown |

### 4.2 错误处理策略

| 错误类型 | 处理方式 | 重试次数 |
|---------|---------|---------|
| 验证码识别错误 | 刷新验证码重新识别 | 5次 |
| API 请求超时 | 等待 2 秒后重试 | 3次 |
| 页面加载失败 | 终止流程 | 0次 |
| 元素定位失败 | 终止流程 | 0次 |

### 4.3 详细函数实现

#### 4.3.1 `run_agent_browser(cmd, check=True)`

**功能**: 执行 agent-browser CLI 命令并返回 JSON 结果

**参数**:
- `cmd`: 要执行的命令字符串
- `check`: 是否检查返回码，默认为 True

**返回值**:
- 成功: 解析后的 JSON 对象或字符串
- 失败: None

**实现细节**:
```python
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
```

#### 4.3.2 `call_vision_ocr(image_path, max_retries=3)`

**功能**: 调用多模态模型识别验证码

**参数**:
- `image_path`: 验证码图片路径
- `max_retries`: 最大重试次数，默认 3

**返回值**:
- 成功: 识别出的验证码字符串
- 失败: None

**实现细节**:
```python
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
```

---

## 5. 配置管理

### 5.1 Vision API 配置

从 `~/.openclaw/openclaw.json` 读取:
```json
{
  "agents": {
    "defaults": {
      "model": {
        "primary": "provider/model-name"
      }
    }
  },
  "models": {
    "providers": {
      "provider": {
        "baseUrl": "https://api.example.com",
        "apiKey": "sk-xxx"
      }
    }
  }
}
```

**配置读取实现**:
```python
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
```

### 5.2 命令行参数

```bash
python court_execution_query.py --company "企业名称"
```

| 参数 | 说明 | 必填 |
|------|------|------|
| `--company` / `-c` | 企业名称 | 否（默认交互输入） |

**参数解析实现**:
```python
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
```

---

## 6. 输出格式

### 6.1 Markdown 文件结构

```markdown
# 执行信息查询结果

## 查询企业
{企业名称}

## 查询时间
{YYYY-MM-DD HH:MM:SS}

## 详情页面URL
{URL}

## 页面内容
{snapshot 文本}

---
*数据来源于中国执行信息公开网*
```

### 6.2 文件名格式

```
{企业名称}_{YYYYMMDD}_{HHMMSS}.md
```

示例: `河南路友建材有限公司_20260513_170421.md`

### 6.3 保存路径

结果文件保存在 `~/.openclaw/workspace/downloads/` 目录下。

如果目录不存在，脚本会自动创建。

**保存实现**:
```python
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
```

---

## 7. 超时与等待机制

### 7.1 API 请求超时

```python
response = session.post(
    f"{vision_config['baseUrl']}/v1/chat/completions",
    headers=headers,
    json=payload,
    timeout=60  # 单次请求最大等待 60 秒
)
```

**说明**:
- `timeout=60` 是**最大等待时间**，不是固定等待时间
- 如果大模型 2 秒返回，程序立即继续执行
- 如果超过 60 秒未返回，触发 `requests.Timeout` 异常

### 7.2 重试机制

| 参数 | 值 | 说明 |
|------|-----|------|
| `timeout` | 60 秒 | 单次 API 请求超时时间 |
| `max_retries` | 3 次 | 最大重试次数 |
| 重试间隔 | 2 秒 | 超时后等待时间 |

**总耗时估算**:
- **单次请求**：最多 60 秒
- **3 次重试**：最多 60 × 3 = 180 秒（3 分钟）
- **加上重试间隔**：约 186 秒

**实际观察**：实际耗时通常在 10-30 秒左右，偶尔超时。

### 7.3 页面等待时间

| 步骤 | 等待时间 | 说明 |
|------|---------|------|
| 页面加载 | 2 秒 | 打开网站后等待 |
| 验证码加载 | 0.5 秒 | 截图前等待验证码加载 |
| 验证码刷新 | 1 秒 | 点击验证码图片后等待 |
| 查询结果加载 | 5 秒 | 点击查询后等待结果 |
| 详情页面加载 | 3 秒 | 点击"查看"后等待 |

---

## 8. 已知问题与改进方向

### 8.1 当前问题

| 问题 | 影响 | 优先级 |
|------|------|--------|
| 验证码识别准确率约 20-30% | 需要多次重试 | 高 |
| 依赖可视化浏览器 | 无法后台运行 | 中 |
| 等待时间固定 | 可能过长或过短 | 中 |

### 8.2 改进建议

1. **验证码识别优化**
   - 图像预处理（去干扰线、二值化）
   - 接入专业打码平台（超级鹰、2captcha）
   - 训练专用 OCR 模型

2. **性能优化**
   - 动态等待（根据页面加载状态调整）
   - 并行处理多个查询
   - 缓存验证码识别结果

3. **功能扩展**
   - 支持批量查询（从文件读取企业列表）
   - 解析结构化数据（案号、法院、金额等）
   - 支持导出 Excel/CSV
   - 保存所有记录（不只是第一条）

4. **稳定性提升**
   - 增加页面加载超时检测
   - 网络异常自动重试
   - 保存失败截图便于调试

---

## 9. 调试技巧

### 9.1 日志分析

关键日志标记:
- `✓` - 成功
- `✗` - 失败
- `⚠` - 警告/异常

### 9.2 常见问题排查

| 现象 | 可能原因 | 解决方法 |
|------|---------|---------|
| 页面 body 为空 | 反爬虫检测 | 检查 `--disable-blink-features` 参数 |
| 验证码刷新无效 | 点击了输入框而非图片 | 检查 JS 点击 `#captchaImg` |
| 查询成功误判失败 | 判断逻辑顺序 | 优先检查"查看"链接和分页按钮 |
| 验证码识别错误 | 干扰线影响 | 增加重试次数或优化提示词 |

---

## 10. 安全与合规

### 10.1 数据安全
- 查询结果保存在本地，不上传云端
- API Key 从本地配置文件读取

### 10.2 使用限制
- 遵守网站 robots.txt 和使用条款
- 控制查询频率，避免对服务器造成压力
- 数据仅用于合法合规的用途

---

## 11. 版本历史

| 版本 | 日期 | 变更 |
|------|------|------|
| v1.0 | 2026-05-13 | 初始版本，支持基本查询和详情查看 |

---

*文档生成时间: 2026-05-13*
