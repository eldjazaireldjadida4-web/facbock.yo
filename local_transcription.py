from __future__ import annotations

import functools
import importlib.util
import logging
import sys
import os
import threading
from pathlib import Path
from typing import Callable

SUPPORTED_MODELS = ("tiny", "base", "small")
SUPPORTED_DEVICES = ("auto", "cpu", "cuda")
# أحجام تقريبية مقيسة على Linux 2026-12-22 (site-packages غير مضغوطة):
# ctranslate2 ‏67MB + onnxruntime ‏78MB + tokenizers ‏12MB + av ‏27MB +
# huggingface_hub ‏7.3MB + faster_whisper ‏1.5MB ≈ 193MB، قبل أوزان
# النموذج (tiny ‏~75MB، base ‏~145MB، small ‏~485MB عند أول تنزيل).
# المثبّت الحالي ~47MB، فالتضمين يضاعفه أضعافاً لميزة معطّلة افتراضياً؛
# لذلك تبقى الحزمة اختيارية من المصدر (requirements-transcribe.txt).
STACK_SIZE_MB = 193
MODEL_DOWNLOAD_MB = {"tiny": 75, "base": 145, "small": 485}
INSTALL_GUIDANCE = (
    "لتفعيل التفريغ المحلي من المصدر: pip install -r requirements-transcribe.txt "
    "ثم فعّل AI.TRANSCRIBE_LOCAL؛ أوزان النموذج تُنزّل عند أول استخدام فقط. "
    "النسخة المثبّتة لا تضمّن الحزمة قصداً (نحو 193MB إضافية)."
)
FROZEN_INSTALL_GUIDANCE = (
    "النسخة المثبّتة لا تضمّن حزمة التفريغ قصداً (نحو 193MB إضافية) ولا "
    "ينفع معها pip؛ لتفعيل التفريغ المحلي شغّل التطبيق من المصدر وثبّت "
    "requirements-transcribe.txt ثم فعّل AI.TRANSCRIBE_LOCAL."
)
# وحدات الحزمة كلها: وجود faster_whisper وحده مع غياب تابعة (تثبيت جزئي)
# كان يُبلَّغ «متاحة» في فحص الجاهزية ثم يفشل عند أول تفريغ.
REQUIRED_MODULES = (
    "faster_whisper", "ctranslate2", "onnxruntime",
    "tokenizers", "av", "huggingface_hub",
)


def _install_guidance() -> str:
    return (FROZEN_INSTALL_GUIDANCE if getattr(sys, "frozen", False)
            else INSTALL_GUIDANCE)
MAX_TRANSCRIPT_CHARS = 8000


class LocalTranscriptionError(RuntimeError):
    pass


class TranscriptionCancelled(Exception):
    pass


def _package_dir_has_submodule(package_dir: Path) -> bool:
    """هل في مجلد الحزمة وحدة فرعية حقيقية غير __init__ نفسه؟"""
    try:
        children = list(package_dir.iterdir())
    except OSError:
        return False
    for child in children:
        if child.is_dir():
            if (child / "__init__.py").is_file():
                return True
        elif child.suffix in (".py", ".pyc", ".pyd", ".so") and not child.name.startswith(
            "__init__."
        ):
            return True
    return False


