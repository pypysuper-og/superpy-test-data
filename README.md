<p align="center">
  <img src="assets/replay.svg" alt="SuperPy 離線重播。委託三千股，兩筆各成交一千股，同一筆回報重複出現時，庫存仍是兩千股。" width="100%">
</p>

<h1 align="center">不用等開盤，也能把交易程式跑一遍。</h1>

<p align="center">
  給台灣開發者的 <strong>SuperPy 離線測試資料庫</strong><br>
  離線重播台指期行情，用台股與美股複委託的合成案例核對委託、成交與庫存。
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0f766e" alt="MIT 授權"></a>
  <a href="https://github.com/pypysuper-og/superpy-test-data/releases"><img src="https://img.shields.io/badge/Releases-GitHub-0891b2" alt="發行紀錄"></a>
  <img src="https://img.shields.io/badge/社群貢獻-非官方-475569" alt="非官方社群貢獻">
  <img src="https://img.shields.io/badge/README-繁體中文-0f766e" alt="繁體中文 README">
</p>

<p align="center">
  <a href="#quick-start">快速開始</a> · <a href="#cases">挑選案例</a> · <a href="#agent">請 AI 幫忙</a> · <a href="#python">接入 Python</a> · <a href="CONTRIBUTING.md">一起貢獻</a>
</p>

---

## 明明只成交兩筆，庫存怎麼多了一千股？

買進 3,000 股，先成交 1,000 股。你按下撤單後，又收到一筆 1,000 股的成交。幾秒後，同一筆成交回報再來一次。你的程式會顯示 2,000 股，還是 3,000 股？

[撤單途中成交](data/tw/tw-late-fill.json) 把這段過程拆成一筆筆事件。你可以在週末重播，改完程式再跑一次，直接拿自己的結果和預期答案比對。**不用登入、不用憑證，也不用自己錄行情。**

<a id="quick-start"></a>

## 快速開始

