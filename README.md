# your_agent —— 命令行 AI Agent

基于 DeepSeek API 的命令行聊天 Agent，采用 **Textual TUI** 界面 + **ReAct 式多轮工具调用循环（agent loop）**，
支持联网搜索（web_search）与网页抓取（web_fetch）两类工具，搜索模块实现了**多后端并行融合**。

> 仓库地址：https://github.com/zilawala/your_agent

## 功能特性

- **TUI 聊天界面**：基于 Textual 的终端聊天界面，工具调用过程可视化（调用参数、耗时实时打印）
- **Agent Loop**：模型可连续多轮调用工具（单次提问最多 4 轮），根据搜索结果自主决定下一步
- **web_search 多后端融合**：
  - 多后端并行执行（ddgs / Bing 网页解析），互不阻塞
  - 结果按 URL 去重、轮询交织排序，保证来源多样性
  - 统一超时硬控制（单后端 10s / 总上限 12s），卡死后端自动标记"超时未返回"
  - 部分后端失败不影响整体，结果凑够即提前返回
  - 注册表式设计，新增后端只需一个函数 + 一行注册
- **降级兜底**：工具实现异常时自动降级为模拟数据，演示不中断
- **安全**：API key 通过 `.env` 环境变量注入，不硬编码、不入库

## 运行方法

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置密钥：在项目根目录创建 .env 文件
echo "DEEPSEEK_API_KEY=你的key" > .env

# 3. 启动
python main.py