def _spec_looks_installed(spec, *, require_package: bool = False) -> bool:
    """تحقق سلامة خفيف من spec قبل إعلان الوحدة «متاحة».

    مجلد فارغ باسم الحزمة على مسار البحث ينتج spec حزمة نطاق
    (namespace) بلا origin، وكان يُبلَّغ متاحاً ثم يفشل أول استيراد.
    لذلك: الحزمة الحقيقية origin لها ملف __init__ موجود فعلاً ومعه
    وحدة فرعية واحدة على الأقل، والوحدة المفردة origin لها ملف موجود.
    أصل داخل أرشيف zip/pyz يُقبل كما هو (لا ملف مفرد على القرص).
    """
    if spec is None:
        return False
    origin = getattr(spec, "origin", None)
    locations = getattr(spec, "submodule_search_locations", None)
    if origin in ("built-in", "frozen"):
        return not require_package
    if isinstance(origin, str) and any(
        part.endswith((".zip", ".pyz", ".egg"))
        for part in Path(origin).parts
    ):
        return True
    if locations is not None:
        try:
            location_list = [str(loc) for loc in locations]
        except TypeError:
            return False
        if not location_list:
            return False
        if not origin:
            # حزمة نطاق بلا __init__: faster_whisper ليست كذلك شرعياً،
            # فهي مجلد فارغ/بقايا تثبيت؛ غيرها يُقبل إن حمل وحدات فعلية.
            if require_package:
                return False
            return any(
                _package_dir_has_submodule(Path(loc)) for loc in location_list
            )
        origin_path = Path(origin)
        if not origin_path.is_file():
            return False
        if require_package and not origin_path.name.startswith("__init__."):
            return False
        return _package_dir_has_submodule(origin_path.parent)
    # وحدة مفردة (ملف .py أو امتداد): لا تصلح بديلاً عن حزمة مطلوبة.
    if require_package or not origin:
        return False
    return Path(origin).is_file()


# نموذج واحد فقط يُحفظ: كل وزن يستهلك مئات الميغابايت، والاحتفاظ باثنين لا
# يخدم إلا تبديلاً يدوياً نادراً.
def transcription_runtime_status() -> dict:
    """كشف خفيف بلا استيراد ثقيل: هل الحزمة موجودة، وهل نحن مجمّدون؟"""
    frozen = bool(getattr(sys, "frozen", False))
    missing = []
    for name in REQUIRED_MODULES:
        try:
            spec = importlib.util.find_spec(name)
        except Exception:
            # وحدة مكسورة/جزئية في sys.modules بلا __spec__ تجعل
            # find_spec يرفع ValueError؛ فحص الجاهزية يجب ألا ينهار بها.
            spec = None
        if not _spec_looks_installed(
            spec, require_package=(name == "faster_whisper")
        ):
            missing.append(name)
    available = not missing
    return {
        "available": available,
        "frozen": frozen,
        "missing": missing,
        "stack_size_mb": STACK_SIZE_MB,
        "guidance": "" if available else _install_guidance(),
    }


def _normalize_device(requested: str) -> str:
    device = str(requested or "auto").strip().lower()
    if device not in SUPPORTED_DEVICES:
        raise LocalTranscriptionError(
            "جهاز التفريغ غير مدعوم؛ اختر auto أو cpu أو cuda.")
    return device


def _resolve_device(requested: str) -> tuple[str, str]:
    """auto: CUDA إن أعلنها ctranslate2 وإلا CPU؛ صريح يبقى صريحاً."""
    device = _normalize_device(requested)
    if device == "cpu":
        return "cpu", "int8"
    if device == "cuda":
        return "cuda", "float16"
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


@functools.lru_cache(maxsize=1)
def _load_model(model_name: str, device: str = "auto"):
    # التحقق من الجهاز قبل الاستيراد الثقيل: قيمة غير صالعة مع حزمة
    # غائبة كانت تُخفى خلف رسالة «غير مثبتة».
    requested = _normalize_device(device)
    from faster_whisper import WhisperModel

    resolved, compute_type = _resolve_device(requested)
    cpu_threads = max(1, min(os.cpu_count() or 2, 8))

    def construct(dev: str, compute: str):
        return WhisperModel(
            model_name,
            device=dev,
            compute_type=compute,
            cpu_threads=cpu_threads,
            num_workers=1,
        )

    try:
        return construct(resolved, compute_type)
    except Exception as error:
        if resolved != "cuda":
            raise
        # عدد أجهزة CUDA > 0 لا يعني أن مكتبات cuBLAS/cuDNN موجودة
        # (لا تأتي مع عجلة ctranslate2)؛ auto يعود إلى CPU بدل كسر
        # تفريغ كان يعمل، والصريح cuda يأخذ إرشاداً قابلاً للتنفيذ.
        if requested == "auto":
            logging.warning(
                "تعذر بناء نموذج التفريغ على CUDA (%s)؛ العودة إلى CPU.",
                type(error).__name__)
            return construct("cpu", "int8")
        if requested == "cuda":
            raise LocalTranscriptionError(
                "تعذر بناء نموذج التفريغ على CUDA "
                f"({type(error).__name__})؛ تأكد من مكتبات cuBLAS/cuDNN "
                "أو اختر AI.TRANSCRIPTION_DEVICE = auto أو cpu."
            ) from error
        raise


