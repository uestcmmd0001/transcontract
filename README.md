# Transcontract P0

本项目是本地命令行中英互译 Word 助手。P0 目标是输入 `.docx` 和 `.xlsx` 术语表，输出固定左英文、右中文的双栏对照 `.docx`，并保留 `runs/<run_id>/` 中间产物。

## 快速运行

```bash
python3 cli.py \
  --input 测试文档_中文_前10页.docx \
  --glossary 炼铁与储运专业词汇_整理版.xlsx \
  --output output.docx \
  --provider mock
```

真实 LLM smoke 首选千问：

```bash
export QWEN_BASE_URL="http://192.168.48.114:4000/v1/chat/completions"
export QWEN_MODEL="Qwen3-80B"
export QWEN_API_KEY="你的千问API_KEY"

python3 cli.py \
  --input 测试文档_中文_前10页.docx \
  --glossary 炼铁与储运专业词汇_整理版.xlsx \
  --output output.docx \
  --provider qwen \
  --protocol openai_compatible
```

API Key 只放在本机 `.env` 或环境变量中，不写入日志、manifest、README 或中间产物。

## 测试

```bash
python3 -m unittest discover -s tests
```
