from typing import Callable, Literal, Optional, Union
from passlib.context import CryptContext
import asyncio


class AsyncCryptContext(CryptContext):
    def _in_thread(self, run_function: Callable, *args, **kwargs):
        ret = run_function(*args, **kwargs)
        return ret


    async def ahash(
            self,
            secret: Union[str, bytes],
            scheme: Optional[str] = None,
            category: Optional[str] = None,
            **kwds
    ) -> str:
        return await asyncio.to_thread(
            self._in_thread,
            super().hash,
            secret,
            scheme,
            category,
            **kwds
        )


    async def averify(
            self,
            secret: Union[str, bytes],
            hash: Union[str, bytes],
            scheme: Optional[str] = None,
            category: Optional[str] = None,
            **kwds
    ) -> bool:
        return await asyncio.to_thread(
            self._in_thread,
            super().verify,
            secret,
            hash,
            scheme,
            category,
            **kwds
        )


    async def adummy_verify(self, elapsed=0) -> Literal[False]:
        return await asyncio.to_thread(
            self._in_thread,
            super().dummy_verify,
            elapsed
        )