1. 從 [GitHub Releases](https://github.com/pypysuper-og/superpy-test-data/releases/latest) 下載名稱以 `superpy-test-data-v` 開頭的 ZIP，解壓後進入有 `catalog.json` 的目錄。也可以直接 clone 本專案。
2. 準備 Python 3.10 以上版本。只用 Python 標準函式庫，無須安裝券商 SDK。
3. 在終端機執行以下指令。

```sh
python -B verify.py
python -B examples/check_fills.py tw-late-fill
```

第二行會執行一個小型成交帳本。它用成交編號排除重複回報，再核對成交股數、最終持股和未扣費稅的成交金額。

```text
PASS tw-late-fill | filled=2000 held=2000 value=199900.00 TWD
```

想看程式一路收到了什麼？第一行會逐筆印出事件，第二行會列出另一個市場的模擬查詢結果。

```sh
python -B replay.py play tw-late-fill
python -B reports.py us-late-fill
```

<a id="cases"></a>

## 挑一個你正在開發的功能

| 你想測什麼？ | 可以從這裡開始 | 值得注意的地方 |
| --- | --- | --- |
| 行情更新 | [只更新委買賣](data/tw/tw-depth-only.json) · [一段時間沒有成交](data/tw/tw-quiet.json) | 買賣盤變動不等於新成交 |
| 台指期逐筆行情 | [商品與合約代碼](data/fut/fut-txf-tick.json) · [五分鐘夜盤](data/fut/fut-txf-night.json) | 訂閱 `TXF`，回呼保留合約月份，取消時沿用原訂閱鍵 |
| 合約辨識 | [排除相似代碼](data/fut/fut-txf-isolation.json) · [月份改變](data/fut/fut-txf-month-change.json) | 避免把不同商品或月份的價格併成同一條序列 |
| 委託管理 | [台股市價買進](data/tw/tw-pattern-order-buy-market-twd.json) · [美股部分成交](data/us/us-partial.json) | 留意市價標示與累計成交數量 |
| 撤單與部位 | [台股晚到成交](data/tw/tw-late-fill.json) · [美股撤單失敗](data/us/us-cancel-failed.json) | 送出撤單要求後，原單仍可能成交 |
| 庫存查詢 | [零股](data/tw/tw-odd.json) · [未知可賣量](data/us/us-unknown-available.json) | 持有股數與可賣股數分開處理 |
| 錯誤與重連 | [結果未知](data/tw/tw-unknown.json) · [查單恢復](data/us/us-recover.json) · [明確拒單](data/us/us-rejected.json) | 逾時時先核對原單，避免重送 |
| 美股交割 | [外幣交割](data/us/us-full.json) · [台幣交割](data/us/us-twd.json) | 美元報價與下單時指定的交割方式分開記錄 |

完整清單在 [catalog.json](catalog.json)。也可以按市場與事件篩選。

```sh
python -B replay.py list --market tw --tag market
python -B replay.py list --market us --tag inventory
python -B replay.py list --market fut --tag subscription
python -B replay.py check
```

## 訂閱 TXF，怎麼一筆都沒收到？

[凱基的逐筆行情範例](https://superpy.kgieworld.com.tw/kgipythonapi/guide/fut/quoteSubscribeTick)用 `TXF` 訂閱，但回呼的 `symbol` 可以是帶月份的合約。若程式只接受 `tick.symbol == "TXF"`，這組案例會從 3 筆變成 0 筆。

```sh
python -B replay.py play fut-txf-tick
python -B futures_quotes.py fut-txf-tick
python -B futures_quotes.py fut-txf-month-change
python -B replay.py check --market fut
```

第一行列出事件。第二行用[範例接收器](futures_quotes.py)核對答案，應顯示 `TXF -> TXFA7`、`accepted=3`、`volume=4` 和 `active=False`。第三行遇到 `TXFB7` 時保留原合約的 2 筆行情，列出新代碼供核對。最後一行驗證所有期貨案例。

把 `replay(load("fut-txf-tick"))` 的事件送給自己的接收器，依序處理 `subscribe`、`subscribed`、`tick`、`unsubscribe`。收到 `subscribed` 後保存 `label`，結束時核對取消的鍵仍為 `qtTickv0.TWFuture.TXF`。將自己算出的合約、筆數、成交口數、末價與停止狀態對照 `expected`。`ignored` 只計不符合商品格式的回呼，`contract_changes` 另列未併入的其他月份。相似代碼與切月案例是刻意注入的測試輸入。

想看一段較長的行情，可以用 `python -B replay.py play fut-txf-night --speed 60` 在約五秒內看完五分鐘。預設不等待。這組案例有 143 筆合成回呼，包含一段沒有新價的時間、先前的行情時間及同秒累計量逆序。保留接收順序，並分開看回呼筆數、成交口數與連線狀態。

<a id="agent"></a>

## 已經在用 KGI SuperPy Skill？

將解壓後的 `superpy-test-data` 放在工作區根目錄下，或將環境變數 `SUPERPY_TEST_DATA` 指向含有 `catalog.json` 的資料夾。[KGI SuperPy Skill](https://github.com/pypysuper-og/kgi-superpy-tw) 可以依開發目的挑選案例。也可以不裝 Skill，直接用 Python。

```text
請使用 $kgi-superpy-tw，找出 SuperPy 離線測試資料庫中的台股撤單案例。
把事件送進我程式的離線處理器，核對重複成交是否只記一次。
請列出案例 ID、預期結果與實際結果。不要登入或送單。
```

<a id="python"></a>

## 接到自己的 Python 程式

從專案根目錄執行。先試著把事件印出來，再把 print 換成你程式的離線事件處理器。測試時請停用真實交易連線。

```python
from replay import load, replay

case = load("us-late-fill")
for event in replay(case):
    print(event["ms"], event["type"])

print(case["expected"])
```

預設不等待。使用 `replay(case, speed=1)` 按案例時間播放，`speed=10` 則以十倍速播放。若要逐步檢查，可以用 `next()` 每次取一筆。完整核對範例見 [check_fills.py](examples/check_fills.py)。

## 資料怎麼讀？

- `events` 依接收順序排列，`ms` 是相對毫秒，價格為十進位字串。台股與美股案例最多一張原始委託，`opening` 是期初持股，數量用股。
- `FUT` 案例只涵蓋台指期行情。`source_ms` 是相對於訂閱起點的合成行情時間，可能早於零。`close` 以點表示，`volume` 與 `total_volume` 分別為單筆及累計口數。這些案例不產生委託、成交回報或庫存。
- `submit` 表示委託意圖，市價單使用 `price_type=market` 且沒有 `limit`。`fill` 是逐筆成交，同一案例內用 `execution` 去重。`order_query` 和 `terminal` 的 `filled` 是累計股數。
- 台股與美股案例的 `expected` 記錄委託狀態、持股、累計成交股數與原幣成交總額。美股使用 USD 報價，MUT 表示外幣交割，TWD 表示台幣交割。案例沒有模擬匯率及實際扣款。
- [報表工具](reports.py) 只在有查單或庫存事件時輸出部分欄位。台股整張委託與成交報表用張，庫存欄位 NETQTY0 用股。美股複委託的數量用股。未知的可賣量不能視為可全數賣出。

## 使用範圍與授權

這是台灣開發者的社群專案，與券商官方測試環境分開。所有事件使用合成價量、時間與帳務，商品代號僅供示範。案例適合測程式如何處理指定輸入，無法證明 SDK 實際回傳格式、委託受理、撮合、交易績效或正式環境可用性。

程式碼與合成案例依 [MIT License](LICENSE) 授權。商標與第三方 SDK 權利屬各自權利人。歡迎[分享你想測的情境](CONTRIBUTING.md)，請勿上傳真實帳務或未經授權的行情。
