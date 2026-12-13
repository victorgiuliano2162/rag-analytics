"""Hash e verificação de senhas de usuários com bcrypt (pwdlib)."""

from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher

MIN_PASSWORD_CHARS = 10
MAX_BCRYPT_BYTES = 72

_pwd_hash = PasswordHash((BcryptHasher(),))
_DUMMY_HASH = _pwd_hash.hash(" DummyPasswordForConstantTimeCheck123! ")


class PasswordPolicyError(ValueError):
    """Senha fora da política mínima ou do limite de 72 bytes do bcrypt."""


def normalize_email(email: str) -> str:
    """Normaliza e-mail para minúsculas sem espaços laterais."""
    cleaned = email.strip().lower()
    if "@" not in cleaned or len(cleaned) < 5:
        raise ValueError("Endereço de e-mail inválido.")
    return cleaned


def validate_password_policy(password: str) -> None:
    """Garante tamanho mínimo e respeita o limite nativo de 72 bytes do bcrypt."""
    if len(password) < MIN_PASSWORD_CHARS:
        raise PasswordPolicyError(f"A senha deve ter pelo menos {MIN_PASSWORD_CHARS} caracteres.")
    if len(password.encode("utf-8")) > MAX_BCRYPT_BYTES:
        raise PasswordPolicyError(f"A senha excede o limite de {MAX_BCRYPT_BYTES} bytes do bcrypt.")


def hash_password(password: str) -> str:
    """Valida política e gera hash bcrypt seguro."""
    validate_password_policy(password)
    return _pwd_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verifica senha contra um hash bcrypt existente."""
    if len(password.encode("utf-8")) > MAX_BCRYPT_BYTES:
        return False
    return _pwd_hash.verify(password, password_hash)


def verify_dummy_password(password: str) -> None:
    """Executa verificação dummy em tempo constante quando o e-mail não existe."""
    safe_pw = password.encode("utf-8")[:MAX_BCRYPT_BYTES].decode("utf-8", errors="ignore")
    _pwd_hash.verify(safe_pw or "x", _DUMMY_HASH)
