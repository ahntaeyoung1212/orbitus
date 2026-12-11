# OrbiTUS

<img src="packaging/icon.png" width="128" alt="OrbiTUS のアイコン">

PySCF と CrystOD を，コマンドラインを使わずに操作するための教育用アプリケーションです．
東京理科大学 先進工学部 マテリアル創成工学科の講義「マテリアル計算科学」で，
[pyscf-cli](https://github.com/ahntaeyoung1212/pyscf-cli) と授業用スクリプト `calc_pyscf*.py` の代わりに使うことを想定しています．

XYZ ファイルを読み込み，分子を 3D で見ながら，次の計算をボタン操作だけで行えます．

| 操作 | 内容 |
|---|---|
| ① エネルギー準位を計算 | 分子軌道のエネルギー準位図を描く．準位をクリックすると波動関数 (等値面) を表示する． |
| ② 構造緩和 | エネルギーが最も低い構造を探す．途中の構造の変化とエネルギーの推移を表示する． |
| ③ 振動解析 | 調和近似で振動数と振動準位を求める．準位をクリックすると分子が振動する． |
| ④ 分子軌道ダイアグラム | フラグメントの軌道から分子軌道ができる様子を CrystOD で描く． |
| ⑤ 結合長の走査 | 2 原子分子の結合長を変えて全エネルギーの曲線を描く．スピンや理論を変えた曲線を重ねて比べられる． |

① を実行すると，状態密度 (DOS) と結合の解析 (COOP / COHP) も「状態密度」タブに表示されます．
分子軌道と基準振動には，点群の既約表現 (1a₁，1t₂，σg，πu など) と IR / Raman 活性が自動で付きます．

## ダウンロードとインストール

配布用のファイルは [Releases](https://github.com/ahntaeyoung1212/orbitus/releases) にあります．

| OS | ファイル | 動作環境 |
|---|---|---|
| macOS | `OrbiTUS-0.2.3-macOS-arm64.dmg` | Apple シリコン (M1 以降) の Mac，macOS 12.3 (Monterey) 以降 |
| Windows | `OrbiTUS-0.2.3-Windows-x64-Setup.exe` | Windows 10 (バージョン 1809 以降) または Windows 11，64 ビット (x64) |

Python や PySCF を別に入れる必要はありません．計算結果は，最初はホームフォルダの中の `OrbiTUS` フォルダに保存されます (保存先はアプリの「設定」で変えられます．「結果の保存先」を参照)．

### macOS

1. `.dmg` を開き，OrbiTUS を Applications フォルダへドラッグします．
2. 初めて起動するときだけ，次の操作が必要です．このアプリは Apple の公証 (notarization) を受けていないので，ダブルクリックしただけでは警告が出て開きません．
   - macOS 15 (Sequoia) 以降: 警告を閉じ，システム設定 → プライバシーとセキュリティ を開き，セキュリティの項目にある「このまま開く」を押します．
   - macOS 12〜14: control キーを押しながらアプリをクリックし，メニューの「開く」を選びます．

同じ説明が，ディスクイメージの中の「はじめにお読みください.txt」にもあります．Intel の Mac では動きません．

### Windows

1. `OrbiTUS-0.2.3-Windows-x64-Setup.exe` をダブルクリックします．管理者の権限は要りません (自分のユーザーのフォルダにインストールされます)．
2. インストーラーにコード署名がないので，Windows の保護の画面 (SmartScreen) が出ます．「詳細情報」を押し，ファイル名を確かめてから「実行」を押します．
3. スタートメニューの OrbiTUS から起動します．

- 画面の表示には「Microsoft Edge WebView2 ランタイム」を使います．Windows 11 には初めから入っています．Windows 10 で「見つからない」という案内が出たときは，案内に従って Microsoft のページからインストールしてください．
- インストーラーを実行できない PC では，`OrbiTUS-0.2.3-Windows-x64.zip` を使えます．zip を右クリックしてプロパティを開き，「許可する」にチェックを入れてから展開し，中の `OrbiTUS.exe` を実行します．
- アンインストールは，設定 → アプリ から行います．保存先の設定 (`%LOCALAPPDATA%\OrbiTUS\settings.json`) は消えますが，計算結果のフォルダは残ります．新しい版を上書きでインストールしたときは，設定も残ります．

### QuantumChem-TUS を使っていた人へ

このアプリは，0.2.0 までは QuantumChem-TUS という名前でした．0.2.1 から OrbiTUS に変わりました．

- macOS: アプリケーションフォルダの古い `QuantumChem-TUS.app` は自動では消えないので，手でゴミ箱へ移動してください．計算結果の保存先は `~/OrbiTUS` に変わりました．これまでの `~/QuantumChem-TUS` フォルダはそのまま残り，アプリが動かしたり消したりすることはありません．
- Windows: OrbiTUS のインストーラーが，インストールされている QuantumChem-TUS を自動で削除してから OrbiTUS を入れます．計算結果のフォルダ (`%USERPROFILE%\QuantumChem-TUS`) はそのまま残ります．新しい結果は `%USERPROFILE%\OrbiTUS` に保存されます．

### ダウンロードしたファイルの確認

Releases のページに，各ファイルの SHA-256 を載せています．手元のファイルの値は次のコマンドで求められます．

```bash
shasum -a 256 OrbiTUS-0.2.3-macOS-arm64.dmg
```

```powershell
Get-FileHash OrbiTUS-0.2.3-Windows-x64-Setup.exe
```

## ソースから動かす

```bash
.venv/bin/python -m orbitus
```

| オプション | 意味 |
|---|---|
| (なし) | アプリのウィンドウを開く． |
| `--browser` | ウィンドウの代わりに既定のブラウザで開く． |
| `--no-window --port 8941` | 画面を開かずにサーバーだけ動かす (開発・テスト用)． |
| `--workspace フォルダ` | この起動のあいだだけ結果の保存先を決める (画面の「設定」では変えられなくなる)． |
| `--settings ファイル` | 設定ファイルの場所を変える (開発・テスト用)． |
| `--self-test フォルダ` | 自己診断を行う (後述)． |

## 使い方

1. 「ファイルを開く」で XYZ ファイル (または PubChem の SDF / MOL ファイル) を選ぶ．ウィンドウにドロップしてもよい．「サンプル分子」には 137 種類 (分子 125，原子 12) が入っている (後述)．
2. 左の「計算設定」で理論 (平均場: HF / DFT，電子相関: MP2 / CCSD / CCSD(T))，基底関数，電荷，スピン 2S を選ぶ．スピンは授業のスクリプトと同じく 2S = Nα − Nβ (不対電子の数) で指定する．
3. ①〜⑤ のボタンを押す．計算中は経過と「中止」ボタンが表示される．⑤ は原子 2 個の分子でだけ使える．
4. 右の「エネルギー準位」「状態密度」「振動準位」「走査」「構造」「ログ」のタブで結果を見る．準位をクリックすると，中央の 3D 表示に波動関数や振動が出る．
5. 右上の「結果フォルダを開く」で保存したファイルのフォルダを開き，「設定」で結果の保存先を変える．

「状態密度」タブでは，分解のしかた (軌道別，元素別，元素 × 軌道)，射影の方法 (Löwdin / Mulliken)，ガウス関数の幅 σ，エネルギーの原点 (絶対値 / HOMO を 0) を選べます．「結合の解析」で元素の組 (C–H など) を選ぶと，COOP と −COHP の曲線が出ます．
「走査」タブでは，曲線の点をクリックするとその結合長の分子が 3D で表示され，最低点のまわりの当てはめから平衡結合長，力の定数，調和振動数の目安が出ます．曲線は 8 本まで重ねられます．

表示する単位は授業に合わせてあります．エネルギーは eV を先に，Hartree を併記します (1 Hartree = 27.211386245988 eV)．長さは Å，振動数は cm⁻¹ です．

### サンプル分子

ヘッダーの「サンプル分子 ▾」を押すと，二原子分子，三原子分子，水素化物，ハロゲン化物と超原子価分子，酸化物・オキソ酸・単体，炭化水素，芳香族と複素環，官能基をもつ有機分子，生体に関わる分子，原子の 10 のグループに分けた一覧が開きます．上の欄に日本語の名前，化学式，英語名のどれかを入れると絞り込めます (例: 「ベンゼン」「C6H6」「benzene」．大文字と小文字，全角と半角，ひらがなとカタカナは区別しません)．Enter で最初に見つかった分子を読み込み，Esc で閉じます．最初の画面には基本的な 12 種類と「すべてのサンプル分子 (137 種類) を見る」のボタンが出ます．三重項の O₂，B₂，S₂ ではスピン 2S = 2 が自動で入ります．

構造の出どころ: 多くの分子は PubChem の 3D 配座を点群に合わせて対称化したもの (一部はさらに HF/def2-SVP で構造緩和したもの) で，各ファイルの 2 行目に PubChem の CID が書いてあります．一部の無機分子 (PF₅，SF₄ など) は理想化した構造です．新しく加えた二原子分子は実験の平衡結合長，BeH₂，XeF₂，BH₃，B₂H₆ は結合長と結合角を与えて組み立てた構造です (値は各ファイルの 2 行目)．0.2.2 までの 31 種類は変えていません．なお PySCF 2.15 の STO-3G には Xe のデータがないので，XeF₂ と XeF₄ は def2-SVP などの基底で計算します．

## 結果の保存先

結果は，保存先のフォルダの中に分子ごとのフォルダを作って保存されます．最初の保存先は `~/OrbiTUS` (Windows では `%USERPROFILE%\OrbiTUS`) で，結果は `~/OrbiTUS/<分子の名前>/` に入ります．「結果フォルダを開く」で Finder (Windows ではエクスプローラー) に表示できます．

保存先は，画面の右上の「設定」で変えられます．フォルダの場所を入力するか，「フォルダを選ぶ…」で選んでから「変更する」を押します．「既定に戻す」で `~/OrbiTUS` に戻ります．

- 変更はすぐに有効になり，次に起動したときも同じフォルダが使われます．選んだフォルダの中に，そのまま分子ごとのフォルダができます (`OrbiTUS` というフォルダは足されません)．
- 保存先を変えても，それまでの結果は元のフォルダに残ります．アプリが移動したり消したりすることはありません．
- 計算中は変更できません．フォルダの名前に空白や日本語が入っていてもかまいません．
- 起動したときに保存先のフォルダが使えないとき (USB メモリを外した，など) は，その回だけ既定のフォルダに保存し，そのことを画面に表示します．設定はそのまま残るので，フォルダが使えるようになれば次の起動から元に戻ります．
- 設定は，macOS では `~/Library/Application Support/OrbiTUS/settings.json`，Windows では `%LOCALAPPDATA%\OrbiTUS\settings.json` に保存されます．Windows のアンインストーラーはこの設定ファイルを消しますが，結果のフォルダは消しません．
- 起動オプション `--workspace` (または環境変数 `ORBITUS_WORKSPACE`) で保存先を指定したときは，そちらが優先され，「設定」では変えられません．

| ファイル | 内容 |
|---|---|
| `<名前>-finish.xyz` | 構造緩和後の構造 (授業のスクリプトと同じ名前の付け方)．自動で保存される． |
| `MO_005_HOMO.cube` など | 波動関数の cube ファイル．「cube ファイルを保存」を押したとき．VESTA でも開ける． |
| `DOS_<名前>.csv` | 状態密度 (全体と分解)，選んだ組の COOP / COHP．「CSV を保存」を押したとき． |
| `<名前>-scan.csv` | 結合長の走査の結果 (結合長と全エネルギー)．「CSV を保存」を押したとき． |
| `<名前>-DOS.png`，`<名前>-scan.png` など | 画面の図．「図を保存」を押したとき． |
| 振動の XYZ アニメーション，分子軌道ダイアグラムの HTML，結果の JSON | それぞれの保存ボタンを押したとき． |

## 計算の中身

| 項目 | 内容 |
|---|---|
| SCF | PySCF の RHF / UHF / ROHF と RKS / UKS / ROKS．方法「自動」は，スピンが 0 なら制限，それ以外は非制限．収束しないときは，レベルシフト，Newton 法の順に 1 回ずつやり直す．それでも収束しなければ「未収束」と表示する． |
| 電子相関 | MP2，CCSD，CCSD(T) (`pyscf.mp`，`pyscf.cc`)．参照はハートリー・フォックで，全電子を相関させる (凍結内殻なし，授業のスクリプトと同じ)．開殻では UHF を参照にする (ROHF を選んだときは ROHF の軌道を使う)．エネルギー準位図，波動関数，状態密度は参照の HF 軌道のものを表示する．構造緩和は HF の面で行い，最後の構造で相関エネルギーを求める．振動解析は HF と DFT だけ． |
| 基底関数 | STO-3G，3-21G，6-31G 系，6-311G 系，cc-pVXZ，aug-cc-pVXZ，def2 系の 24 種類 (pyscf-cli と同じ)．既定は STO-3G． |
| 汎関数 | LDA，PBE，PBE0，B3LYP，BLYP，BP86，M06，M06-2X，ωB97X．既定は B3LYP．ωB97X-D はこの版の PySCF では動かないので選べない． |
| 構造緩和 | geomeTRIC (`pyscf.geomopt.geometric_solver`)，収束条件は geomeTRIC の既定値． |
| 振動解析 | 解析的ヘシアン (`mf.Hessian().kernel()`) と `pyscf.hessian.thermo.harmonic_analysis`．並進と回転を除いた 3N−6 個 (直線分子は 3N−5 個) の基準振動．虚数振動は負の振動数として赤で表示する．零点エネルギーは実の振動についての ½Σhν̃． |
| 波動関数 | 原子のまわりに 3.0 Bohr 以上，最大 20 Bohr の余白をとった格子の上で分子軌道の値を求め (余白は軌道の広がりに合わせ，格子の壁の上で ψ の絶対値が等値面の最小値 0.005 より小さくなるようにとる)，等値面を描く．正を黄，負を青で表示する (VESTA と同じ)． |
| 状態密度 | 各分子軌道をガウス関数 (幅 σ，既定 0.3 eV) で広げて足し合わせる．分解は Löwdin または Mulliken の射影で，元素と角運動量 (s，p，d，f) ごとの重みを使う (授業の `calc_pyscf_dos.py` と同じ重み)． |
| 結合の解析 | 元素の組ごとの COOP (重なり密度) と COHP．結合性は COOP > 0，COHP < 0．図には COOP と −COHP を描き，占有軌道についての和 ICOOP，ICOHP を表示する．定義は下の「COOP と COHP の定義について」を参照． |
| 結合長の走査 | 等間隔の結合長で 1 点計算を繰り返す (3〜101 点)．最低点のまわりの 5 点を通る多項式から，平衡結合長 r_e，力の定数 k，調和振動数 ν̃ = (1/2πc)√(k/μ) を見積もる．正確な値は ② 構造緩和と ③ 振動解析で求める． |
| 対称性 | CrystOD で点群を判定し，構造を標準の向き (主軸が z) に回して対称化する．分子軌道と基準振動の既約表現は指標から決め，IR / Raman 活性は選択則から決める． |

### 既約表現のラベルについて

- ラベルの軸の取り方は CrystOD に合わせてあります．たとえば平面 D2h 分子のエチレンでは，HOMO は Mulliken の慣用の 1b₃u ではなく 1b₂u になります．エネルギー準位図と分子軌道ダイアグラムで同じラベルが出るようにするためです．
- 直線分子 (C∞v，D∞h) は σ，π，δ と g / u，原子は 1s，2p，3d のように表示します．
- CrystOD に指標表がない点群 (D4d など) では，ラベルと活性は表示されません．計算そのものは行えます．

### COOP と COHP の定義について

元素 A と元素 B の組について，分子軌道 i の寄与を次のように定義しています (μ は A の原子の基底関数，ν は B の原子の基底関数で，同じ原子どうしは除く．A–B と B–A の両方の向きを数える)．

- COOP_i = Σ C_μi S_μν C_νi (S は重なり行列)
- COHP_i = Σ C_μi F_μν C_νi (F は Fock 行列，単位は eV)

軌道ごとに，原子内の項とすべての組の COOP を足すと 1，COHP を足すと軌道エネルギー ε_i になります．
授業のスクリプト `calc_pyscf_dos.py` は片方の向きだけを数え，COHP には Fock 行列ではなく 1 電子ハミルトニアン (h_core) を使っています．そのため，このアプリの COOP は授業のスクリプトのちょうど 2 倍になり，COHP は値が異なります (符号の意味は同じです)．

## 制限

- 分子と原子だけを扱います (周期系は扱いません)．
- 扱う理論は HF，DFT，MP2，CCSD，CCSD(T) です．熱化学量 (エンタルピー，自由エネルギー) は，この版にはありません．
- MP2，CCSD，CCSD(T) では振動解析ができません．構造緩和は HF の面で行います (相関を入れた構造ではありません)．
- CCSD と CCSD(T) は計算量が基底関数の数の 6〜7 乗で増えます．小さな分子と小さな基底関数で使ってください．
- 結合長の走査は 2 原子分子だけです．結合を大きく伸ばしたところでは，制限計算 (RHF など) の曲線は正しい解離の極限になりません．また，SCF や CCSD が収束しない点が出ることがあります (その点は白抜きで表示され，当てはめには使われません)．
- ROHF / ROKS では振動解析ができません (解析的ヘシアンがないため)．
- 分子軌道ダイアグラムは制限計算 (閉殻または ROHF) だけです．
- IR と Raman は活性かどうかだけを表示します．強度は計算しません．
- PyPI で配布されている macOS 用の PySCF は 1 スレッドで動きます．ベンゼンの B3LYP/6-31G* では SCF が約 2 秒，振動解析が約 90 秒かかります (Mac Studio M3 Ultra)．重い計算の前には確認の画面が出ます．
- macOS では，numpy と scipy の行列計算 (OpenBLAS) のスレッド数を 4 に抑えています (抑えないと，小さな行列の計算でスレッドが空回りして遅くなるため)．環境変数 `OPENBLAS_NUM_THREADS` を設定すれば変えられます．
- macOS 12.3〜14 と，学生の Windows の PC では，まだ動かして確かめていません (確かめたのは macOS 15.6 と GitHub の Windows 機です)．

## 開発者向け

### 構成

計算エンジン (Python) と画面 (HTML / JavaScript) を，このコンピューターの中だけの HTTP 通信 (127.0.0.1) でつないでいます．ウィンドウは pywebview で，macOS では WKWebView，Windows では WebView2 を使います．

```
src/orbitus/
  __main__.py   起動 (ウィンドウ / ブラウザ / サーバーだけ / 自己診断)
  server.py     HTTP サーバー (標準ライブラリだけ)．API は docs/API.md
  session.py    読み込んだ構造と結果
  settings.py   設定ファイル (結果の保存先) の読み書き
  jobs.py       計算を別プロセスで実行する (1 度に 1 つ，中止できる)
  winsupport.py Windows だけの起動時の確認 (WebView2 ランタイムなど)
  engine/       計算エンジン (サーバーなしでも import して使える)
    xyzio.py      XYZ / SDF の読み書き，結合長と結合角
    options.py    基底関数と汎関数の一覧，サンプル分子の一覧，計算時間の目安
    symmetry.py   点群，対称化，既約表現，IR / Raman 活性 (CrystOD を使う)
    calc.py       SCF，電子相関，構造緩和，振動解析，結合長の走査 (PySCF，geomeTRIC)
    dos.py        状態密度の重み，COOP / COHP
    orbitals.py   波動関数の cube データ
    modiagram.py  CrystOD の分子軌道ダイアグラム
  web/          画面 (ビルド不要の HTML / CSS / JavaScript，3Dmol.js を同梱)
  data/examples/ サンプル分子 (XYZ ファイル 137 個)
packaging/      配布用にまとめるための設定 (PyInstaller，ディスクイメージ，Windows のインストーラー)
  make_icon.py          アイコン (icon.png，icon.icns，icon.ico) と画面の見出しの画像 (web/img/brand.png) を作る
.github/workflows/  Windows 版のテストとビルド (GitHub Actions)
tests/          pytest
```

### 環境

```bash
uv venv --python 3.12 .venv
```

```bash
uv pip install --python .venv/bin/python -e ".[dev]"
```

- PySCF は 2.15.0 に固定しています．Windows 用の wheel が初めて配布された版で，かつ macOS (Apple Silicon) 用の wheel もある版だからです (2.15.1 には macOS arm64 用の wheel がありません)．
- CrystOD は PyPI の 0.5.x を使います．`engine/symmetry.py` は CrystOD の内部の関数をいくつか使っているので，上限を 0.6 未満にしています．

### テスト

```bash
.venv/bin/python -m pytest -q
```

点群，分子軌道のラベル，振動の既約表現と選択則，構造緩和，cube の規格化，電子相関のエネルギー，状態密度の和の規則，結合長の走査，HTTP API を，H2O，NH3，CH4，C6H6，CO2，O2 などで確かめます (210 件，約 1 分 20 秒)．Windows 用の処理とスレッド数の設定のテストも含みます．

授業資料との比較のテストは，環境変数 `ORBITUS_LECTURE_DIR` に授業資料のフォルダを指定したとき (または，その場所を `tests/.lecture_dir` の 1 行目に書いたとき) だけ行います．

### 自己診断

実際のウィンドウの中で，アプリが自分で一連の操作 (読み込み → ① → 軌道表示 → ② → ③ → 振動の再生 → ④ → MP2 → 状態密度 → ⑤ → 保存先の変更 など，15 段階) を行い，結果と画面の画像をフォルダに書き出して終了します．新しい OS や Windows で動作を確かめるときに使います．

```bash
.venv/bin/python -m orbitus --self-test ~/Desktop/orbitus-selftest
```

アプリにまとめた版でも同じです．

```bash
dist/OrbiTUS.app/Contents/MacOS/OrbiTUS --self-test ~/Desktop/orbitus-selftest
```

`report.json` の `ok` が `true` なら合格です．終了コードは，合格が 0，不合格が 1，時間切れが 2 です．
自己診断は，指定したフォルダの中の `settings.json` と `workspace` フォルダだけを使います．ふだんの設定ファイルと結果のフォルダには触れません．

## Windows への対応

同じコードが Windows でも動きます．GitHub Actions の Windows 機 (windows-latest，x64) で，次のことを確かめています．

- `pytest` がすべて通る (授業資料との比較だけは，資料がないので行いません)．
- PyInstaller でまとめた `OrbiTUS.exe` の自己診断 (15 段階) が，日本語と空白を含むフォルダで通る．
- インストーラーで入れた版でも自己診断が通り，アンインストールできる．
- 上書きでインストールすると保存先の設定が残る．アンインストールすると設定は消え，計算結果のフォルダは残る．
- QuantumChem-TUS 0.2.0 が入っている状態で OrbiTUS のインストーラーを実行すると，古い版が削除されて OrbiTUS に置き換わる．

自己診断の数値 (H2O の全エネルギー，MP2 の相関エネルギー，振動数，H2 の走査) は，macOS 版と表示の桁まで一致します．
ただし，確かめたのは GitHub の Windows 機の上だけです．学生の Windows 10 / 11 の PC では，まだ動かしていません．

Windows では次の点が macOS と異なります．

- アプリと計算用のプロセスは，Python の UTF-8 モードで動きます (CrystOD が分子軌道ダイアグラムの HTML を書き出すとき，日本語 Windows の既定の文字コードでは失敗するため)．
- 起動するときに，WebView2 ランタイムと .NET Framework 4.7.2 以降があるかを調べ，ないときは案内を表示します．
- ウィンドウの大きさを画面に合わせます (1366 × 768 の画面など)．
- ログは `%LOCALAPPDATA%\OrbiTUS\logs` に書きます．
- PySCF 2.15.0 には Windows 用の wheel (win_amd64) があるので，WSL は要りません．

## 配布用のファイルの作り方

### macOS (.dmg)

```bash
packaging/build_macos.sh
```

```bash
packaging/build_dmg.sh
```

1 つ目で `dist/OrbiTUS.app` (約 100 秒，約 246 MB) が，2 つ目で `dist/OrbiTUS-<版>-macOS-arm64.dmg` (約 50 秒，約 90 MB) と，その SHA-256 を書いたファイルができます．

`build_macos.sh` は，まとめたアプリの中のすべての実行ファイルについて，必要な macOS の版 (12.3 以下であること) と arm64 であることを調べ，合わなければ失敗します．
numpy，scipy，orjson は，何も指定せずに入れると新しい macOS 専用の wheel になるので，古い macOS でも動く wheel に入れ替えてからビルドします．

```bash
MACOSX_DEPLOYMENT_TARGET=12.0 uv pip install --python .venv/bin/python --python-platform aarch64-apple-darwin --only-binary :all: --reinstall-package numpy --reinstall-package scipy --reinstall-package orjson "numpy==2.5.5" "scipy==1.18.1" "orjson==3.13.0"
```

### Windows (.exe)

Windows の PC (x64) に Python 3.12 と Inno Setup 6.3 以降を入れて，次を実行します．

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -SelfTest
```

`dist\` に，インストーラー (`OrbiTUS-<版>-Windows-x64-Setup.exe`)，zip，SHA-256 の一覧 (`SHA256SUMS-Windows-x64.txt`) ができます．使うパッケージの版は `packaging/requirements-windows.txt` で固定しています (macOS で確かめた版と同じです)．

Windows の PC がなくても，GitHub Actions の「Build Windows」(`.github/workflows/build-windows.yml`) を手動で実行すれば，テスト，ビルド，自己診断，インストールの確認までを行い，できたファイルを Artifacts に置きます．

### 署名について

どちらのファイルにも，開発元を証明する署名はありません (macOS は仮の署名だけで公証なし，Windows はコード署名なし)．そのため，初めて開くときに「ダウンロードとインストール」に書いた操作が必要です．
この警告をなくすには，macOS では Apple Developer Program の Developer ID での署名と公証が，Windows ではコード署名の証明書が必要です．

## ライセンスと謝辞

MIT License ([LICENSE](LICENSE))．次のソフトウェアを使っています．

- [PySCF](https://pyscf.org/) (Apache-2.0)
- [geomeTRIC](https://github.com/leeping/geomeTRIC) (BSD-3-Clause)
- [CrystOD](https://pypi.org/project/CrystOD/) (MIT)
- [3Dmol.js](https://3dmol.csb.pitt.edu/) (BSD-3-Clause，`src/orbitus/web/vendor/` に同梱)
- [pywebview](https://pywebview.flowrl.com/) (BSD-3-Clause)
