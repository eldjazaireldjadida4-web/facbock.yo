from __future__ import annotations

import configparser
import errno
import os
import shutil
import stat
import tempfile
from pathlib import Path


class ConfigRecoveryError(RuntimeError):
    pass


def _secure_mode(path: Path) -> None:
    if os.name == "posix":
        os.chmod(path, 0o600)


def _parse_text(text: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(text)
    return parser


def _read_private_text(path: Path, *, harden: bool = True) -> str:
    """يقرأ ملف إعدادات عادياً دون متابعة رابط رمزي، ويقيّد صلاحياته على نفس الواصف.

    فحص ``is_symlink()`` ثم الفتح بالاسم يترك فجوة TOCTOU: قد يُستبدل المسار
    برابط بين الفحص والفتح. هنا الفتح نفسه يرفض الروابط (O_NOFOLLOW) ويقفل
    الملف عبر ``os.fchmod`` لا عبر مسار يمكن استبداله.
    """
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise OSError(errno.EINVAL, "configuration file is not a regular file", str(path))
        if harden and os.name == "posix":
            try:
                os.fchmod(descriptor, 0o600)
            except OSError as error:
                if error.errno not in {errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP}:
                    raise
        # utf-8-sig: ملف حُفظ من محرر Windows مع BOM يجب أن يُقرأ؛
        # بدونه يلتصق BOM باسم أول قسم فيفشل التحليل أو يختفي القسم.
        # النص بلا BOM يُفكّ كما هو تماماً.
        with os.fdopen(descriptor, "r", encoding="utf-8-sig") as source:
            descriptor = -1
            return source.read()
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _sync_directory(path: Path) -> None:
    if os.name != "posix":
        return
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError as error:
        if error.errno in {errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP}:
            return
        raise
    try:
        try:
            os.fsync(descriptor)
        except OSError as error:
            if error.errno not in {errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP}:
                raise
    finally:
        os.close(descriptor)


def _rotate_backups(path: Path, count: int = 3) -> None:
    backup_temp_descriptor, backup_temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.backup.", suffix=".tmp", dir=path.parent
    )
    backup_temp = Path(backup_temp_name)
    try:
        with path.open("rb") as source, os.fdopen(backup_temp_descriptor, "wb") as destination:
            backup_temp_descriptor = -1
            shutil.copyfileobj(source, destination)
            destination.flush()
            os.fsync(destination.fileno())
        _secure_mode(backup_temp)
        for index in range(count, 1, -1):
            previous = path.with_name(f"{path.name}.bak{index - 1}")
            current = path.with_name(f"{path.name}.bak{index}")
            if previous.exists():
                os.replace(previous, current)
        os.replace(backup_temp, path.with_name(f"{path.name}.bak1"))
        _sync_directory(path.parent)
    except Exception:
        if backup_temp_descriptor >= 0:
            try:
                os.close(backup_temp_descriptor)
            except OSError:
                pass
        try:
            backup_temp.unlink()
        except OSError:
            pass
        raise


# أقسام الإعدادات الأساسية التي يكتبها التطبيق دائماً (انظر UI_KEYS في
# الملف الرئيسي وconfig.ini.example). قسم BRIDGE ليس منها قصداً: ملف
# كامل بلا قسم جسر يعني أن المستخدم حذفه/عطّله، لا أن الملف مبتور —
# واسترداد نسخة أقدم حينها يُحيي رمزاً أُلغي عمداً (تدقيق 4.49.58، H1).
_REQUIRED_SECTIONS = ("SETTINGS", "WATCH", "STUDIO", "AI", "SAFETY")
_REQUIRED_KEYS = (
    ("SETTINGS", "VIDEO_DIRECTORY"),
    ("SETTINGS", "CLIENT_SECRETS_FILE"),
)


def _is_complete(parser: configparser.ConfigParser) -> bool:
    """ملف صريح كامل: كل الأقسام الأساسية والمفاتيح المطلوبة حاضرة.

    الكمال يُقاس بحضور الأقسام/المفاتيح لا بقيمها: TOKEN فارغ أو
    BRIDGE.ENABLED=false في ملف كامل قرار صريح من المستخدم يُعتمد
    كما هو، ولا يجوز أن تتجاوزه نسخة احتياطية أقدم برمز حيّ.
    """
    return (
        all(parser.has_section(section) for section in _REQUIRED_SECTIONS)
        and all(parser.has_option(section, key) for section, key in _REQUIRED_KEYS)
    )


