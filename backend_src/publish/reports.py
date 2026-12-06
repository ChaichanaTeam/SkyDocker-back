from pydantic import BaseModel, Field


class PublishReport(BaseModel):
    geometry_published: int = Field(description="Countries whose zones changed and got a new geometry version")
    geometry_unchanged: int
    diffs: int = Field(description="Diffs from earlier geometry versions to the new ones")
    activity_published: int = Field(description="Countries whose windows or geometry changed and got a new activity version")
    activity_unchanged: int
    deleted: int = Field(description="Outdated packages and diffs removed from the storage")
    state_ids: list[str] = Field(description="Current geometry/activity versions of every country, e.g. PL:f7ab3b474e76/0c1d2e3f4a5b")