# WhisperModel ليس موثّقاً كآمن للاستدعاء المتوازي، ومثيله مشترك عبر
# lru_cache؛ قفل واحد يمنع تفريغين متداخلين على النموذج نفسه (دورة مراقبة
# ثانية أو اختبار من الواجهة أثناء عمل العامل).
_MODEL_LOCK = threading.Lock()


def transcribe_video_file(
    media_path: str | os.PathLike[str],
    model_name: str = "base",
    log_cb: Callable[[str], None] | None = None,
    stop_event=None,
    device: str = "auto",
) -> str:
    _normalize_device(device)
    selected_model = str(model_name or "base").strip().lower()
    if selected_model not in SUPPORTED_MODELS:
        raise LocalTranscriptionError("نموذج التفريغ غير مدعوم؛ اختر tiny أو base أو small.")

    try:
        path = Path(media_path)
        if not path.is_file() or path.stat().st_size <= 0:
            raise LocalTranscriptionError("ملف الفيديو غير موجود أو فارغ للتفريغ المحلي.")
    except LocalTranscriptionError:
        raise
    except (OSError, TypeError, ValueError) as error:
        raise LocalTranscriptionError("تعذر قراءة ملف الفيديو للتفريغ المحلي.") from error
    if stop_event is not None and stop_event.is_set():
        raise TranscriptionCancelled()

    if log_cb:
        log_cb(f"يبدأ التفريغ الصوتي محلياً بنموذج {selected_model}; قد يُنزّل النموذج عند أول استخدام.")

    try:
        with _MODEL_LOCK:
            model = _load_model(selected_model, device)
            # التنزيل الأول للنموذج (مئات الميغابايت) يجري داخل
            # _load_model ولا يمكن إلغاؤه أثناء تدفّقه؛ إن طُلب الإيقاف
            # خلاله، نتوقف هنا قبل بدء أي مقطع بدل متابعة التفريغ.
            if stop_event is not None and stop_event.is_set():
                raise TranscriptionCancelled()
            segments, info = model.transcribe(str(path), beam_size=3, vad_filter=True)
            transcript_parts = []
            transcript_length = 0
            try:
                for segment in segments:
                    if stop_event is not None and stop_event.is_set():
                        raise TranscriptionCancelled()
                    text = str(getattr(segment, "text", "") or "").strip()
                    if not text:
                        continue
                    remaining = MAX_TRANSCRIPT_CHARS - transcript_length
                    if remaining <= 0:
                        break
                    if transcript_parts:
                        transcript_parts.append(" ")
                        transcript_length += 1
                        remaining -= 1
                    transcript_parts.append(text[:remaining])
                    transcript_length += min(len(text), remaining)
                    if len(text) > remaining:
                        break
            finally:
                # إلغاء التفريغ كان يهجر المولّد مفتوحاً، فيبقى النموذج
                # يعمل على المقطع بعد أن يظن المستدعي أن المهمة توقفت.
                close = getattr(segments, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        logging.debug("تعذر إغلاق مولّد التفريغ", exc_info=True)
            transcript = "".join(transcript_parts).strip()
    except (TranscriptionCancelled, LocalTranscriptionError):
        raise
    except ImportError as error:
        raise LocalTranscriptionError(
            "حزمة faster-whisper غير مثبتة أو ناقصة. " + _install_guidance()
        ) from error
    except Exception as error:
        raise LocalTranscriptionError(
            f"تعذر التفريغ المحلي ({type(error).__name__}). سيُستخدم وصف المصدر المتاح."
        ) from error

    if transcript and log_cb:
        language = str(getattr(info, "language", "") or "غير معروف")
        log_cb(f"اكتمل التفريغ المحلي ({len(transcript)} حرفاً، اللغة المكتشفة: {language}).")
    return transcript
