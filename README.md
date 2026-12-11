# PoE2 Build

讀取你的 PoB2 配置，用 Path of Building 引擎計算角色與裝備變更，再匯出可重新開啟的版本。市集功能連到國際服 PC 的 Trade2。升級搜尋會在你的角色上試穿，低價監看則依你啟用的清單運作。

## 安裝

需要 Python 3.10 以上。請在專案根目錄執行。首次安裝會驗證上游發行檔的 Ed25519 簽章與 SHA-256，下載 PoB2 0.25.0、Lua 執行環境與中英文字典。此版本的 PoB2 包含 1.0 天賦樹。[上游引擎版本](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases/tag/v0.25.0)

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m poe2 setup
```

**WSL、Linux 或 macOS**

```sh
python3 -m venv .venv-posix
. .venv-posix/bin/activate
python -m pip install -r requirements.txt
python -m poe2 setup
```

以下指令中的 `python` 指安裝了相依套件的直譯器。Windows 可直接使用 `.\.venv\Scripts\python`。舊版 Linux 若需要本機編譯 Lua 執行環境，`setup` 會使用 Bash、curl、make 與 C 編譯器。

## 1. 分析與試算

```sh
python -m poe2 analyze builds/my-build.xml
python -m poe2 simulate builds/my-build.xml --gem-level 1 1 20
python -m poe2 simulate builds/my-build.xml --equip "Ring 1" builds/ring.txt --level 90
```

支援 PoB2 的 XML、內含匯入碼的文字檔與 `https://pobb.in/…` 分享連結。分析輸出包含主要技能、已裝備物品、DPS、EHP、各屬性最大承受傷害、抗性缺口、精魂與引擎警告。`simulate` 回傳調整前後數值及差額。每次試算都從指定的原始配置開始。

- `--equip "Ring 1" builds/ring.txt` 使用從遊戲複製的裝備文字，也接受升級搜尋回傳的 `itemText`。
- `--gem-level 1 1 20` 將第 1 組第 1 顆寶石調到等級 20，組別與索引從 1 開始。
- `--node 12345` 在 PoB2 切換指定天賦節點。請使用該角色天賦樹的實際 ID。
- `--config conditionLowLife=true` 修改 PoB2 配置。在 `analyze` 加上 `--config-options` 可列出角色的選項名稱、型別與允許值。

## 2. 市集找升級

```sh
python -m poe2 upgrades builds/my-build.xml --league Standard --slot "Ring 1" --budget 20 --currency exalted
```

聯盟填交易網站上的完整名稱。省略 `--slot` 會掃描已穿戴的主要裝備部位，也可重複指定多個部位。預設每個部位最多取 20 筆候選，可用 `--limit 1..50` 調整。引擎依目前裝備產生詞綴權重，在相同通貨與預算內逐件試穿，列出綜合評分高於現裝的品項。結果附 DPS 與 EHP 的個別變化、標價、刊登 ID、市集搜尋頁和可複製的裝備文字。若要以防禦為目標，可加 `--stat TotalEHP`。

此工具使用即時直購刊登。訪客模式依引擎選出的主要詞綴搜尋。若 Trade2 要求登入，可在執行環境設定 `POB2_POESESSID`。服務拒絕或限流時，指令會回報錯誤，附可用的市集連結。

## 3. 低價監看與 Discord

將 `watchlist.example.toml` 複製成 `watchlist.toml`。每條規則指定聯盟、裝備、最高價與通貨。以下範例只會尋找 Standard 中標價至多 5 顆崇高石的金戒指。

```toml
interval_seconds = 180

[[rules]]
id = "金戒指"
enabled = true
league = "Standard"
base_type = "Gold Ring"
max_price = 5
currency = "exalted"
```

可用 `item_name` 指定傳奇名稱，或以 `category` 指定 Trade2 分類。同一條規則可組合多個條件。需要額外詞綴時，在該規則下加入以下設定，例如要求至少 +60 最大生命。

```toml
[rules.stat_min]
"explicit.stat_3299347043" = 60
```

```sh
python -m poe2 watch --once
python -m poe2 watch
```

第二個指令會持續執行，每輪重讀清單，直至按下 Ctrl+C。每條規則檢查價格上限內最新的 20 筆候選，複核掛價與通貨後才通知。Discord 確認收件後，程式會將聯盟與刊登 ID 記在本機 SQLite 資料庫，重新啟動後仍可去重。傳送失敗的刊登下次仍符合條件時會重試。隨附的範例全部停用。

Webhook 從環境變數 `POB2_DISCORD_WEBHOOK` 或只含網址的一行私密檔讀取。Windows 的位置是 `%APPDATA%\poe2-build\discord-webhook`，WSL、Linux 和 macOS 是 `~/.config/poe2-build/discord-webhook`（支援 `XDG_CONFIG_HOME`）。私密檔與 SQLite 資料庫位於使用者目錄。

## 4. 匯出至 PoB2

```sh
python -m poe2 export builds/my-build.xml --equip "Ring 1" builds/ring.txt --out exports/upgrade.xml
python -m poe2 simulate builds/my-build.xml --level 90 --out exports/level90.txt
```

`.xml` 可放入 PoB2 的 Builds 目錄後開啟。`.txt` 包含分享碼，複製到 **Import/Export Build → Import from code**。兩種格式都由 PoB2 引擎匯出。若先前只做了試算，可用同一組變更參數再匯出，也可以在試算時直接加 `--out`。

## 來源與驗證

此專案 fork 自 pob4agents，沿用其 PoE2 Lua 橋接、交易查詢及物品轉換。授權為 GPL-3.0-only。[上游專案](https://github.com/Path-of-Agents/pob4agents) · [授權](LICENSE) · [第三方致謝](poe2/ATTRIBUTION.md)

執行 `python -m unittest discover -s tests -v` 可驗證真實引擎的計算、試穿及匯出往返。市集與 Discord 測試使用固定回應，可離線重跑。隨附的 `tests/fixtures/witch.xml` 是合成測試角色，可用來先體驗分析流程。
