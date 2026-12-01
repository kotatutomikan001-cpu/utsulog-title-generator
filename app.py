import base64
from collections import Counter
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import json
import os
import re
import threading
import time
import urllib.parse
from janome.tokenizer import Tokenizer
from PIL import Image, ImageDraw, ImageFont
import requests
import streamlit as st

try:
    import streamlit.components.v1 as components
except Exception:  # 将来のStreamlitで廃止されてもアプリ全体が落ちないように
    components = None

# -------------------------------------------------------------
# 同時アクセス対策：形態素解析（CPU負荷が高い処理）の同時実行数を制限
# コメント取得はAPIへの軽いHTTPリクエストなので制限は不要
# -------------------------------------------------------------
analyze_semaphore = threading.Semaphore(2)

# -------------------------------------------------------------
# 1. 画面デザイン・タイトルの設定
# -------------------------------------------------------------
st.set_page_config(
    page_title="うつログ（うつろ書架）の称号診断",
    page_icon="❄️",
    layout="centered",
)


# -------------------------------------------------------------
# ★ 日本語フォント取得関数
# -------------------------------------------------------------
def get_japanese_font():
    font_candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/ipafont-gothic/ipag.ttf",
        "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
        "NotoSansJP-Bold.ttf",
        "C:\\Windows\\Fonts\\meiryo.ttc",
    ]

    for path in font_candidates:
        if os.path.exists(path):
            return path

    return None


# -------------------------------------------------------------
# ★ 背景画像・CSSのデザイン設定
# -------------------------------------------------------------
def set_bg_image():
    image_file = None
    mime_type = "image/png"

    if os.path.exists("bg.png"):
        image_file = "bg.png"
        mime_type = "image/png"
    elif os.path.exists("bg.jpg"):
        image_file = "bg.jpg"
        mime_type = "image/jpeg"

    bg_style = ""
    if image_file:
        with open(image_file, "rb") as f:
            encoded_string = base64.b64encode(f.read()).decode()
        bg_style = f'background-image: url("data:{mime_type};base64,{encoded_string}") !important;'
    else:
        bg_style = "background: linear-gradient(135deg, #e0c3fc 0%, #8ec5fc 100%) !important;"

    css = f"""
    <style>
    /* 全体背景 */
    .stApp {{
        {bg_style}
        background-size: cover !important;
        background-position: center !important;
        background-attachment: fixed !important;
    }}
    
    [data-testid="stHeader"] {{
        background-color: rgba(0,0,0,0) !important;
    }}
    
    /* メインエリア幅 */
    .main .block-container {{
        max-width: 720px !important;
        padding-top: 2rem !important;
    }}

    /* 上の黒ウィンドウ枠（常に白文字固定） */
    .header-box {{
        background-color: rgba(15, 23, 42, 0.92) !important;
        color: #ffffff !important;
        padding: 2rem !important;
        border-radius: 16px !important;
        border: 2px solid #334155 !important;
        box-shadow: 0 10px 25px rgba(0, 0, 0, 0.3) !important;
        margin-bottom: 1.5rem !important;
        position: relative !important;
    }}

    /* 「新」ギザギザ吹き出しバッジ（斜めに貼ったステッカー風） */
    .new-badge {{
        position: absolute;
        top: -24px;
        left: -12px;
        width: 88px;
        height: 88px;
        transform: rotate(-14deg);
        filter: drop-shadow(0 4px 8px rgba(0, 0, 0, 0.35));
        z-index: 5;
        pointer-events: none;
    }}
    .new-badge svg {{
        width: 100%;
        height: 100%;
        display: block;
    }}
    .new-badge span {{
        position: absolute;
        inset: 0;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 2.1rem;
        font-weight: 900;
        color: #e60012;
        line-height: 1;
    }}
    @media (max-width: 600px) {{
        .new-badge {{
            width: 68px;
            height: 68px;
            top: -18px;
            left: -6px;
        }}
        .new-badge span {{
            font-size: 1.6rem;
        }}
    }}

    .header-box h1 {{
        color: #f8fafc !important;
        font-size: 1.8rem !important;
        margin-bottom: 1rem !important;
        line-height: 1.4 !important;
    }}

    /* ルビ（ふりがな）用スタイリング */
    .header-box ruby {{
        ruby-align: center;
    }}
    
    .header-box rt {{
        font-size: 0.55em !important;
        color: #94a3b8 !important;
        font-weight: normal !important;
    }}

    .header-box p {{
        color: #f1f5f9 !important;
        font-size: 0.95rem !important;
        line-height: 1.7 !important;
        margin-bottom: 0.8rem !important;
    }}

    .header-box .notice-text {{
        color: #cbd5e1 !important;
        font-size: 0.85rem !important;
        line-height: 1.5 !important;
        border-top: 1px solid #334155 !important;
        padding-top: 0.8rem !important;
        margin-top: 0.8rem !important;
    }}

    /* 下のフォーム枠（白背景固定） */
    div[data-testid="stTextInput"], div[data-testid="stRadio"], div[data-testid="stButton"] {{
        background-color: rgba(255, 255, 255, 0.95) !important;
        padding: 1rem 1.25rem !important;
        border-radius: 12px !important;
        margin-bottom: 1rem !important;
        box-shadow: 0 4px 15px rgba(0,0,0,0.1) !important;
        box-sizing: border-box !important;
        width: 100% !important;
    }}

    /* 枠の幅を全体で揃える（要素コンテナも全幅に） */
    div[data-testid="stElementContainer"] {{
        width: 100% !important;
    }}

    /* 獲得ボタンを枠いっぱいに広げる */
    div[data-testid="stButton"] button {{
        width: 100% !important;
    }}

    /* フォーム枠内文字色（黒・ネイビー固定） */
    div[data-testid="stTextInput"] label, 
    div[data-testid="stRadio"] label, 
    div[data-testid="stRadio"] p,
    div[role="radiogroup"] label span {{
        color: #0f172a !important;
        font-weight: 600 !important;
    }}

    div[data-testid="stTextInput"] input {{
        color: #0f172a !important;
        background-color: #ffffff !important;
    }}

    div[data-testid="stTextInput"] input::placeholder {{
        color: #64748b !important;
    }}
    
    /* Xシェア用カスタムリンクボタン */
    .x-share-btn {{
        display: inline-block;
        background-color: #000000;
        color: #ffffff !important;
        font-weight: bold;
        padding: 0.6rem 1.2rem;
        border-radius: 8px;
        text-decoration: none;
        text-align: center;
        box-shadow: 0 4px 10px rgba(0,0,0,0.2);
    }}
    .x-share-btn:hover {{
        background-color: #333333;
    }}
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)


# 背景デザインの適用
set_bg_image()

# -------------------------------------------------------------
# ★ 黒背景枠の中に入れるタイトル・案内文章エリア
# -------------------------------------------------------------
st.markdown(
    """
    <div class="header-box">
        <div class="new-badge">
            <svg viewBox="0 0 100 100"><polygon points="50.0,0.0 57.6,11.7 69.1,3.8 71.7,17.6 85.4,14.6 82.4,28.3 96.2,30.9 88.3,42.4 100.0,50.0 88.3,57.6 96.2,69.1 82.4,71.7 85.4,85.4 71.7,82.4 69.1,96.2 57.6,88.3 50.0,100.0 42.4,88.3 30.9,96.2 28.3,82.4 14.6,85.4 17.6,71.7 3.8,69.1 11.7,57.6 0.0,50.0 11.7,42.4 3.8,30.9 17.6,28.3 14.6,14.6 28.3,17.6 30.9,3.8 42.4,11.7" fill="#ffd21f" stroke="#e60012" stroke-width="2.5"/></svg>
            <span>新</span>
        </div>
        <h1>❄️ <ruby>うつろ書架<rt>うつログ</rt></ruby>の称号診断 🖋️</h1>
        <p>@から始まる投稿者名を入力してボタンを押すと、うつログを介して過去に”Utsuro CH. 氷室うつろ”で発言したコメントの傾向を解析して「称号」を自動生成します。<br>果たしてどんな称号が誕生してしまうのか・・・？？？</p>
        <div class="notice-text">
            ※検索機能をお借りしているうつログのサーバー負荷軽減および処理時間短縮のため、解析件数を選択できるようにしています。（仕様上、過去コメントは最大10000件まで遡ることができます）<br>
            ※過去コメントのデータ取得処理はクラウドサーバー上で行われるため、スマホの通信量（ギガ）消費はごくわずか（1回あたり数MB程度）です。安心してご利用ください。
        </div>
    </div>
