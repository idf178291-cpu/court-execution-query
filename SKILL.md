---
name: court-execution-query
description: 中国执行信息公开网查询工具 - 查询企业/个人的法院执行信息（被执行人、失信被执行人、限制消费人员等）
metadata:
  emoji: ⚖️
  requires:
    commands:
      - agent-browser
---

# Court Execution Query Skill

查询中国执行信息公开网（https://zxgk.court.gov.cn）的企业或个人执行信息，包括：
- 被执行人信息
- 失信被执行人信息  
- 限制消费人员信息
- 被执行人信息查询

## Usage

### 方式一：直接运行脚本

```bash
python3 ~/.openclaw/workspace/skills/court-execution-query/scripts/court_execution_query.py
```

然后按提示输入：
1. 企业名称（如：厦门建发股份有限公司）
2. 验证码（自动截图识别或手动输入）

### 方式二：命令行参数（支持自动化）

```bash
cd ~/.openclaw/workspace/skills/court-execution-query/scripts
python3 court_execution_query.py --company "企业名称"
```

## Features

- 自动打开执行信息公开网
- 识别页面元素（企业输入框、验证码输入框、查询按钮）
- 填写企业名称
- 截图并使用多模态模型自动识别验证码
- 点击查询并获取结果
- 支持查询结果保存

## Requirements

- agent-browser CLI 已安装
- Python 3.x
- 配置好多模态模型（用于验证码识别）

## Website

https://zxgk.court.gov.cn/zhzxgk/

## 脚本位置

`scripts/court_execution_query.py`

## 查询结果说明

查询结果可能包含以下信息：
- **案号**：执行案件编号
- **执行法院**：负责执行的法院
- **执行标的**：执行金额
- **立案日期**：案件立案时间
- **暂无数据**：该企业/个人当前无执行信息