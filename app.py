import base64
from collections import Counter
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import os
import re
import threading
import time
import urllib.parse
from janome.tokenizer import Tokenizer
from PIL import Image, ImageDraw, ImageFont
import requests
import streamlit as st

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
        "コレ", "ソレ", "アレ", "ココ", "ソコ", "アソコ",
        "コイツ", "ソイツ", "ドコ", "ナニ", "あと", "しん",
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
    top_words = word_counts.most_common(5)
    all_words = word_counts.most_common()

    if not top_words:
        return "【静寂を愛する白銀の図書委員】", top_words, all_words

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
            f"【{t1}を白銀に刻み{t2}と{t3}を誌面に記す編纂者】",
            f"【{t1}を司り{t2}を解き明かし{t3}の言葉を極めし賢者】",
            f"【{t1}の羊皮紙を紐解き{t2}と{t3}の真理を紡ぐ語り部】",
            f"【{t1}の筆跡に{t2}を重ね{t3}の領域を統べる絶対者】",
            f"【{t1}を胸に{t2}の詩編を詠み{t3}を愛でる雪原知識人】",
            f"【{t1}の書庫から{t2}を取り出し{t3}の未来を描く創世主】",
            f"【{t1}を誌面に讃え{t2}と{t3}の旋律を奏でる超越者】",
            f"【{t1}のペンを握り{t2}の深淵と{t3}の極致へ挑む探求者】",
            f"【{t1}を記しし原稿に{t2}と{t3}の軌跡を残す職人】",
            f"【{t1}の書巻を広げ{t2}をしたため{t3}を語り継ぐマスター】",
        ]
        selected_idx = hash_value % len(special_templates)
        return special_templates[selected_idx], top_words, all_words

    top1, count1 = top_words[0]
    top2 = (
        top_words[1][0]
        if len(top_words) > 1
        else ("言葉" if top1 != "言葉" else "話題")
    )

    if count1 >= 40:
        templates = [
            f"【{top1}の白銀図書館で{top2}の真理を刻みし絶対神】",
            f"【{top1}を司る万年筆で{top2}の創世記を編む創世主】",
            f"【{top1}の書架を紐解き{top2}の極致を記す支配者】",
            f"【{top1}を氷晶のペンに込め{top2}の未来へ導く超越者】",
            f"【{top1}の深淵を統べし者にして{top2}を詩う絶対者】",
            f"【{top1}の羊皮紙を刻み{top2}の大体系を創出せし神】",
            f"【{top1}を筆先から放ち{top2}の世界を創造せし創世主】",
            f"【{top1}の大百科を著し{top2}の真理を掲げる支配者】",
            f"【{top1}のインクで歴史を染め{top2}の運命を執筆せし絶対神】",
            f"【{top1}の全書庫を制し{top2}の真髄に到達せし超越者】",
        ]
    elif count1 >= 25:
        templates = [
            f"【{top1}を白銀に刻み{top2}の物語をしたためる覇王】",
            f"【{top1}の空に想いを馳せ{top2}の章を詠む英雄】",
            f"【{top1}の書庫に深く潜り{top2}の真理を極めし執筆者】",
            f"【{top1}の書巻を広げ{top2}の領域を統べる主】",
            f"【{top1}を凍てつく筆気に込め{top2}を描く者】",
            f"【{top1}の図書室で静かに{top2}の解を導く英雄】",
            f"【{top1}を原稿用紙に走らせ{top2}を解き明かす覇王】",
            f"【{top1}を万年筆に宿し{top2}の歴史を紡ぐ主】",
            f"【{top1}に栞を挟み{top2}の魅力を熱く語る探求者】",
            f"【{top1}の美しい筆致で{top2}の誌面を彩る覇王】",
        ]
    elif count1 >= 10:
        templates = [
            f"【{top1}のインクを紡ぎ{top2}の軌跡を記す探求者】",
            f"【{top1}のノートを開き{top2}の世界を拓くマスター】",
            f"【{top1}を愛する文豪として{top2}の物語を綴る伝道者】",
            f"【{top1}の氷晶を抱き{top2}の物語をしたためる職人】",
            f"【{top1}の原稿用紙に{top2}の想いを走らせるマスター】",
            f"【{top1}の書簡をしたため{top2}への愛を語る編纂者】",
            f"【{top1}を冴えた筆先で捉え{top2}の詩をしたためる探求者】",
            f"【{top1}の静寂の中で{top2}の旋律を紡ぐ職人】",
            f"【{top1}の書架から紐解き{top2}を語り継ぐ伝道者】",
            f"【{top1}をインク瓶から掬い{top2}の言葉へ昇華させるマスター】",
        ]
    else:
        templates = [
            f"【{top1}のキャンバスに{top2}の記憶を書き留める新星】",
            f"【{top1}を雪の羽ペンに載せ{top2}を優しく綴る者】",
            f"【{top1}のぬくもりを胸に{top2}を誌面に描く者】",
            f"【{top1}の風に乗り{top2}の書簡を届ける案内人】",
            f"【{top1}の傍らにペンを置き{top2}を愛でる案内人】",
            f"【{top1}のメモ帳を開き{top2}を小さくしたためる新星】",
            f"【{top1}をノートの片隅に記し{top2}を描く者】",
            f"【{top1}の書架の前で静かに{top2}を語る愛好家】",
            f"【{top1}の便せんを広げ{top2}の手紙をしたためる者】",
            f"【{top1}を氷の結晶のペンで{top2}の横にそっと記す新星】",
        ]

    selected_idx = hash_value % len(templates)
    selected_title = templates[selected_idx]

    return selected_title, top_words, all_words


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
def create_card_image(author_name, title, top_words, theme="おまさい"):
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
        (85, 28),
        "うつログ",
        font_ruby,
        text_sub,
        outline_color=outline_c,
        outline_range=outline_r,
    )

    draw_text_with_outline(
        draw,
        (50, 45),
        "うつろ書架の称号診断",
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

    # 6. フッター
    draw_text_with_outline(
        draw,
        (50, 490),
        "#うつろ書架の称号診断  |  氷室うつろ非公式ファンツール",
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
@st.cache_data(ttl=3600, show_spinner=False)
def analyze_comments_cached(comments_tuple):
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
                    title, top_words, all_words = analyze_comments_cached(
                        tuple(comments)
                    )
                st.session_state["title"] = title
                st.session_state["top_words"] = top_words
                st.session_state["all_words"] = all_words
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
        target_author, title, top_words, theme=selected_theme
    )

    st.image(
        img_bytes, caption=f"称号名刺カード（{selected_theme}）", use_container_width=True
    )

    st.write("")

    btn_col1, btn_col2 = st.columns([1, 1])

    with btn_col1:
        st.download_button(
            label="💾 選択した名刺画像を保存する",
            data=img_bytes,
            file_name=f"utsulog_card_{target_author}_{selected_theme}.png",
            mime="image/png",
            use_container_width=True,
        )

    with btn_col2:
        # ★ 静的な OGP を保持した GitHub Pages の URL（末尾に ?v=2 を付与してXのキャッシュを強制更新）
        share_app_url = "https://kotatutomikan001-cpu.github.io/utsulog-title-generator/?v=2"

        raw_tweet_text = (
            f"{target_author} の獲得称号は…\n\n"
            f"✨ {title} ✨\n\n"
            f"👇 うつろ書架（うつログ）の称号診断はこちら！\n"
            f"{share_app_url}\n\n"
            f"※保存した名刺画像を添えてポストしてね！\n"
            f"#うつろ書架の称号診断 #うつログ #氷室うつろ"
        )
        encoded_text = urllib.parse.quote(raw_tweet_text)
        tweet_url = f"https://x.com/intent/post?text={encoded_text}"

        st.markdown(
            f'<a href="{tweet_url}" target="_blank" class="x-share-btn" style="width: 100%; display: block; text-align: center;">𝕏 に称号をポストする</a>',
            unsafe_allow_html=True,
        )
