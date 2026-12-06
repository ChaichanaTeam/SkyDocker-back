from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend_src.api import (
    MainAPIRoutersRegistry,
    DemoAPIRouter
)
from backend_src.cache.client import init_redis
from .config import Settings
from .healthcheck import BackendHealthMixin
from .logger import BackendLoggerMixin


class BackendApp(FastAPI, BackendHealthMixin, BackendLoggerMixin):
    def __init__(self, lifespan):
        self.setup_logging()
        super().__init__(lifespan=lifespan)

        self.add_middleware(
            CORSMiddleware,
            allow_origins=Settings.CORS_ORIGINS,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

        init_redis(self)


@asynccontextmanager
async def lifespan(app: BackendApp):
    if Settings.DEBUG:
        DemoAPIRouter.attach_base_router()
        DemoAPIRouter.attach_business_routers()
        app.include_router(DemoAPIRouter)

    MainAPIRoutersRegistry[0].attach_base_router()
    
    if await app.healthcheck():
        for router in MainAPIRoutersRegistry:
            router.attach_business_routers()
            app.include_router(router)
    
    yield
