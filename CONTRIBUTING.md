# Contributing / 参与开发 / 開発に参加する

Issues and pull requests are welcome in English, Chinese or Japanese.

**Before a pull request**

- Run `python -m pytest -q tests` and `python check_ui.py`. Both use stand-in engines, so no GPU is needed. CI runs the same two on every pull request.
- Any new interface text goes into `i18n.js` in English and Japanese as well (the Chinese text in `index.html` is the key). `check_ui.py` reports missing entries.
- Only models whose licences allow commercial use of the output can be added as engines. Say which licence covers the weights, not just the code. See `THIRD_PARTY.md`.
- Tests that need a real GPU are the `tests/pc_*.py` scripts; they talk to a running Shengfang over `127.0.0.1`.

**欢迎用中文、英文或日文提 Issue 和 PR。** 提交前请跑 `python -m pytest -q tests` 和 `python check_ui.py`（都用假引擎，不需要显卡）。新的界面文字要在 `i18n.js` 里补上英文和日文。只接受输出允许商用的模型，并写明权重的许可。

**Issue や PR は日本語・英語・中国語のどれでも歓迎します。** 提出前に `python -m pytest -q tests` と `python check_ui.py` を実行してください（どちらもダミーのエンジンを使うので GPU は不要です）。新しい画面の文言は `i18n.js` に英語と日本語も追加してください。出力の商用利用が認められたモデルだけを、重みのライセンスを明記したうえで受け付けます。
