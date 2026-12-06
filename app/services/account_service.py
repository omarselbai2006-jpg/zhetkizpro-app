"""Тіркелгі: регистрация, профиль, смена и восстановление пароля."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta

from app import config, utils
from app.db.connection import Database
from app.db.repositories.action_log import CAT_ACCOUNT, ActionLogRepository, PasswordResetRepository
from app.db.repositories.users import UserRepository
from app.models import User
from app.services import email_service, validation
from app.services.auth_service import AuthError, hash_password, verify_password
from app.services.email_service import SendResult

logger = logging.getLogger(__name__)
RESET_CODE_DIGITS = 6


class AccountService:
    """Операции с учётной записью; ошибки возвращаются как AuthError(field, message)."""

    def __init__(self, db: Database) -> None:
        self.users = UserRepository(db)
        self.resets = PasswordResetRepository(db)
        self.log = ActionLogRepository(db)

    # --- Регистрация ----------------------------------------------------
    def register(self, full_name: str, email: str, login: str, password: str, repeat: str) -> User:
        """Создать пользователя с ролью по умолчанию после проверки всех полей."""
        errors = self.check_registration(full_name, email, login, password, repeat)
        if errors:
            field, message = next(iter(errors.items()))
            raise AuthError(field, message)
        digest, salt = hash_password(password)
        user = User(
            login=login.strip(),
            password_hash=digest,
            salt=salt,
            full_name=full_name.strip(),
            email=email.strip().lower(),
            role_id=self.users.role_id(config.DEFAULT_SIGNUP_ROLE),
        )
        user.id = self.users.create(user)
        self.log.add(user.id, user.login, CAT_ACCOUNT, "Жаңа пайдаланушы тіркелді", user.email or "")
        logger.info("Зарегистрирован пользователь %s", user.login)
        return self.users.get(user.id)

    def check_registration(self, full_name: str, email: str, login: str, password: str, repeat: str) -> dict:
        """Вернуть {поле: ошибка} для формы регистрации (пустой словарь — всё верно)."""
        errors: dict[str, str] = {}
        if message := validation.validate_person_name(full_name):
            errors["name"] = message
        if message := validation.validate_email(email):
            errors["email"] = message
        elif self.users.email_taken(email):
            errors["email"] = "Бұл электрондық пошта бұрын тіркелген"
        if message := validation.validate_login(login.strip()):
            errors["login"] = message
        elif self.users.get_by_login(login.strip()) is not None:
            errors["login"] = "Мұндай логин бұрыннан бар"
        if message := validation.validate_password(password):
            errors["password"] = message
        if not errors.get("password") and password != repeat:
            errors["repeat"] = "Құпия сөздер сәйкес келмейді"
        return errors

    # --- Профиль --------------------------------------------------------
    def update_profile(self, user: User, full_name: str, email: str) -> User:
        """Сохранить имя и e-mail пользователя."""
        if message := validation.validate_person_name(full_name):
            raise AuthError("name", message)
        if message := validation.validate_email(email):
            raise AuthError("email", message)
        if self.users.email_taken(email, except_id=user.id):
            raise AuthError("email", "Бұл электрондық пошта басқа пайдаланушыда тіркелген")
        self.users.update_profile(user.id, full_name, email)
        self.log.add(user.id, user.login, CAT_ACCOUNT, "Профиль өзгертілді", f"{full_name.strip()} · {email.strip()}")
        return self.users.get(user.id)

    def change_password(self, user: User, old: str, new: str, repeat: str) -> None:
        """Сменить пароль, проверив старый."""
        fresh = self.users.get(user.id)
        if not old:
            raise AuthError("old", "Ағымдағы құпия сөзді енгізіңіз")
        if fresh is None or not verify_password(old, fresh.password_hash, fresh.salt):
            raise AuthError("old", "Ағымдағы құпия сөз қате")
        self._check_new_password(new, repeat)
        if old == new:
            raise AuthError("new", "Жаңа құпия сөз ескісінен өзгеше болуы тиіс")
        self.users.set_password(user.id, *hash_password(new))
        self.log.add(user.id, user.login, CAT_ACCOUNT, "Құпия сөз өзгертілді")

    # --- Восстановление пароля -----------------------------------------
    def request_reset(self, email: str) -> SendResult:
        """Создать одноразовый код и отправить его на почту пользователя."""
        if message := validation.validate_email(email):
            raise AuthError("email", message)
        user = self.users.get_by_email(email)
        if user is None:
            raise AuthError("email", "Бұл пошта бойынша пайдаланушы тіркелмеген")
        if not user.is_active:
            raise AuthError("email", "Бұл тіркелгі бұғатталған")
        code = f"{secrets.randbelow(10**RESET_CODE_DIGITS):0{RESET_CODE_DIGITS}d}"
        digest, salt = hash_password(code)
        expires = (datetime.now() + timedelta(minutes=config.RESET_CODE_TTL_MIN)).strftime(utils.DATETIME_FORMAT)
        self.resets.create(user.id, digest, salt, expires)
        body = (
            f"Сәлеметсіз бе, {user.full_name}!\n\n"
            f"{config.APP_NAME} жүйесінде құпия сөзді қалпына келтіру сұралды.\n"
            f"Растау коды: {code}\n\n"
            f"Код {config.RESET_CODE_TTL_MIN} минут ішінде жарамды. "
            "Егер сіз сұрамасаңыз, бұл хатты елемеңіз.\n"
        )
        result = email_service.send_email(user.email, f"{config.APP_NAME}: құпия сөзді қалпына келтіру коды", body)
        self.log.add(user.id, user.login, CAT_ACCOUNT, "Қалпына келтіру коды жіберілді", user.email or "")
        return result

    def confirm_reset(self, email: str, code: str, new: str, repeat: str) -> None:
        """Проверить код и установить новый пароль."""
        user = self.users.get_by_email(email)
        if user is None:
            raise AuthError("code", "Пайдаланушы табылмады")
        reset = self.resets.active(user.id)
        if reset is None:
            raise AuthError("code", "Белсенді код жоқ. Кодты қайта сұраңыз")
        if reset["expires_at"] < utils.now_str():
            self.resets.mark_used(reset["id"])
            raise AuthError("code", "Кодтың жарамдылық мерзімі өтті. Кодты қайта сұраңыз")
        if reset["attempts"] >= config.RESET_CODE_MAX_ATTEMPTS:
            self.resets.mark_used(reset["id"])
            raise AuthError("code", "Қате әрекеттер тым көп. Кодты қайта сұраңыз")
        if not code.strip().isdigit() or not verify_password(code.strip(), reset["code_hash"], reset["salt"]):
            self.resets.add_attempt(reset["id"])
            raise AuthError("code", "Растау коды қате")
        self._check_new_password(new, repeat)
        self.users.set_password(user.id, *hash_password(new))
        self.resets.mark_used(reset["id"])
        self.log.add(user.id, user.login, CAT_ACCOUNT, "Құпия сөз код арқылы қалпына келтірілді")

    @staticmethod
    def _check_new_password(new: str, repeat: str) -> None:
        if message := validation.validate_password(new):
            raise AuthError("new", message)
        if new != repeat:
            raise AuthError("repeat", "Құпия сөздер сәйкес келмейді")
