# PoE2 Build

此 fork 使用 Python CLI 與上游 PoB2 Lua 引擎。安裝、四個使用流程與監看設定見 README.md。從專案根目錄執行命令。維護 PoE2 程式碼時請遵循 poe2/AGENTS.md。

變更後執行 `python -m poe2 setup` 與 `python -m unittest discover -s tests -v`。測試用合成角色與模擬市集回應，Discord 通知僅在啟用的正式監看規則命中時傳送。

程式使用 GPL-3.0-only 授權與 SPDX 標頭。憑證、個人配置、監看狀態和執行檔存於 Git 之外。