def _has_explicit_bridge_choice(parser: configparser.ConfigParser) -> bool:
    """قسم BRIDGE بمفتاح ENABLED أو TOKEN حاضر صراحة (ولو فارغاً/معطّلاً).

    ملف مبتور عند قسم BRIDGE لا ينتج سطر ``TOKEN =`` فارغاً أو
    ``ENABLED = false``؛ حضور المفتاح نفسه دليل قصد، فيُعتمد الملف
    الأساسي ولا يُسترد رمز قديم من نسخة احتياطية (H1).
    """
    return parser.has_option("BRIDGE", "ENABLED") or parser.has_option("BRIDGE", "TOKEN")


def _has_core_keys(parser: configparser.ConfigParser) -> bool:
    """المفاتيح الأساسية حاضرة: دليل أن الملف إعدادات حقيقية لا شظية مبتورة."""
    return all(parser.has_option(section, key) for section, key in _REQUIRED_KEYS)


def _bridge_token(parser: configparser.ConfigParser) -> str:
    return parser.get("BRIDGE", "TOKEN", fallback="").strip()


def _is_usable_backup(parser: configparser.ConfigParser) -> bool:
    """نسخة احتياطية صالحة للاعتماد: غير فارغة وقابلة للتحليل وكافية.

    فارغة/تعليقات فقط/بلا قسم SETTINGS/بلا أي مفتاح = بقايا بتر أو
    كتابة فاشلة، تُتخطى إلى النسخة التالية بدل اعتمادها فوق نسخة
    أقدم صالحة (تدقيق 4.49.58، H3). لا نشترط الكمال الكامل هنا:
    نسخ قديمة مشروعة قد تحمل قسماً واحداً، وهي أفضل من لا شيء إن
    كانت الوحيدة — لكنها لا تتقدم على نسخة أكمل منها (انظر
    ``_select_backup``).
    """
    if not parser.sections() or not parser.has_section("SETTINGS"):
        return False
    return any(parser.options(section) for section in parser.sections())


def _select_backup(
    backups: list[tuple[Path, configparser.ConfigParser]],
) -> tuple[Path, configparser.ConfigParser] | None:
    """يختار النسخة الاحتياطية: أول كاملة أو ذات اختيار جسر صريح،
    وإلا أول صالحة. نسخة مبتورة (قابلة للتحليل لكن ناقصة) لا تتقدم
    على نسخة أكمل أقدم منها، ونسخة عطّلت الجسر صراحة لا تتجاوزها
    نسخة أقدم برمز حيّ."""
    for candidate, parser in backups:
        if _is_complete(parser) or (
            _has_core_keys(parser) and _has_explicit_bridge_choice(parser)
        ):
            return candidate, parser
    return backups[0] if backups else None


