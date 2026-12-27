# 塔防守卫

网页试玩：[GitHub Pages](https://neco-dot.github.io/game/)

直接打开 `td.html` 也可以游玩。游戏支持标准、无尽、对抗 AI 和本地双人对抗模式；手机建议横屏。

双人对抗中，P1 使用 WASD 移动并按 Enter 建造/选塔，P2 使用 IJKL 移动并按 U 建造/选塔。底部按钮用于选择炮塔、升级和分别派怪。敌我怪物靠近时会停下互殴：只有当前生命值不高于自己的敌方怪物会被攻击，每秒造成 10 点伤害。

Mac 快捷键：`Command + 1–7` 选择炮塔，`Option + 1–4` 在对抗模式派出不同怪物。双人模式中 Option 快捷键为 P1 派怪，P2 可使用 HUD 按钮。

鼠标只会在 Python 版正在进行的本地双人对抗中锁定；其他模式鼠标保持可见且不锁定。HTML 版不锁定鼠标。

## Python 版

需要 Python 3 和 pygame：

```bash
python3 -m pip install pygame
python3 td.py
```