""",
    unsafe_allow_html=True,
)

# -------------------------------------------------------------
# 2. コメント取得（うつログAPI直接取得版）
#    ブラウザを起動せずAPIを直接叩くので高速＆同時アクセスに強い。
#    取得結果はプロセス内でキャッシュし、モード間でも使い回す
#    （例：10000件モードで取得済みなら500件モードは即返せる）。
# -------------------------------------------------------------
UTSULOG_API_URL = "https://api.utsulog.in/search"
API_PAGE_SIZE = 100
API_MAX_WINDOW = 10000  # API側の上限（これ以上古いコメントは返ってこない）
CACHE_TTL_SEC = 3600
CACHE_MAX_AUTHORS = 50


class UtsulogFetchError(Exception):
    """うつログAPIへの接続に失敗したときに投げる例外"""


@st.cache_resource
def _comment_store():
    # author -> {"ts": float, "comments": [str], "complete": bool}
    return {"lock": threading.Lock(), "data": {}}


@st.cache_resource
def _get_tokenizer():
    # Janomeの辞書読み込みはプロセス内で1回だけ
    return Tokenizer()


@st.cache_resource
def _get_http_session():
    session = requests.Session()
    session.headers.update({"User-Agent": "utsulog-title-generator/2.0"})
    return session


def _fetch_page(session, author_name, offset):
    """1ページ分（100件）を取得。失敗時は少し待って最大3回まで再試行"""
    last_error = None
    for attempt in range(3):
        try:
            resp = session.get(
                UTSULOG_API_URL,
                params={
                    "q": "",
                    "from_": offset,
                    "exact": "false",
                    "author_name": author_name,
                },
                timeout=20,
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("total") or 0, data.get("results") or []
        except Exception as e:  # 通信エラー・HTTPエラー・JSON異常をまとめて再試行
            last_error = e
            time.sleep(0.8 * (attempt + 1))
    raise UtsulogFetchError(str(last_error))


def fetch_comments_api(author_name, max_comments, progress_bar=None, status_text=None):
    """author_name の直近コメントを最大 max_comments 件まで取得して本文リストを返す。

    キャッシュに十分な件数があればAPIを叩かず即返す。
    接続に失敗した場合は UtsulogFetchError を投げる（コメント0件とは区別する）。
    """
    store = _comment_store()
    now = time.time()

    with store["lock"]:
        entry = store["data"].get(author_name)
        if entry and now - entry["ts"] < CACHE_TTL_SEC:
            cached = entry["comments"]
            if len(cached) >= max_comments or entry["complete"]:
                return list(cached[:max_comments])
        elif entry:
            del store["data"][author_name]

    session = _get_http_session()
    total, first_results = _fetch_page(session, author_name, 0)
    if total == 0 or not first_results:
        with store["lock"]:
            store["data"][author_name] = {
                "ts": now,
                "comments": [],
                "complete": True,
            }
        return []

    target = min(max_comments, total, API_MAX_WINDOW)
    pages = {0: first_results}
    offsets = list(range(API_PAGE_SIZE, target, API_PAGE_SIZE))

    def _update_progress(done_pages):
        if progress_bar is not None and offsets:
            progress_bar.progress(min(100, int(done_pages / (len(offsets) + 1) * 100)))
        if status_text is not None:
            got = sum(len(v) for v in pages.values())
            status_text.text(f"データ収集中... ({got}件取得済み)")

    if offsets:
        _update_progress(0)
        done = 0
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                executor.submit(_fetch_page, session, author_name, off): off
                for off in offsets
            }
            for future in as_completed(futures):
                off = futures[future]
                # UtsulogFetchError はそのまま上に投げる
                _, results = future.result()
                pages[off] = results
                done += 1
                _update_progress(done)

    seen_ids = set()
    comments = []
    for off in sorted(pages):
        for item in pages[off]:
            cid = item.get("id")
            if cid is not None:
                if cid in seen_ids:
                    continue
                seen_ids.add(cid)
            text = (item.get("message") or "").strip()
            if text:
                comments.append(text)

    comments = comments[:max_comments]
    complete = len(comments) >= total or target >= API_MAX_WINDOW

    with store["lock"]:
        store["data"][author_name] = {
            "ts": now,
            "comments": comments,
            "complete": complete,
        }
        # 肥大化防止：古い順に間引く
        while len(store["data"]) > CACHE_MAX_AUTHORS:
            oldest = min(store["data"], key=lambda k: store["data"][k]["ts"])
            del store["data"][oldest]

    if status_text is not None:
        status_text.empty()
    if progress_bar is not None:
        progress_bar.empty()

    return comments


# -------------------------------------------------------------
# 3. 称号生成関数（アーカイブ表記ゆれ＆抽出強化版）
# -------------------------------------------------------------
def generate_nickname(comments):
    tokenizer = _get_tokenizer()
    words = []

    custom_keywords = [
        "アーカイブ",
        "あーかいぶ",  # ひらがな表記も考慮
        "シュウォッチ",
        "連打測定",
        "スパチュンパートナーズ",
        "スパチュンパートナー",
        "ゴッドハンド",
        "ミニうつろ",
        "ねろんが様",
        "ねろんが",
        "星めぐり学園",
        "11月15日",
        "ラルフさん",
        "美樹原",
        "お姉ちゃん",
        "姉ちゃん",
        "ワビスケ",
        "侘助",
        "鬼武者",
        "一閃",
        "リアイベ",
        "オフイベ",
        "毒チワワ",
        "カス姉",
        "涅槃",
        "CCJP",
        "KONAMI",
        "コナミ",
        "CAPCOM",
        "カプコン",
        "案件",
        "DbD",
        "歌枠",
        "シレン",
        "超神髄",
        "誕生日",
        "グッズ",
        "連射",
        "連打",
        "AC",
        "しゅがしゅが",
        "BLEACH",
        "ブリーチ",
        "ワイリー",
        "3Dお披露目",
        "ロザリー",
        "ドラゴンキラー",
        "コントローラー",
        "千手皎天汰炮",
        "フバーハ",
        "モンスター",
        "ぱふぱふ",
        "メラゾーマ",
        "ウェスカー",
        "ケモナー",
        "イマジナリー",
        "イントネーション",
        "エスターク",
        "グリムジョー",
        "天鎖斬月",
        "悪代官",
        "バリー",
        "ポップコーン",
        "ドン観音寺",
        "ゲームセンター",
        "niceboat",
        "うつ郎くん",
        "しゅがキャン",
        "きたわね",
        "しゅが",
    ]

    stop_words = {
        "カイブ",  # 分割された「カイブ」は除外
        "げん",
        "うつろ",
        "流石",
        "さすが",
        "すか",
        "こと",
        "よう",
        "そう",
        "これ",
        "それ",
        "あれ",
        "どれ",
        "今日",
        "次回",
        "自分",
        "やつ",
        "なん",
        "ため",
        "さん",
        "ちゃん",
        "思い",
        "感じ",
        "いい",
        "ある",
        "する",
        "居る",
        "ない",
        "みたい",
        "んじゃ",
        "はず",
        "分け",
        "どこ",
        "そこ",
        "あっち",
        "こっち",
        "時間",
        "気",
        "お疲れ様",
        "あり",
        "なし",
        "うち",
        "どこか",
        "そこら",
        "もの",
        "ほう",
        "明日",
        "…",
        "...",
        "..",
        "‥",
        "―",
        "〜",
        "～",
        "草",
        "かな",
        "たら",
        "から",
        "まで",
        "だけ",
        "ほど",
        "くらい",
        "ぐらい",
    }

    allowed_subcategories = [
        "一般",
        "固有名詞",
        "サ変接続",
        "形容動詞語幹",
        "ナイ形容詞語幹",
        "副詞可能",
        "接尾",
    ]

    symbol_pattern = re.compile(
        "["
        "\U0001f300-\U0001f9ff"
        "\U0001fa00-\U0001fa9f"
        "\u2600-\u27bf"
        "\ufe0f"
        "\u2744"
        "…‥・―─━ー～〜!！?？♪★☆◇◆◎○●"
        "]+",
        flags=re.UNICODE,
    )

    symbol_only_pattern = re.compile(r"^[\.\…\―\─\━\─\ー\～\〜\-\_]+$")

    # ★ 名詞抽出の改善（2026-12 改修）
    # ・YouTubeカスタム絵文字コード（:_www: など）を先に除去（APIの生テキスト対策）
    # ・カスタムキーワードは長い順に処理して部分一致の誤爆を防ぐ
    # ・連続する名詞を複合名詞として結合（「星めぐり＋学園」のような分割対策）
    # ・接尾・副詞可能は単独では数えない（「くん」「さっき」等の断片対策）
    # ・カタカナ指示語（コレ/ココ等）をストップワードに追加
    emoji_code_pattern = re.compile(r":_[^:\s]+:")
    extra_stop_words = {
        "BLE", "Dお披露目", "boat", "km", "nice", "on",
        "|:", "ぁって", "あと", "あま", "ぃぃ", "いくみ",
        "いや", "ぅん", "うめぇなぁ", "ぇえ", "ぇた", "ぉぉ",
        "ぉぉお", "ぉし", "ぉん", "かわり", "かん", "きた",
        "ぐう", "ぐっは", "こいつ", "ごっちゃ", "さそう", "しずく",
        "しょうが", "しん", "ただ", "たより", "だめ", "つば",
        "とこ", "ばん", "ぱふぱふで記憶", "ぱん", "ひでぇ", "ほんと",
        "まさい", "まじ", "まち", "まり", "むげんのチケット", "もろ",
        "ゅう", "ゅが", "ゅがが", "ゅがキャン", "ゅで", "ゅです",
        "ゅは", "ゅも", "ゅス", "ゆうべ", "ょええ", "ょん",
        "アソコ", "アラ", "アリ", "アレ", "イマジナリ", "イメ",
        "イン", "インクリ", "イントネ", "ウェスカ", "エスタ", "エタ",
        "エモ", "エレベ", "カッコ", "カッタ", "カレ", "カロリ",
        "カンマ", "ガハハ", "クリ", "クレ", "クロウ", "グリムジョ",
        "ケモナ", "コイツ", "ココ", "コテ", "コナンベリ", "コレ",
        "コレコレ", "コントロ", "コンプリ", "ゴッドサイド周辺", "ゴブ", "サツ",
        "サモ", "シュ", "ショ", "ション", "シリ", "シルバ",
        "ジュ", "ジョ", "スタ", "ステ", "スト", "スピ",
        "スマ", "ソイツ", "ソコ", "ソレ", "タイガ", "ダメ",
        "チュ", "ティ", "ティング", "テレ", "ディング", "デカ",
        "トピア", "トリアル", "ドゲ", "ドコ", "ドゴ", "ドラクエシリ",
        "ドラゴンキラ", "ドン", "ナイスナイス", "ナツ", "ナニ", "ニア",
        "ニャ", "ネットクロウ", "ハンタ", "ハンマ", "バッテリ", "バラ",
        "バリ", "パタ", "パワ", "ビス", "ビックリ", "ファイナルラスト",
        "フバ", "フルネ", "フン", "ブリ", "ブル", "ブレ",
        "プラス", "ポッド", "ポップコ", "マジ", "マスタ", "マン",
        "ミスタ", "ミラ", "ムキュ", "ムセンタ", "メッセ", "メラゾ",
        "メン", "モンキ", "モンスタ", "ヤダ", "ヤバ", "ライタ",
        "リアルモ", "ルド", "ル中", "レイ", "ロザリ", "ロッカ",
        "ロン", "ワイ", "ワイリ", "ンゲ", "ン数", "万が一",
        "上がり", "仕方", "代わり", "代官", "余裕", "優先",
        "光弾•", "出発", "名前", "大丈夫", "大事", "大変",
        "大好き", "天鎖", "好き", "完全", "年前", "年後",
        "影響", "心配", "意味", "手皎天汰炮", "最新ゲ", "条•天経•疾宝•大輪•灰色",
        "楽しみ", "無理", "登場", "皎皎", "砲塔", "確か",
        "移動", "綺麗", "観音寺", "言い方", "言い方w", "身•",
        "郎くん", "部分", "都合",
    }
    effective_stop_words = stop_words | extra_stop_words
    solo_subcategories = {
        "一般", "固有名詞", "サ変接続", "形容動詞語幹", "ナイ形容詞語幹",
    }
    part_subcategories = solo_subcategories | {"接尾", "副詞可能"}
    keywords_sorted = sorted(custom_keywords, key=len, reverse=True)

    # 分割・表記ゆれで生じた断片を正しい形に寄せる
    word_normalize = {
        "あーかいぶ": "アーカイブ",
        "ゅがしゅが": "しゅがしゅが",
    }

    def _is_valid_word(w):
        return (
            len(w) > 1
            and w not in effective_stop_words
            and not symbol_pattern.search(w)
            and not symbol_only_pattern.match(w)
            and not re.match(r"^[wｗWＷ]+$", w)
        )

    for comment in comments:
        working_comment = symbol_pattern.sub(
            " ", emoji_code_pattern.sub(" ", comment)
        )

        for ck in keywords_sorted:
            if ck in working_comment:
                count_ck = working_comment.count(ck)
                # 「あーかいぶ」も「アーカイブ」に統一
                target_word = (
                    "アーカイブ"
                    if ck in ["アーカイブ", "あーかいぶ"]
                    else (
                        "お姉ちゃん"
                        if ck == "姉ちゃん"
                        else (
                            "スパチュンパートナーズ"
                            if ck == "スパチュンパートナー"
                            else ck
                        )
                    )
                )

                for _ in range(count_ck):
                    words.append(target_word)
                working_comment = working_comment.replace(ck, " ")

        # 連続する名詞トークンを貯めて複合名詞として処理する
        noun_run = []

        def _flush_noun_run():
            if not noun_run:
                return
            if len(noun_run) == 1:
                w, sub = noun_run[0]
                if sub in solo_subcategories or sub == "*":
                    w = word_normalize.get(w, w)
                    if _is_valid_word(w):
                        words.append(w)
            else:
                merged = "".join(w for w, _ in noun_run)
                merged = word_normalize.get(merged, merged)
                if _is_valid_word(merged):
                    words.append(merged)
                else:
                    for w, sub in noun_run:
                        w = word_normalize.get(w, w)
                        if sub in solo_subcategories and _is_valid_word(w):
                            words.append(w)
            noun_run.clear()

        for token in tokenizer.tokenize(working_comment):
            pos_details = token.part_of_speech.split(",")
            pos_main = pos_details[0]
            pos_sub = pos_details[1]

            if (
                pos_main == "名詞"
                and pos_sub != "数"
                and (pos_sub in part_subcategories or pos_sub == "*")
            ):
                noun_run.append((token.base_form.strip(), pos_sub))
            elif pos_main in ["カスタム名詞", "未知語"]:
                _flush_noun_run()
                word = token.surface.strip()
                word = word_normalize.get(word, word)

                if _is_valid_word(word):
                    words.append(word)
            else:
                _flush_noun_run()
        _flush_noun_run()
    word_counts = Counter(words)
    all_words = word_counts.most_common()

    # あいさつ言葉は誰でも回数が圧倒的に多いので、上位に入った場合は
    # 「殿堂入り」として称号・ランキングの対象から分離する。
    # 殿堂入りには最低回数も必要（これ未満だと殿堂入りにはならない）
    greeting_words = {"きたわね", "しゅがしゅが"}
    greeting_hof_min_count = 10
    top5_word_set = {w for w, _ in all_words[:5]}
    hall_of_fame = [
        (w, c)
        for w, c in all_words
        if w in greeting_words
        and w in top5_word_set
        and c >= greeting_hof_min_count
    ]
    top_words = [(w, c) for w, c in all_words if w not in greeting_words][:5]

    if not top_words:
        return "【静かに見守る図書室の常連さん】", top_words, all_words, hall_of_fame

    total_count_sum = sum([count for word, count in top_words])
    primary_word_code = sum([ord(c) for c in top_words[0][0]])
    hash_value = total_count_sum + primary_word_code

    max_count = top_words[0][1]
    top_tier_words = [word for word, count in top_words if count == max_count]

    if len(top_tier_words) >= 3:
        t1, t2, t3 = (
            top_tier_words[0],
            top_tier_words[1],
            top_tier_words[2],
        )
        special_templates = [
            f"【{t1}と{t2}と{t3}をこよなく愛する者】",
            f"【{t1}・{t2}・{t3}の語り部】",
            f"【{t1}も{t2}も{t3}も全部大好きな人】",
            f"【{t1}と{t2}と{t3}に夢中な配信の友】",
            f"【{t1}・{t2}・{t3}全部盛りマスター】",
            f"【{t1}と{t2}と{t3}を語り出したら止まらない人】",
            f"【{t1}・{t2}・{t3}に生きる常連さん】",
            f"【{t1}と{t2}と{t3}の魅力を知り尽くした者】",
            f"【{t1}も{t2}も{t3}も推していくスタイル】",
            f"【{t1}・{t2}・{t3}愛好家の鑑】",
        ]
        selected_idx = hash_value % len(special_templates)
        return special_templates[selected_idx], top_words, all_words, hall_of_fame

    top1, count1 = top_words[0]
    top2 = (
        top_words[1][0]
        if len(top_words) > 1
        else ("言葉" if top1 != "言葉" else "話題")
    )

    if count1 >= 40:
        templates = [
            f"【{top1}と言えばこの人、{top2}の達人】",
            f"【{top1}を極めた{top2}マスター】",
            f"【{top1}愛が止まらない{top2}の語り部】",
            f"【誰もが認める{top1}のプロフェッショナル】",
            f"【{top1}のことなら何でも知ってる{top2}博士】",
            f"【{top1}が生活の一部になった{top2}マスター】",
            f"【{top1}を語らせたら右に出る者なし、{top2}の第一人者】",
            f"【{top1}大好きが溢れている{top2}の伝道師】",
            f"【{top1}と{top2}の二刀流マスター】",
            f"【{top1}への愛と知識が誰にも負けない{top2}の達人】",
        ]
    elif count1 >= 25:
        templates = [
            f"【{top1}が好きすぎる{top2}ファン】",
            f"【{top1}の魅力を語り続ける{top2}好き】",
            f"【{top1}に詳しい{top2}通】",
            f"【{top1}を語るのが楽しくて仕方ない{top2}愛好家】",
            f"【{top1}マスターまであと一歩の{top2}ファン】",
            f"【{top1}と{top2}をこよなく愛する常連さん】",
            f"【{top1}の話になると目が輝く{top2}好き】",
            f"【{top1}愛好家代表、{top2}の語り手】",
            f"【{top1}にどっぷりハマった{top2}ファン】",
            f"【{top1}と{top2}で毎日が充実の達人候補】",
        ]
    elif count1 >= 10:
        templates = [
            f"【{top1}好きの{top2}愛好家】",
            f"【{top1}と{top2}を応援する常連さん】",
            f"【{top1}にハマり中の{top2}ファン】",
            f"【{top1}の魅力に気づき始めた{top2}好き】",
            f"【{top1}と{top2}をゆるく推す愛好家】",
            f"【{top1}ファンとして成長中の{top2}好き】",
            f"【{top1}の話が増えてきた{top2}の常連さん】",
            f"【{top1}に興味津々な{top2}ファン】",
            f"【{top1}と{top2}のある毎日を楽しむ人】",
            f"【{top1}好きがじわじわ育っている愛好家】",
        ]
    else:
        templates = [
            f"【{top1}と出会ったばかりの{top2}初心者】",
            f"【これから{top1}にハマる{top2}の新参】",
            f"【{top1}の世界を覗き始めた旅人】",
            f"【{top1}と{top2}に興味を持ち始めた新人】",
            f"【{top1}ファンへの第一歩を踏み出した{top2}初心者】",
            f"【{top1}の入口に立ったばかりの{top2}好き見習い】",
            f"【これからが楽しみな{top1}と{top2}の新米ファン】",
            f"【{top1}の扉をそっと開けた{top2}の旅人】",
            f"【{top1}と出会って世界が広がり始めた新人】",
            f"【{top1}・{top2}デビューしたてのフレッシュファン】",
        ]

    selected_idx = hash_value % len(templates)
    selected_title = templates[selected_idx]

    return selected_title, top_words, all_words, hall_of_fame


# -------------------------------------------------------------
# ★ 縁取り文字描画用ヘルパー関数
# -------------------------------------------------------------
def draw_text_with_outline(
    draw,
    position,
    text,
    font,
    fill_color,
    outline_color=None,
    outline_range=0,
    **kwargs,
):
    x, y = position
    if outline_range > 0 and outline_color:
        for dx in range(-outline_range, outline_range + 1):
            for dy in range(-outline_range, outline_range + 1):
                if dx != 0 or dy != 0:
                    draw.text(
                        (x + dx, y + dy), text, font=font, fill=outline_color
                    )
    draw.text((x, y), text, font=font, fill=fill_color)


# -------------------------------------------------------------
# ★ テーマ別名刺画像生成関数（「言葉ランキング」表記変更版）
# -------------------------------------------------------------
def create_card_image(
    author_name, title, top_words, theme="おまさい", hall_of_fame=None
):
    width, height = 1000, 560

    specific_bg_file = None

    if theme == "おまさい":
        candidates = ["bg_omasai.png", "bg_0.png", "bg.png", "bg.jpg"]
    elif theme == "うつろ①":
        candidates = ["bg_utsuro1.png", "bg_1.png", "bg_1.jpg"]
    elif theme == "うつろ②":
        candidates = ["bg_utsuro2.png", "bg_2.png", "bg_2.jpg"]
    elif theme == "うつろ③":
        candidates = ["bg_utsuro3.png", "bg_3.png", "bg_3.jpg"]
    elif theme == "うつろ④":
        candidates = ["bg_utsuro4.png", "bg_4.png", "bg_4.jpg"]
    elif theme == "うつろ⑤":
        candidates = ["bg_utsuro5.png", "bg_5.png", "bg_5.jpg"]
    else:
        candidates = ["bg.png", "bg.jpg"]

    for cand in candidates:
        if os.path.exists(cand):
            specific_bg_file = cand
            break

    if specific_bg_file:
        img = Image.open(specific_bg_file).convert("RGBA")
        img = img.resize((width, height))
    else:
        img = Image.new("RGBA", (width, height), color=(240, 248, 255, 255))

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    if theme == "おまさい":
        card_base_bg = Image.new("RGBA", (width, height), (255, 255, 255, 160))
        img = Image.alpha_composite(img, card_base_bg)

        border_outer = (51, 65, 85, 220)
        border_inner = (148, 163, 184, 220)

        # 「おまさい」テーマ用：薄い水色（パステルブルー）の称号背景
        title_box_bg = (224, 242, 254, 230)
        title_box_border = (186, 230, 253, 255)

        text_dark = (15, 23, 42)
        text_sub = (71, 85, 105)
        red_accent = (244, 63, 94)
        outline_c = None
        outline_r = 0
    else:
        card_base_bg = Image.new("RGBA", (width, height), (255, 255, 255, 120))
        img = Image.alpha_composite(img, card_base_bg)

        border_outer = (51, 65, 85, 200)
        border_inner = (148, 163, 184, 200)

        # 「うつろ」テーマ群用：半透明の白背景
        title_box_bg = (255, 255, 255, 210)
        title_box_border = (203, 213, 225, 220)

        text_dark = (15, 23, 42)
        text_sub = (51, 65, 85)
        red_accent = (225, 29, 72)
        outline_c = (255, 255, 255)
        outline_r = 2

    draw.rectangle(
        [20, 20, width - 20, height - 20], outline=border_outer, width=3
    )
    draw.rectangle(
        [26, 26, width - 26, height - 26], outline=border_inner, width=1
    )

    font_path = get_japanese_font()

    if font_path:
        font_ruby = ImageFont.truetype(font_path, 13)
        font_header = ImageFont.truetype(font_path, 22)
        font_author = ImageFont.truetype(font_path, 32)
        font_title = ImageFont.truetype(font_path, 30)
        font_rank_head = ImageFont.truetype(font_path, 24)
        font_rank_item = ImageFont.truetype(font_path, 22)
        font_footer = ImageFont.truetype(font_path, 18)
    else:
        font_ruby = font_header = font_author = font_title = font_rank_head = (
            font_rank_item
        ) = font_footer = ImageFont.load_default()

    # 1. ヘッダー
    draw_text_with_outline(
        draw,
        (107, 28),
        "うつログ",
        font_ruby,
        text_sub,
        outline_color=outline_c,
        outline_range=outline_r,
    )

    draw_text_with_outline(
        draw,
        (50, 45),
        "新うつろ書架の称号診断",
        font_header,
        text_sub,
        outline_color=outline_c,
        outline_range=outline_r,
    )

    # 2. 投稿者名
    draw_text_with_outline(
        draw,
        (50, 85),
        f"投稿者: {author_name}",
        font_author,
        text_dark,
        outline_color=outline_c,
        outline_range=outline_r,
    )

    # 3. 称号枠
    draw.rectangle(
        [50, 145, width - 50, 235],
        fill=title_box_bg,
        outline=title_box_border,
        width=2,
    )

    # 全テーマ共通で赤系（red_accent）に統一
    title_text_color = red_accent
    draw_text_with_outline(
        draw, (70, 170), title, font_title, title_text_color, outline_range=0
    )

    # 4. ランキング見出し
    draw_text_with_outline(
        draw,
        (50, 265),
        "◇ 特徴的な言葉ランキング",
        font_rank_head,
        text_dark,
        outline_color=outline_c,
        outline_range=outline_r,
    )

    # 5. ランキング項目
    y_pos = 310
    current_rank = 1
    for idx, (word, count) in enumerate(top_words[:3]):
        if idx > 0 and count == top_words[idx - 1][1]:
            rank_str = f"第 {current_rank} 位(同率)"
        else:
            current_rank = idx + 1
            rank_str = f"第 {current_rank} 位"

        draw_text_with_outline(
            draw,
            (70, y_pos),
            f"{rank_str}:   {word}   ({count} 回)",
            font_rank_item,
            text_dark,
            outline_color=outline_c,
            outline_range=outline_r,
        )
        y_pos += 42

    # 5.5 殿堂入り（下部の帯に表示。うつろテーマでも顔に被らない位置）
    if hall_of_fame:
        band_y0, band_y1 = 428, 480
        draw.rounded_rectangle(
            [50, band_y0, width - 50, band_y1],
            radius=12,
            fill=(255, 248, 214, 235),
            outline=(217, 164, 32, 255),
            width=2,
        )
        def _vcenter_y(text, font):
            bbox = draw.textbbox((0, 0), text, font=font)
            return band_y0 + (band_y1 - band_y0 - (bbox[3] - bbox[1])) / 2 - bbox[1]

        heading_text = "★ 殿堂入り"
        draw_text_with_outline(
            draw,
            (74, _vcenter_y(heading_text, font_rank_head)),
            heading_text,
            font_rank_head,
            (161, 98, 7),
            outline_color=outline_c,
            outline_range=outline_r,
        )
        items_text = "　　".join(
            f"{w}（{c}回）" for w, c in hall_of_fame
        )
        draw_text_with_outline(
            draw,
            (255, _vcenter_y(items_text, font_rank_item)),
            items_text,
            font_rank_item,
            text_dark,
            outline_color=outline_c,
            outline_range=outline_r,
        )

    # 6. フッター
    draw_text_with_outline(
        draw,
        (50, 490),
        "#新うつろ書架の称号診断  |  氷室うつろ非公式ファンツール",
        font_footer,
        text_sub,
        outline_color=outline_c,
        outline_range=0,
    )

    final_img = Image.alpha_composite(img, overlay).convert("RGB")

    buf = io.BytesIO()
    final_img.save(buf, format="PNG")
    return buf.getvalue()


# -------------------------------------------------------------
# ★ 解析結果のキャッシュ付きラッパー
#    同じコメント集合の再解析はキャッシュから即返す。
#    実際に計算するときだけ同時実行セマフォで混雑を制御する。
# -------------------------------------------------------------
# ※ generate_nicknameの戻り値の形を変えたら、この関数名の末尾の番号も上げること。
#   （旧バージョンのキャッシュが残っていると、古い形の結果が返ってエラーになるため）
@st.cache_data(ttl=3600, show_spinner=False)
def analyze_comments_cached_v6(comments_tuple):
    acquired = analyze_semaphore.acquire(timeout=120)
    if not acquired:
        raise TimeoutError("analyze busy")
    try:
        return generate_nickname(list(comments_tuple))
    finally:
        analyze_semaphore.release()


# -------------------------------------------------------------
# 4. 画面上の操作UI部分
# -------------------------------------------------------------
input_name = st.text_input(
    "投稿者名を入力してください（@以降のユーザー名）",
    value="",
    placeholder="@ユーザー名を入力",
)

mode = st.radio(
    "解析モードを選択してください",
    options=[
        "⚡ 爆速モード（直近〜500件程度）",
        "🐢 じっくり解析モード（直近〜3000件程度）",
        "🔍 とことん解析モード（直近〜10000件程度）",
    ],
    index=0,
)

col1, col2 = st.columns([1, 1])

with col1:
    generate_btn = st.button(
        "称号を獲得する！", type="primary", use_container_width=True
    )

if generate_btn:
    raw_author = input_name.strip()
    if raw_author:
        target_author = (
            raw_author if raw_author.startswith("@") else f"@{raw_author}"
        )

        if "爆速" in mode:
            max_comments = 500
        elif "とことん" in mode:
            max_comments = 10000
        else:
            max_comments = 3000

        progress_bar = st.progress(0)
        status_text = st.empty()
        try:
            with st.spinner("うつログにアクセス中..."):
                comments = fetch_comments_api(
                    target_author,
                    max_comments,
                    progress_bar=progress_bar,
                    status_text=status_text,
                )
        except UtsulogFetchError:
            progress_bar.empty()
            status_text.empty()
            st.error(
                "うつログに接続できませんでした。少し時間をおいて再度お試しください。"
            )
            comments = None

        if comments:
            st.session_state["comments"] = comments
            st.session_state["target_author"] = target_author
            try:
                with st.spinner("言葉を解析中...（混雑時は少し待ちます）"):
                    title, top_words, all_words, hall_of_fame = (
                        analyze_comments_cached_v6(tuple(comments))
                    )
                st.session_state["title"] = title
                st.session_state["top_words"] = top_words
                st.session_state["all_words"] = all_words
                st.session_state["hall_of_fame"] = hall_of_fame
            except TimeoutError:
                st.error(
                    "現在アクセスが集中しています。少し時間をおいて再度お試しください。"
                )
        elif comments is not None:
            st.error(
                "コメントが見つかりませんでした。投稿者名が間違っている可能性があります。"
            )
    else:
        st.warning("投稿者名を入力してね！")

# -------------------------------------------------------------
# ★ 結果表示＆名刺テーマ切り替えエリア
# -------------------------------------------------------------
if "title" in st.session_state:
    target_author = st.session_state["target_author"]
    title = st.session_state["title"]
    top_words = st.session_state["top_words"]

    st.success("解析完了！")

    st.markdown("---")
    st.subheader(f"🏷️ `{target_author}` の獲得称号")
    st.header(f":red[{title}]")
    st.markdown("---")

    hall_of_fame = st.session_state.get("hall_of_fame", [])
    if hall_of_fame:
        st.subheader("👑 殿堂入り（あいさつ言葉）")
        for word, count in hall_of_fame:
            st.write(f"**🏆 殿堂入り**: `{word}` （{count} 回出現）")
        st.caption(
            "「きたわね」「しゅがしゅが」はあいさつの言葉で、皆さん回数が圧倒的に多いため、殿堂入りとして称号の対象からは外しています。（10回以上で殿堂入り）"
        )
        st.markdown("---")

    st.subheader("❄️ 特徴的な言葉ランキング 🖋️（Top 5）")

    current_rank = 1
    for idx, (word, count) in enumerate(top_words, 0):
        if idx > 0 and count == top_words[idx - 1][1]:
            rank_label = f"👑 第 {current_rank} 位 (同率)"
        else:
            current_rank = idx + 1
            rank_label = f"第 {current_rank} 位"

        st.write(f"**{rank_label}**: `{word}` （{count} 回出現）")

    st.markdown("---")

    # ★ 集計した言葉の全リスト（ランキング外も含む・確認用）
    all_words = st.session_state.get("all_words", [])
    if all_words:
        with st.expander(f"🔍 集計した言葉リスト（全{len(all_words)}語）"):
            st.caption(
                "ランキング外も含めて、集計に使った言葉すべてです。「これ違う」という言葉のチェック用にどうぞ。"
            )
            st.dataframe(
                [{"言葉": w, "回数": c} for w, c in all_words],
                hide_index=True,
                use_container_width=True,
            )
            csv_buf = io.StringIO()
            writer = csv.writer(csv_buf)
            writer.writerow(["言葉", "回数"])
            writer.writerows(all_words)
            st.download_button(
                label="💾 言葉リストをCSVで保存する",
                data=csv_buf.getvalue().encode("utf-8-sig"),
                file_name=f"utsulog_words_{target_author}.csv",
                mime="text/csv",
                use_container_width=True,
            )

    st.subheader("🎴 獲得称号名刺")

    selected_theme = st.radio(
        "名刺カードのデザインテーマを選択してください",
        options=[
            "おまさい",
            "うつろ①",
            "うつろ②",
            "うつろ③",
            "うつろ④",
            "うつろ⑤",
        ],
        index=0,
        horizontal=True,
    )

    img_bytes = create_card_image(
        target_author,
        title,
        top_words,
        theme=selected_theme,
        hall_of_fame=st.session_state.get("hall_of_fame", []),
    )

    st.image(
        img_bytes, caption=f"称号名刺カード（{selected_theme}）", use_container_width=True
    )

    st.write("")

    # ★ 共有用テキスト（OGP付きのGitHub Pages URL。?v=2 はXのキャッシュ更新用）
    share_app_url = "https://kotatutomikan001-cpu.github.io/utsulog-title-generator/?v=2"

    base_share_text = (
        f"{target_author} の獲得称号は…\n\n"
        f"✨ {title} ✨\n\n"
        f"👇 うつろ書架（うつログ）の称号診断はこちら！\n"
        f"{share_app_url}\n\n"
        f"#新うつろ書架の称号診断 #氷室うつろ"
    )

    # ★ Web Share API：スマホならカード画像と文章を持ったまま共有シート（X等）を開ける
    share_html = """
