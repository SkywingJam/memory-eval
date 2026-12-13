# 进度

- [x] ① 设计：docs/DESIGN.md
- [x] ② 真值：data/world/（50 条故事线、211 条事实），切分 data/splits.json（出题前已定）
- [x] ③ 检查与坏样本：`python3 -m memeval check --partial`（--partial = 聊天没写完时不报“还没说到”）
- [x] ④ 聊天：data/chat_src/w01..w26.txt
- [ ] ⑤ 出题：先 `python3 -m memeval sheet`、`mine` 抽签，再写 data/questions_src/{dev,holdout}/
- [ ] ⑥ 评分 score.py、基线
- [ ] ⑦ 数据卡 card.py、README、抽 20 题复核

验证已有部分：`python3 -m memeval check --partial`，自测应全部报出，各项检查为 ok。
