import hmac
from secrets import randbelow, SystemRandom
from string import ascii_uppercase, digits

from backend_src.core.config import Settings
from .client import AsyncRedisSession
from .keys import otp_attempts, otp_key
from .tokens import hash_token
from .constants import OTP_TTL_SECONDS

_rng = SystemRandom()

def _generate_otp_code() -> str:
    if Settings.DEBUG:
        return Settings.OTP_CODE # type: ignore

    k_num = randbelow(3) + 1
    k_letters = 6 - k_num
    nums = [_rng.choice(digits) for _ in range(k_num)]
    letters = [_rng.choice(ascii_uppercase) for _ in range(k_letters)]

    code = letters + nums
    _rng.shuffle(code)
    return ''.join(code)

async def issue_otp(redis: AsyncRedisSession, purpose: str, subject: str) -> str:
    code = _generate_otp_code()
    await redis.set(otp_key(purpose, subject), hash_token(code), ex=OTP_TTL_SECONDS)
    await redis.set(otp_attempts(purpose, subject), 0, ex=OTP_TTL_SECONDS)

    return code


async def check_otp(redis: AsyncRedisSession, purpose: str, subject: str, code: str) -> bool:
    stored_hash = await redis.get(otp_key(purpose, subject))

    if stored_hash is None:
        return False

    if isinstance(stored_hash, bytes):
        stored_hash = stored_hash.decode()

    attempts = await redis.incr(otp_attempts(purpose, subject))

    if attempts > Settings.OTP_ATTEMPTS:
        await redis.delete(otp_key(purpose, subject))
        await redis.delete(otp_attempts(purpose, subject))
        return False

    if not hmac.compare_digest(stored_hash, hash_token(code)):
        return False

    if not await redis.delete(otp_key(purpose, subject)):
        return False

    await redis.delete(otp_attempts(purpose, subject))
    return True