def read_config(path: str | os.PathLike[str]) -> tuple[configparser.ConfigParser, Path | None]:
    """يقرأ config.ini مع استرداد من النسخ الاحتياطية عند الحاجة فقط.

    الأساسي الصريح الكامل (أو ذو اختيار جسر صريح، أو برمز حاضر)
    يُعتمد كما هو ولو كان الجسر معطّلاً والرمز فارغاً — لا إحياء
    لرمز أُلغي أو جسر عُطّل من نسخة أقدم (H1). الاسترداد فقط حين
    الأساسي مفقود/فارغ/مبتور/غير قابل للتحليل/ناقص بلا أي دليل
    قصد، والنسخ الاحتياطية نفسها يجب أن تكون صالحة قبل اعتمادها
    (H3): تُفحص bak1 ثم bak2 ثم bak3 وتُتخطى الفارغة/التالفة.
    """
    config_path = Path(path).expanduser()
    backup_paths = [
        config_path.with_name(f"{config_path.name}.bak{index}") for index in range(1, 4)
    ]
    existing = False
    errors: list[Exception] = []

    primary: configparser.ConfigParser | None = None
    if config_path.is_symlink():
        errors.append(OSError("symbolic-link configuration files are not accepted"))
        existing = True
    elif config_path.is_file():
        existing = True
        try:
            parsed = _parse_text(_read_private_text(config_path))
        except (OSError, UnicodeError, configparser.Error) as error:
            errors.append(error)
        else:
            if parsed.sections():
                primary = parsed
            else:
                # Empty/comments-only primary (e.g. truncated by an
                # editor): never adopt it over a valid backup — that
                # silently loses the bridge token and every setting.
                errors.append(ConfigRecoveryError(f"{config_path.name} is empty."))

    if primary is not None and (
        _is_complete(primary)
        or (_has_core_keys(primary)
            and (_has_explicit_bridge_choice(primary) or _bridge_token(primary)))
    ):
        return primary, config_path

    backups: list[tuple[Path, configparser.ConfigParser]] = []
    for backup in backup_paths:
        if backup.is_symlink():
            errors.append(OSError("symbolic-link configuration files are not accepted"))
            existing = True
            continue
        if not backup.is_file():
            continue
        existing = True
        try:
            parser = _parse_text(_read_private_text(backup))
        except (OSError, UnicodeError, configparser.Error) as error:
            errors.append(error)
            continue
        if not _is_usable_backup(parser):
            errors.append(ConfigRecoveryError(f"{backup.name} is empty or incomplete."))
            continue
        backups.append((backup, parser))

    selected = _select_backup(backups)
    if primary is not None:
        # أساسي قابل للتحليل لكن ناقص وبلا اختيار جسر صريح ولا رمز:
        # قد يكون مبتوراً فقد الرمز. نسترد فقط إن كانت النسخة
        # المختارة أكمل منه فعلاً أو تحمل الرمز المفقود؛ وإلا فهو
        # أحدث تعديلات المستخدم ولا تُدهس بنسخة أقدم.
        if selected is not None and (
            _is_complete(selected[1]) or _bridge_token(selected[1])
        ):
            errors.append(ConfigRecoveryError(f"{config_path.name} looks truncated."))
        else:
            return primary, config_path
    if selected is not None:
        candidate, parser = selected
        try:
            write_config_atomically(parser, config_path, backup=False)
        except (ConfigRecoveryError, OSError) as error:
            # المسار الأساسي رابط رمزي أو غير قابل للاستبدال: النسخة
            # الاحتياطية صالحة، فلا نُسقط الاسترداد بسبب إعادة الكتابة.
            errors.append(error)
        return parser, candidate
    if existing:
        raise ConfigRecoveryError(
            f"{config_path.name} cannot be read and has no valid backup."
        ) from (errors[-1] if errors else None)
    return configparser.ConfigParser(interpolation=None), None


def read_config_strict(path: str | os.PathLike[str]) -> configparser.ConfigParser:
    """قراءة صارمة للملف الأساسي فقط: بلا نسخ احتياطية وبلا أي كتابة.

    تُستخدم في إعادة تحميل إعدادات الجسر: طلب قراءة (مثل GET /status)
    يجب ألا يعيد كتابة config.ini من نسخة احتياطية ولا يمسّ بايتاته.
    الملف المفقود/الفارغ/التالف/الرابط الرمزي يرفع استثناءً فيبقي
    المستدعي النسخة السابقة في الذاكرة.
    """
    config_path = Path(path).expanduser()
    if config_path.is_symlink():
        raise ConfigRecoveryError(
            "symbolic-link configuration files are not accepted"
        )
    # FileNotFoundError/OSError/UnicodeError/configparser.Error تنتشر كما هي.
    parser = _parse_text(_read_private_text(config_path, harden=False))
    if not parser.sections() or not parser.has_section("SETTINGS"):
        raise ConfigRecoveryError(f"{config_path.name} is empty or truncated.")
    return parser


def write_config_atomically(
    parser: configparser.ConfigParser,
    path: str | os.PathLike[str],
    *,
    backup: bool = True,
) -> None:
    config_path = Path(path).expanduser()
    if config_path.is_symlink():
        raise ConfigRecoveryError("Symbolic-link configuration files are not accepted.")
    config_path.parent.mkdir(parents=True, exist_ok=True)
    if backup and config_path.exists():
        _rotate_backups(config_path)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{config_path.name}.", suffix=".tmp", dir=config_path.parent
    )
    temp_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output_file:
            descriptor = -1
            parser.write(output_file)
            output_file.flush()
            os.fsync(output_file.fileno())
        _secure_mode(temp_path)
        os.replace(temp_path, config_path)
        _sync_directory(config_path.parent)
    except Exception:
        if descriptor >= 0:
            try:
                os.close(descriptor)
            except OSError:
                pass
        try:
            temp_path.unlink()
        except OSError:
            pass
        raise