<button id="utsulogShareBtn" style="width:100%;padding:0.65rem 1rem;border:none;border-radius:8px;background:linear-gradient(90deg,#ff5f8f,#ff8a5f);color:#fff;font-size:1rem;font-weight:700;cursor:pointer;">📤 画像つきでそのまま共有する（Xなど）</button>
<p id="utsulogShareMsg" style="margin:0.4rem 0 0;font-size:0.85rem;color:#666;"></p>
<script>
const btn = document.getElementById('utsulogShareBtn');
const msg = document.getElementById('utsulogShareMsg');
btn.addEventListener('click', async () => {
  try {
    const res = await fetch('data:image/png;base64,__B64__');
    const blob = await res.blob();
    const file = new File([blob], 'utsulog_card.png', {type: 'image/png'});
    const data = {files: [file], text: __TEXT__};
    if (navigator.canShare && navigator.canShare(data)) {
      await navigator.share(data);
    } else {
      msg.textContent = 'このブラウザでは画像つき共有が使えませんでした。下の「保存する」ボタンで画像を保存してからポストしてください。';
    }
  } catch (e) {
    if (e && e.name !== 'AbortError') {
      msg.textContent = '共有を開けませんでした。下の「保存する」ボタンで画像を保存してからポストしてください。';
    }
  }
});
</script>
"""
    share_html = share_html.replace(
        "__B64__", base64.b64encode(img_bytes).decode()
    ).replace("__TEXT__", json.dumps(base_share_text))
    if components is not None:
        components.html(share_html, height=95)
        st.caption(
            "📱 スマホ（iPhone / Android）では、上のボタンから画像と文章を持ったままXアプリを開けます。PCのブラウザでは使えない場合があります。"
        )

    st.download_button(
        label="💾 選択した名刺画像を保存する",
        data=img_bytes,
        file_name=f"utsulog_card_{target_author}_{selected_theme}.png",
        mime="image/png",
        use_container_width=True,
    )
