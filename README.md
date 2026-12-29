# Easy Keyword Label Tool

Windows 課程錄影標記助手。用本機 Whisper 產生附時間的逐字稿，搜尋中英文關鍵字，回聽前後文，再把人工標記的起訖時間匯出成 CSV。也能校對並匯出 SRT。標記操作不會裁切或改寫原始影片。

## 第一次安裝

建議環境為 Windows 10 或 11 x64、Python 3.12 x64。請在具有寫入權限的資料夾執行。從 GitHub 的 **Code → Download ZIP** 下載後先完整解壓縮，也可用 Git 取得原始碼。

```powershell
git clone https://github.com/tsaiunun/Easy_Keyword_Label_tool.git
cd Easy_Keyword_Label_tool
```

| 項目 | 安裝方式 |
| --- | --- |
| Python | 從 [Python Windows 下載頁](https://www.python.org/downloads/windows/) 安裝 Python 3.12 64 位元，啟用 Python Launcher 或將 python 加入 PATH。已有 Python 3.12 的環境可直接使用。 |
| FFmpeg 與 FFprobe | 從 [FFmpeg 官方下載頁](https://ffmpeg.org/download.html) 前往 Windows builds，或下載 [Gyan essentials ZIP](https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip)。解壓後將 bin 內的 ffmpeg.exe 和 ffprobe.exe 一起放到專案的 `tools\ffmpeg\bin\`，自行建立所需目錄。也可以把這兩個程式所在的同一目錄加入 PATH。 |
| Python 套件 | 執行 `01_setup.cmd`，在專案內建立 .venv，依 requirements.txt 安裝 PySide6、[faster-whisper](https://github.com/SYSTRAN/faster-whisper) 和 NumPy。 |
| Whisper 模型 | 執行 `02_model.cmd`，透過 curl.exe 下載 [Systran/faster-whisper-small 多語模型](https://huggingface.co/Systran/faster-whisper-small/tree/main)，並比對 SHA-256。約 486 MB。 |
| 環境檢查 | 執行 `03_check.cmd` 檢查 FFmpeg、FFprobe、Python 套件、模型檔案和 CPU INT8 載入。 |
| 啟動 | 執行 `04_start.cmd`。以後通常只需這一步。 |

指令檔以自己的所在目錄為基準，無須修改磁碟代號、帳號或 Anaconda 路徑。可直接雙擊或在 PowerShell 依序執行。

```powershell
.\01_setup.cmd
.\02_model.cmd
.\03_check.cmd
.\04_start.cmd
```

如需指定 Python，請先在同一個 PowerShell 視窗設定 `$env:PYTHON_EXE = (Get-Command python.exe).Source`，確認該環境是 3.12，再執行第一步。搬移專案後，請在新位置重建虛擬環境。模型及已保存的 data 可以保留。

### 手動安裝模型或離線使用

從[模型檔案頁](https://huggingface.co/Systran/faster-whisper-small/tree/main)下載以下四個原始檔，放在同一層。這是 CTranslate2 格式，請勿放入 OpenAI Whisper 的 .pt 權重。若使用 Git，請確認 model.bin 為完整權重檔。檔案雜湊記錄於 download_model.py，遇到不符時請先確認版本。工具不會自動覆蓋校驗失敗的既有模型。

```text
Easy_Keyword_Label_tool/
├── app.py
├── 04_start.cmd
├── models/faster-whisper-small/
│   ├── config.json
│   ├── model.bin
│   ├── tokenizer.json
│   └── vocabulary.txt
└── tools/ffmpeg/bin/
    ├── ffmpeg.exe
    └── ffprobe.exe
```

首次安裝套件及下載模型需要網路。安裝後辨識使用 CPU INT8、8 個運算執行緒，無須 NVIDIA GPU 或 CUDA。影音與辨識結果均在本機處理。模型、第三方執行檔和使用者資料不隨原始碼提供。

## 使用流程

1. **開啟單檔**後按「辨識目前單檔」，或使用「加入多個檔案」「加入資料夾」並按「開始批次辨識」。預設辨識第一條音軌，語言設定為中文，可包含英文術語。長錄影分段解碼。資料夾只讀當層，依檔名數字順序排列。
2. **批次清單**會沿用既有辨識紀錄。單檔失敗仍繼續下一支。從上方選單切換已完成的影片，或雙擊清單前往校對。按「本檔完成後暫停」會在目前檔案完成後停止，重開後按開始可續跑未完成檔案。
3. **關鍵字與提示詞**可增減 cut、egg、顏色、性別及課程詞彙。用換行、頓號或逗號分隔，按「套用並儲存」立即更新搜尋。提示詞在下次全片辨識生效。可匯出、修改及匯入 JSON，格式見 [defaults.json](defaults.json)。
4. **候選片段**預設取命中前後各 30 秒，可合併重疊或相接的區間。按「標記」同時記錄起點及終點，再按一次取消。按「定位字幕」可直接核對原句。CSV 只匯出目前的影片與篩選結果，需完整清單時先清空臨時搜尋並切回「全部」。
5. **逐字稿校對**可篩選低信心、重複字和疑似錯字。雙擊回聽，局部重新辨識會先將結果放入編輯框，按「儲存並確認」後才採用。修改句子的關鍵字時間以句首為準，請重新確認標記。可匯出 UTF-8 SRT。

## CapCut 標記 SRT

在「候選片段」按「標記 SRT」。預設只選目前影片，沒有開啟影片時則勾選整份批次清單。選「已標記全部」會讀取每支影片已存的標記，包含臨時搜尋留下的標記。若選「依目前搜尋條件的全部命中」，會將目前的字庫、群組、近音或臨時搜尋條件套用到各影片，包含未標記與已判斷保留的命中。

- 標記區間顯示整段。可勾選合併，避免區間重疊。
- 起訖標記以開始字幕的左緣及結束字幕的右緣定位，長度最多各 2 秒。
- 關鍵字實際出現時間以辨識的詞起點顯示，最多 2 秒，遇下一筆會縮短。同時命中會合併文字，校對過的句子可能只有句首時間。

按「選取批次清單」後取消不需要的影片，用上移、下移排成 CapCut 順序。時間軸中沒有命中的影片仍須勾選。工具只累加已勾選影片的完整片長，不含轉場、裁切、變速或片間空隙。第一支若不從零開始，填入首片起點秒數。另存 SRT 後請從 CapCut 專案時間零點匯入，核對各片接點。這是輔助字幕，成品輸出前請移除。原本的完整逐字稿 SRT 和 CSV 匯出維持不變。

## 播放與資料保存

- 交錯原檔播放時採單場插值去交錯，板書細節可能較柔和。若跳轉緩慢，按「建立流暢預覽」製作 720p 預覽，交錯來源使用 BWDIF，保留來源影格率。建立預覽需要額外磁碟空間。
- 沒有聲音時先檢查輸出裝置、靜音、播放器音量及 Windows 音量混音器。藍牙重新配對後可按「重新連線」。音軌電平反映解碼訊號。
- `data/` 自動保存批次清單、個人字庫、字幕、標記、備份及預覽。檔案路徑、大小或修改時間變更時可能視為新影片。重要進度請先備份 data，切勿同時開啟多個視窗編輯同一專案。
- `player.log` 可能含檔案路徑，回報問題前請移除私人資訊。若缺少 DLL，請確認 Python 架構及 [Microsoft Visual C++ x64 執行階段](https://aka.ms/vs/17/release/vc_redist.x64.exe)。
- 語音辨識會有漏字、誤判和時間偏移，請回聽確認。英文專業術語及數學公式尤其需要人工校對。

## 開發檢查

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

測試使用暫存資料及離屏 Qt 視窗，涵蓋分頁順序、定位字幕、片段合併、字幕時間及預覽濾鏡設定。完整影音解碼和模型推論需另以本機影片驗證。
