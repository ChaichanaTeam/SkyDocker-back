from pydantic import BaseModel, Field


class GeometryPublishReport(BaseModel):
    published: int = Field(description="Countries whose geometry changed and got a new version")
    unchanged: int = Field(description="Countries whose current version is still up to date")
    diffs: int = Field(description="Diffs from earlier versions to the new ones")
    deleted: int = Field(description="Outdated packages and diffs removed from the storage")
    state_ids: list[str] = Field(description="Current version of every country, e.g. PL:f7ab3b474e76")
