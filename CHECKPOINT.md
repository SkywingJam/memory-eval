# 进度

七个阶段全部做完。

- [x] ① 设计：docs/DESIGN.md
- [x] ② 真值与切分：data/world/、data/splits.json
- [x] ③ 检查和坏样本：memeval/checks.py、selftest.py
- [x] ④ 聊天：data/chat_src/
- [x] ⑤ 出题：data/questions_src/，原始抽签在 data/draws.json
- [x] ⑥ 评分和基线：memeval/score.py、baselines.py
- [x] ⑦ 数据卡、README、三轮随机复核（`python3 -m memeval review 1|2|3`）

验证：`python3 -m memeval build && git diff --exit-code release/`，`python3 -m memeval check`，`python3 -m memeval score`。

没做：第二个标注者、只看题面的猜题测试、开源许可证。
