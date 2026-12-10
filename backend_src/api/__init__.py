__all__ = [ "MainAPIRoutersRegistry", "DemoAPIRouter" ]


from .version_router import VersionRouter
from . import v1, demo, v2

DemoAPIRouter = VersionRouter(demo)

MainAPIRoutersRegistry = ( VersionRouter(v1), VersionRouter(v2) )