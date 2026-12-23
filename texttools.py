"""texttools.py — تنظيف العناوين والوسوم والوصف العام، معزول عن التطبيق الرئيسي.

الاستيراد آمن: لا قراءة إعدادات ولا نداءات شبكة عند import.
"""

import re
import unicodedata


def clean_title(title, page_name="", remove_hashtags=False):
    """ينظّف العنوان مع الإبقاء على إشارة المصدر؛ لا يخفي مصدر المقطع."""
    return build_title(title, page_name, remove_hashtags, anonymize=False)


# ════════════════════════════════════════════════════
# v4.9 — تنظيف النص + إسناد المصدر + تصنيف أخطاء الرفع + التحقق + تغليف المقطع
# ════════════════════════════════════════════════════
INVALID_TITLE_CHARS = re.compile(r"[<>\x00-\x08\x0b-\x1f\x7f-\x9f]")
URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
MENTION_RE = re.compile(r"@\w+")
HASHTAG_RE = re.compile(r"#\w+")  # retained for compatibility; Unicode-aware removal uses _remove_hashtags.
BIDI_OVERRIDE_CHARS = str.maketrans("", "", "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
# علامات اتجاه غير مرئية (LRM/RLM/ALM) تُبقي العنوان «فارغاً» في عين المشاهد
# وفي قوائم YouTube Studio رغم احتوائه نصاً.
DIRECTIONAL_MARKS = str.maketrans("", "", "\u200e\u200f\u061c")
# ضجيج إحصائي فيسبوكي يتسلل إلى العناوين (يشمل reactions التي كانت تُفلت).
JUNK_STATS = re.compile(
    r"\b\d[\d.,]*\s*[kKmMbB]?\s*"
    r"(views?|مشاهدة|مشاهدات|likes?|إعجاب|تفاعل|تفاعلات|reactions?|comments?|تعليق|تعليقات|"
    r"shares?|مشاركة|مشاركات|followers?|متابع|متابعين)\b",
    re.IGNORECASE,
)
EDGE_SEPARATORS = " \t·•|«»\"'\\-—_:؛,.…"


def _is_unicode_word_char(char):
    return char == "_" or char.isalnum() or unicodedata.category(char) in {"Mn", "Mc", "Me"}


def _safe_cut(text, limit):
    """يقصّ عند حدّ لا يقطع عنقوداً مرئياً (حركة، ZWJ، علم، إيموجي معدَّل).

    القصّ الخام كان يترك حركة معلّقة في نهاية العنوان أو نصف علم 🇸🇦، فيظهر
    العنوان مشوّهاً على YouTube بلا سبب مفهوم.
    """
    limit = max(0, int(limit))
    cut = text[:limit]
    while cut and (
        unicodedata.category(cut[-1]) in {"Mn", "Mc", "Me"}
        or cut[-1] in "\u200d\ufe0f\ufe0e"
        or 0x1F3FB <= ord(cut[-1]) <= 0x1F3FF
        or (
            0x1F1E6 <= ord(cut[-1]) <= 0x1F1FF
            and not (len(cut) > 1 and 0x1F1E6 <= ord(cut[-2]) <= 0x1F1FF)
        )
    ):
        cut = cut[:-1]
    return cut or text[:limit]


def _remove_hashtags(text):
    """يحذف الوسم العربي كاملاً بما فيه الحركات المركبة، دون ابتلاع علامات الترقيم."""
    output = []
    index = 0
    while index < len(text):
        if text[index] == "#":
            end = index + 1
            has_base = False
            while end < len(text) and _is_unicode_word_char(text[end]):
                # حرف واحد يكفي؛ الأرقام وحدها ليست وسماً: "#1" رقم حلقة،
                # و"C#9" اسم لغة/إصدار، وحذفهما يمحو المعنى.
                has_base = has_base or text[end].isalpha()
                end += 1
            if has_base:
                index = end
                continue
        output.append(text[index])
        index += 1
    return "".join(output)


def _unicode_word_tokens(text):
    """يعيد كلمات Unicode مع إرفاق علامات التشكيل بالكلمة السابقة."""
    words = []
    current = []
    for char in text:
        category = unicodedata.category(char)
        if char == "_" or char.isalnum():
            current.append(char)
        elif category in {"Mn", "Mc", "Me"} and current:
            current.append(char)
        else:
            if current:
                words.append("".join(current))
                current = []
    if current:
        words.append("".join(current))
    return words


def _name_variants(name):
    raw = (name or "").strip()
    if not raw:
        return set()
    variants = {raw, raw.replace(" ", ""), raw.replace("_", " ")}
    return {v.strip() for v in variants if v.strip()}


def sanitize_public_text(text, page_name="", remove_hashtags=False,
                         remove_mentions=False, keep_newlines=False):
    """ينظف النصوص العامة والروابط؛ إزالة اسم المصدر اختيارية ولا تُفعّل افتراضياً."""
    if not text:
        return ""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    else:
        text = str(text)
    text = unicodedata.normalize("NFC", text).translate(BIDI_OVERRIDE_CHARS)
    text = text.translate(DIRECTIONAL_MARKS)
    text = URL_RE.sub(" ", text)
    text = JUNK_STATS.sub(" ", text)
    if remove_hashtags:
        text = _remove_hashtags(text)
    if remove_mentions:
        text = MENTION_RE.sub(" ", text)
    text = INVALID_TITLE_CHARS.sub(" ", text)

    names = page_name if isinstance(page_name, (list, tuple, set)) else [page_name]
    for name in names:
        for variant in _name_variants(name):
            pattern = r"(?<!\w)" + re.escape(variant) + r"(?!\w)"
            text = re.sub(pattern, " ", text, flags=re.IGNORECASE)

    if keep_newlines:
        text = "\n".join(
            re.sub(r"[ \t]+", " ", line).strip(EDGE_SEPARATORS) for line in text.splitlines()
        )
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
    else:
        text = re.sub(r"\s+", " ", text).strip()
    return text.strip(EDGE_SEPARATORS).strip()


def _arabic_plural(n, one, few, many):
    """صياغة عربية صحيحة للأعداد: 1 → one، 2 → few، 3-10 → few، 11+ → many."""
    if n == 1:
        return one
    if 2 <= n <= 10:
        return few
    return many


def _truncate_smart(text, limit=100):
    text = unicodedata.normalize("NFC", str(text or ""))
    limit = max(0, int(limit))
    if limit == 0:
        return ""
    if len(text) <= limit:
        return text
    cut = _safe_cut(text, limit)
    if " " in cut[:-1]:
        head = cut.rsplit(" ", 1)[0]
        # حدّ الكلمة لا يجوز أن يبتلع معظم العنوان حين تكون كلمته الأخيرة
        # طويلة (وسم مركّب مثلاً)؛ عندها نقصّ عند الحدّ مباشرة.
        if len(head) >= limit // 2:
            cut = head
    cut = cut.rstrip(" .،,;:-—|·")
    return cut or _safe_cut(text, limit)


SYMBOL_RUN_RE = re.compile(r"([^\w\s\u0600-\u06FF])\1{1,}")


def _collapse_symbol_runs(text):
    """يطوي تكرارات الرموز والعلامات المتتالية (\u200f!!! → !، 🔥🔥🔥 → 🔥) لإحكام العنوان."""
    text = re.sub(r"\.{3,}", "\u2026", text)
    return SYMBOL_RUN_RE.sub(r"\1", text)


def _drop_truncated_brand(final_text, raw_text):
    """إذا كان عنوان المصدر مقطوعاً (ينتهي بـ...) نحذف مقطع العلامة الأخير
    (مثل «| Elwatania T») لأنه غير مكتمل ولا يمكن الثقة به."""
    if not re.search(r"(?:\.{3}|…|\.\.\s*)\s*$", (raw_text or "").strip()):
        return final_text
    return re.sub(r"\s*\|[^|]*$", "", final_text).strip(" -|،,.")


def build_title(title, page_name="", remove_hashtags=False, anonymize=False):
    """ينظف العنوان، مع حذف اسم المصدر فقط عند طلب ذلك صراحة."""
    text = sanitize_public_text(title, page_name if anonymize else "",
                                remove_hashtags=remove_hashtags)
    if anonymize:
        text = _drop_truncated_brand(text, title)
        text = re.sub(r"\s*[|·•]\s*(?=[|·•#])", " ", text)
    text = _collapse_symbol_runs(text)
    return _truncate_smart(text, 100) or "Facebook Reel"


def prepare_public_title(title, source_names=(), remove_hashtags=False,
                         omit_source_page_name=True):
    result = build_title(
        title,
        source_names,
        remove_hashtags=remove_hashtags,
        anonymize=omit_source_page_name,
    )
    if omit_source_page_name:
        result = re.sub(r"\s*[|·•]+\s*", " ", result).strip()
        result = re.sub(r"\s{2,}", " ", result)
        # تجريد إشارات المصدر (4.49.40): العنوان القاعدي كان يزيل اسم الصفحة
        # فقط فيبقي «على فيسبوك» و«منقول من صفحة»؛ والبديل «Facebook Reel»
        # لا يُجرَّد لأنه يتحول إلى «مقطع فيديو» أدناه. الاستيراد مؤجل حتى
        # يبقى استيراد هذه الوحدة آمناً بلا شبكة ولا إعدادات.
        if result != "Facebook Reel":
            from ai_client import strip_source_mentions
            result = strip_source_mentions(result, source_names)
    if omit_source_page_name and (
            result == "Facebook Reel" or not result
            or not _has_title_letters(result)):
        # النتيجة الرقمية وحدها (معرّف/عدّاد/تاريخ) ليست عنواناً
        # حقيقياً (4.49.44)؛ البديل العام يُحجز للمراجعة كالفارغ.
        return "مقطع فيديو"
    return result




YOUTUBE_TITLE_MAX = 100
YOUTUBE_DESCRIPTION_MAX = 5000
YOUTUBE_TAGS_MAX = 500
# كلمات حشو شائعة في عناوين فيسبوك لا فائدة منها في يوتيوب
FILLER_PATTERNS = [
    r'\bريلز\b', r'\breels?\b', r'\bفيديو\s*جديد\b', r'\bشاهد\s*(الآن|الفيديو)?\b',
    r'\bلا\s*تفوت\w*\b', r'\bحصريا\b', r'\bعاجل\s*:\s*', r'📹|🎥|🎬|▶️|🔴',
]

def optimize_title(raw_title, page_name="", duration=0, prefix="", suffix="",
                   auto_shorts=True, remove_hashtags=True):
    """يحوّل عنوان فيسبوك الخام إلى عنوان يوتيوب نظيف وجذاب.

    الخطوات: تنظيف → إزالة الحشو → إزالة الكلمات المكررة → قالب بادئة/لاحقة
    → وسم #Shorts تلقائياً للمقاطع القصيرة → قصّ عند حد يوتيوب.
    """
    title = clean_title(raw_title, page_name, remove_hashtags)
    if title != "Facebook Reel":  # البديل الافتراضي لا تُزال منه كلمات الحشو
        for pat in FILLER_PATTERNS:
            title = re.sub(pat, ' ', title, flags=re.IGNORECASE)
        # إزالة الكلمات المتكررة المتتالية (شائع في عناوين الصفحات):
        # التكرار الثنائي مشروع («هدف هدف» حماس مقصود) فيبقى، وما زاد
        # عن مرتين متتاليتين يُقصّ إلى مرتين (4.49.58).
        words = title.split()
        deduped = []
        run_word = None
        run_length = 0
        for word in words:
            if word.casefold() == run_word:
                run_length += 1
            else:
                run_word = word.casefold()
                run_length = 1
            if run_length <= 2:
                deduped.append(word)
        title = ' '.join(deduped)
        title = re.sub(r'\s+', ' ', title).strip(' -|،,.')
        # عنوان رقمي وحده ليس عنواناً (4.49.44): بلا هذا الفحص كان
        # يُرفع كما هو، أو مع «#Shorts» ملحقة فيبدو ذا حروف ويمر من
        # بوابة العناوين العامة. يعامل كالفارغ: بديل عام يُحجز للمراجعة.
        if not title or not _has_title_letters(title):
            title = "Facebook Reel"

    if title == "Facebook Reel":
        # البديل العام يُعاد وحده بلا قالب بادئة/لاحقة ولا #Shorts
        # (4.49.45): تركيبه مع قالب («ملخص Facebook Reel #Shorts»)
        # كان يخفيه عن بوابة العناوين العامة فيُرفع نص بديل إلى
        # يوتيوب. وحده يبقى عاماً فتشتغل البدائل والمراجعة.
        return title

    if auto_shorts and duration and 0 < duration <= 60 \
            and not re.search(r"#shorts\b", f"{title} {suffix}", re.IGNORECASE):
        suffix = f"{suffix} #Shorts".strip()

    final = _compose_title_parts(prefix, title, suffix, YOUTUBE_TITLE_MAX)
    final = _drop_truncated_brand(final, raw_title)
    return _truncate_smart(final, YOUTUBE_TITLE_MAX) or "Facebook Reel"


def _clean_title_component(value):
    text = sanitize_public_text(value or "")
    return re.sub(r"\s+", " ", text).strip()


def _truncate_suffix_component(text, limit):
    """يُبقي #Shorts ظاهراً حتى عند قص قالب لاحقة طويل."""
    if not text or limit <= 0:
        return ""
    marker = "#Shorts"
    if re.search(r"#shorts\b", text, re.IGNORECASE):
        base = re.sub(r"\s*#shorts\b", " ", text, flags=re.IGNORECASE)
        base = re.sub(r"\s+", " ", base).strip()
        if limit <= len(marker):
            return marker[:limit]
        base = _truncate_smart(base, limit - len(marker) - 1)
        return f"{base} {marker}" if base else marker
    return _truncate_smart(text, limit)


def _compose_title_parts(prefix, title, suffix, limit=YOUTUBE_TITLE_MAX):
    """يرتب قالب العنوان مع حماية متن العنوان من ابتلاع البادئات الطويلة."""
    prefix = _clean_title_component(prefix)
    title = _clean_title_component(title) or "Facebook Reel"
    suffix = _clean_title_component(suffix)
    parts = [part for part in (prefix, title, suffix) if part]
    final = " ".join(parts)
    if len(final) <= limit:
        return final

    # نحجز نصف المساحة على الأقل للعنوان نفسه، ونوزع الباقي على القالب.
    body_budget = min(len(title), max(20, limit // 2))
    space_count = int(bool(prefix)) + int(bool(suffix))
    decoration_budget = max(0, limit - body_budget - space_count)
    if prefix and suffix:
        suffix_budget = min(len(suffix), decoration_budget // 2)
        prefix_budget = min(len(prefix), decoration_budget - suffix_budget)
        if prefix_budget + suffix_budget < decoration_budget:
            suffix_budget = min(len(suffix), decoration_budget - prefix_budget)
    elif suffix:
        suffix_budget = min(len(suffix), decoration_budget)
        prefix_budget = 0
    else:
        prefix_budget = min(len(prefix), decoration_budget)
        suffix_budget = 0

    prefix = _truncate_smart(prefix, prefix_budget)
    suffix = _truncate_suffix_component(suffix, suffix_budget)
    available = max(1, limit - len(prefix) - len(suffix)
                    - int(bool(prefix)) - int(bool(suffix)))
    if len(title) > available:
        if available > 1:
            clipped = _truncate_smart(title, available - 1)
            title = (clipped.rstrip(" .،,;:-—|·") + "…") if clipped else title[:available]
        else:
            title = title[:available]
    final = " ".join(part for part in (prefix, title, suffix) if part)
    if len(final) > limit:
        # Defensive final guard for pathological templates with no word boundaries.
        final = _truncate_smart(final, limit)
    return final


def preserve_source_title(title):
    """يبقي الكلمات والوسوم والترقيم؛ يزيل محارف التحكم ويوحّد المسافات فقط."""
    if title is None:
        return ""
    text = unicodedata.normalize("NFC", str(title)).translate(BIDI_OVERRIDE_CHARS)
    text = text.translate(DIRECTIONAL_MARKS)
    text = INVALID_TITLE_CHARS.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_youtube_title(title):
    """ينظف عنوان الرفع ويضمن ألا يكون فارغاً أو أطول من حد YouTube."""
    if title is None:
        return ""
    cleaned = _clean_title_component(title)
    return _truncate_smart(cleaned, YOUTUBE_TITLE_MAX) if cleaned else ""


# عدّاد مشاهدات/تفاعل وحده («480K»، «5.5K»، «480 ألف»، «1.2 مليون»):
# حرف الوحدة K/M/B أو كلمة المقدار العربية ليست حرف عنوان، فكان العدّاد
# يمر من بوابة 4.49.44 ويُرفع حرفياً (أول تقرير حي من الجسر، 4.49.48).
_COUNTER_TOKEN_RE = re.compile(
    r"(?<!\w)[0-9٠-٩۰-۹]+(?:[.,٫][0-9٠-٩۰-۹]+)?\s*"
    r"(?:[kKmMbB]|ألف|آلاف|مليون|ملايين|مليار|مليارات)(?!\w)")
# رموز تقنية وحدها ليست عنواناً (4.49.58): دقة («1080p»، «720p HD»،
# «1920x1080») أو جودة («HD»/«FHD»/«4K») أو حجم ملف («480KB»،
# «1.5GB») — حروف وحداتها كانت تُحسب حروف عنوان فتمر حرفياً.
# صيغ الإطارات ملتصقة بالدقة («1080p60»، «4K60»، «1920x1080px»،
# «60fps») و«Full HD»/«FullHD»/«Ultra HD» كذلك (تدقيق 4.49.58
# الثاني)؛ الرمز يُحذف وحده فالعنوان الحقيقي الحامل له يبقى صالحاً
# («فيديو 1080p60 رائع») و«HDMI» لا يُمسّ بحدّ الكلمة الأخير.
_TECH_TOKEN_RE = re.compile(
    r"(?<!\w)(?:[0-9٠-٩۰-۹]{3,4}\s*[x×]\s*[0-9٠-٩۰-۹]{3,4}"
    r"(?:px|p[0-9٠-٩۰-۹]+)?"
    r"|[0-9٠-٩۰-۹]+(?:[.,٫][0-9٠-٩۰-۹]+)?\s*"
    r"(?:p[0-9٠-٩۰-۹]+(?:fps)?|[pi]|kb|mb|gb|tb|fps)"
    r"|(?:full|ultra)[\s-]?hd|hd|fhd|uhd|sd|hdr"
    r"|[248]k(?:[0-9٠-٩۰-۹]+(?:fps)?)?)(?!\w)",
    re.IGNORECASE)
_TATWEEL = "ـ"


def _has_title_letters(text):
    """عنوان حقيقي يحتاج حرفاً واحداً على الأقل خارج الوسوم؛ الأرقام
    وحدها (معرّف مقطع أو عدّاد مشاهدات أو تاريخ، لاتينية أو عربية
    مشرقية ٠١٢٣) والترقيم والوسوم وحدها ليست عنواناً (4.49.44).
    والعدّاد وحده («480K»، «61K #Shorts»، «480 ألف») كذلك: حرف وحدته
    لا يُحسب حرف عنوان (4.49.48)، أما «480K هدف رائع» فيبقى صالحاً.
    والدقة/حجم الملف وحدهما («1080p»، «480KB») والتطويل وحده («ـــ»،
    حرف في Unicode لكنه بلا معنى) ليست عنواناً أيضاً (4.49.58)."""
    cleaned = _remove_hashtags(str(text or ""))
    cleaned = _TECH_TOKEN_RE.sub(" ", cleaned)
    cleaned = _COUNTER_TOKEN_RE.sub(" ", cleaned)
    return any(char.isalpha() and char != _TATWEEL for char in cleaned)


def normalize_generated_title(title):
    """يرفض نواتج AI التي لا تحتوي إلا على أرقام أو وسوم أو علامات ترقيم."""
    cleaned = normalize_youtube_title(title)
    if not cleaned or not _has_title_letters(cleaned):
        return ""
    return cleaned

def pick_caption_line(text, min_length=15, max_length=150):
    """يختار أطول سطر ذي معنى من نص بطاقة فيسبوك — التسمية التوضيحية عادةً أطول سطر
    من اسم الصفحة أو عدّاد التفاعلات، فيصلح عنواناً حقيقياً للمقطع."""
    best = ""
    for raw_line in str(text or "").splitlines():
        line = sanitize_public_text(raw_line, keep_newlines=False).strip()
        if len(line) < min_length or is_generic_title(line):
            continue
        if len(line) > len(best):
            best = line
    return best[:max_length]


GENERIC_TITLE_VALUES = frozenset({
    "video", "videos", "facebook video", "facebook live", "live video",
    "facebook reel", "facebook reels", "reel", "reels", "reels video",
    "watch", "fb live", "مقطع فيديو", "فيديو", "بث مباشر", "فيديو مباشر",
    # نصوص إنجليزية تتسلل من عناصر واجهة فيسبوك (aria-label ونصوص روابط)
    # وليست عناوين حقيقية؛ كانت تمر كعنوان صالح وتُرفع إلى يوتيوب حرفياً.
    "title", "titles", "title preview", "preview", "previews",
    "video preview", "preview video", "play video", "playing video",
    "watch video", "watch reel", "watch live", "live", "fb video",    "reel tile preview", "tile preview", "video tile preview",
    "facebook watch", "shared video", "video post", "fullscreen",
    "see more", "reel video", "live video replay", "video replay",
    # «Open Attachment» نص رابط واجهة رُفع حرفياً في أول تقرير حي (4.49.48)
    "open attachment", "open attachments", "view attachment",
    "attachment", "attachments",
    # صفحات Facebook العامة قد تعيد عناوين بوابة بدل عنوان المقطع
    "discover popular videos facebook", "discover popular videos",
    "log into facebook", "log in to facebook", "log in or sign up",
    "facebook", "content not found", "this content isn't available right now",
    "this content isn't available at the moment", "page not found",
    # نصوص واجهة/دعوات مستقلة وحدها ليست عنواناً (4.49.58)؛ المطابقة
    # تامة فالمركّب ذو الموضوع الحقيقي يبقى صالحاً («بث مباشر: مباراة
    # الأهلي»، «شاهد الآن: هدف رائع»). «اشترك في القناة» دعوة خالصة
    # بلا موضوع فعامة، أما مع موضوع («اشترك… لمشاهدة مباراة») فصالحة.
    "watch now", "log in", "content unavailable", "share", "like",
    "follow", "ريلز", "مقطع", "مباشر", "بث", "اشترك", "اشترك الآن",
    "اشترك الان", "اشترك في القناة", "تابعنا", "تابعونا", "شاهد الآن",
    "شاهد الان",
    # دعوات/حالة بث خالصة أخرى (تدقيق 4.49.58 الثاني)؛ المطابقة تامة
    # فالعنوان الحقيقي الحامل لها مع موضوع يبقى صالحاً («مباشر الآن:
    # مباراة الأهلي»، «بث حي لمباراة الأهلي»).
    "اشترك الآن في القناة", "اشترك الان في القناة", "share this video",
    "live now", "مباشر الآن", "مباشر الان", "بث حي",
})


# عبارتا البديل العام الداخلي («Facebook Reel» من التحسين القاعدي
# و«مقطع فيديو» من prepare_public_title) ليستا محتوى عنوان مشروعاً؛
# وجود أيٍّ منهما كلمةً مستقلة داخل عنوان مركّب («ملخص Facebook Reel
# #Shorts») يعني أن العنوان الحقيقي غائب وأن القالب أخفى البديل عن
# فحص المطابقة التامة، فيُعامل عاماً (4.49.45).
_PLACEHOLDER_TITLE_RE = re.compile(
    r"(?<!\w)(?:facebook\s+reels?|مقطع\s+فيديو)(?!\w)", re.IGNORECASE)


def is_generic_title(title):
    """يكشف العناوين العامة التي يرجعها فيسبوك (og:title=Video مثلاً)؛
    هذه العناوين غير صالحة للنشر ولا يمكن الاعتماد عليها في مطابقة التكرار.
    العنوان الرقمي وحده («123456789012345»، «2026»، «١٢٣٤٥») عام أيضاً:
    بلا حرف واحد خارج الوسوم ليس عنواناً حقيقياً (4.49.44). والعنوان
    الحامل لعبارة البديل العام («Facebook Reel»/«مقطع فيديو») ولو
    مركّباً مع قالب بادئة/لاحقة عام كذلك (4.49.45)."""
    text = normalize_youtube_title(title)
    if not text or not _has_title_letters(text):
        return True
    if _PLACEHOLDER_TITLE_RE.search(text):
        return True
    # مقارنة بلا وسوم/تطويل/ترقيم طرفي: «Watch now!» و«Watch now
    # #Shorts» و«ريلـــز» عامة كأصلها (4.49.58).
    normalized = _remove_hashtags(text).replace(_TATWEEL, "")
    normalized = re.sub(r"\s+", " ", normalized).casefold()
    normalized = normalized.strip(" -|،.·#*!?؟:؛…\"'«»()[]")
    return normalized in GENERIC_TITLE_VALUES


def _youtube_tag_cost(tag):
    return len(tag) + (2 if " " in tag else 0)


def normalize_youtube_tags(tags, log_cb=None, max_chars=YOUTUBE_TAGS_MAX):
    """ينظف الوسوم ويطبق حد YouTube الإجمالي، مع احتساب الفواصل والاقتباس للمسافات."""
    if isinstance(tags, str):
        candidates = [tags]
    else:
        try:
            candidates = list(tags or [])
        except TypeError:
            candidates = []
    normalized = []
    seen = set()
    used = 0
    dropped = 0
    for candidate in candidates:
        tag = unicodedata.normalize("NFC", str(candidate or "")).translate(BIDI_OVERRIDE_CHARS)
        tag = re.sub(r"[<>\x00-\x1f\x7f-\x9f]", " ", tag)
        tag = re.sub(r"\s+", " ", tag).strip()
        if not tag or tag.casefold() in seen:
            continue
        cost = _youtube_tag_cost(tag) + (1 if normalized else 0)
        if used + cost > max_chars:
            dropped += 1
            continue
        normalized.append(tag)
        seen.add(tag.casefold())
        used += cost
    if dropped and log_cb:
        log_cb(f"حُذفت {dropped} وسوم زائدة كي لا يتجاوز إجمالي الوسوم حد YouTube البالغ {max_chars} حرفاً.")
    return normalized

# ════════════════════════════════════════════════════
# DESCRIPTION BUILDER — وصف SEO مع هاشتاجات
# ════════════════════════════════════════════════════
AR_STOPWORDS = {'في', 'من', 'على', 'إلى', 'عن', 'أن', 'إن', 'ذا', 'ذلك', 'التي',
                'الذي', 'هذا', 'هذه', 'ما', 'لا', 'لم', 'لن', 'قد', 'و', 'أو',
                'the', 'a', 'an', 'and', 'or', 'of', 'to', 'in', 'on', 'for', 'is'}

def extract_hashtags(title, tags, max_tags=8):
    """يستخرج هاشتاجات من كلمات العنوان المميزة + الوسوم المضبوطة."""
    tags = [tags] if isinstance(tags, str) else (tags or [])
    tags = [str(t).strip().lstrip('#') for t in tags if str(t or '').strip()]
    found, seen = [], set()
    for w in _unicode_word_tokens(unicodedata.normalize("NFC", str(title or ""))):
        if len(w) < 3:
            continue
        wl = w.lower()
        if wl in AR_STOPWORDS or wl in seen:
            continue
        seen.add(wl)
        found.append(w)
        if len(found) >= max_tags:
            break
    merged, merged_seen = [], set()
    for t in tags + found:
        key = t.casefold()
        if key and key not in merged_seen:
            merged.append(t)
            merged_seen.add(key)
    return ' '.join(f'#{t.replace(" ", "_")}' for t in merged[:12])

def ensure_source_attribution(description, source_page="", source_url="", log_cb=None):
    body = (description or "").strip()
    attribution = []
    page_line = f"المصدر الأصلي: {source_page}" if source_page else ""
    url_line = f"رابط المقطع الأصلي: {source_url}" if source_url else ""
    if page_line and page_line not in body:
        attribution.append(page_line)
    if url_line and url_line not in body:
        attribution.append(url_line)
    attribution_text = "\n".join(attribution)
    if not attribution_text:
        if len(body) > YOUTUBE_DESCRIPTION_MAX:
            if log_cb:
                log_cb(f"قُصّر الوصف إلى {YOUTUBE_DESCRIPTION_MAX} حرفاً لحد YouTube؛ راجعه قبل النشر.")
            return _safe_cut(body, YOUTUBE_DESCRIPTION_MAX).rstrip()
        return body
    attribution_text = _safe_cut(attribution_text, YOUTUBE_DESCRIPTION_MAX).rstrip()
    separator = "\n\n" if body else ""
    body_limit = max(0, YOUTUBE_DESCRIPTION_MAX - len(separator) - len(attribution_text))
    if len(body) > body_limit and log_cb:
        log_cb(f"قُصّر متن الوصف لإبقاء المصدر ضمن حد YouTube البالغ {YOUTUBE_DESCRIPTION_MAX} حرفاً.")
    body = _safe_cut(body, body_limit).rstrip()
    return "\n\n".join(part for part in (body, attribution_text) if part)


def build_description(original_desc, extra_desc, title, tags,
                      auto_hashtags=True, credit_line="", log_cb=None):
    """يبني وصفاً نهائياً ضمن الحد الأقصى الذي يقبله YouTube."""
    parts = []
    if original_desc and original_desc.strip():
        parts.append(original_desc.strip())
    if extra_desc and extra_desc.strip():
        parts.append(extra_desc.strip())
    if auto_hashtags:
        tags_line = extract_hashtags(title, tags)
        if tags_line:
            parts.append(tags_line)
    if credit_line and credit_line.strip():
        parts.append(credit_line.strip())
    description = "\n\n".join(parts)
    if len(description) > YOUTUBE_DESCRIPTION_MAX:
        description = _safe_cut(description, YOUTUBE_DESCRIPTION_MAX).rstrip()
        if log_cb:
            log_cb(f"قُصّر الوصف إلى {YOUTUBE_DESCRIPTION_MAX} حرفاً لحد YouTube؛ راجعه قبل النشر.")
    return description
