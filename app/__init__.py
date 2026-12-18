"""agent_visualization：疊在官方 Claude Code CLI 上面的一層薄 UI。

這個套件只做三件事：讀（`claude agents --json`、對話 jsonl、機器人定義檔）、
算（狀態、花費、交棒的 prompt）、在人按下按鈕時呼叫固定的 CLI 指令。
"""

__version__ = "0.1.0"
