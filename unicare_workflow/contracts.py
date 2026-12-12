import hashlib
import hmac
import json
import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


class PythonChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    path: str = Field(max_length=120, pattern=r"^(?:[a-zA-Z0-9][a-zA-Z0-9_.-]*/)+[a-zA-Z0-9_]+\.py$")
    task: str = Field(min_length=10, max_length=800)
    verification_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class WorkSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: UUID
    customer_id: UUID
    repository_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    base_sha: str = Field(pattern=r"^[a-f0-9]{40}$")
    allowed_paths: list[str] = Field(min_length=1, max_length=20)
    validation_profile: Literal["fixture", "maintenance_note", "python_change"]
    provider: Literal["codex", "claude"] | None = None
    python_change: PythonChange | None = None
    policy_version: Literal[1] = 1

    @model_validator(mode="after")
    def validate_profile(self):
        if self.validation_profile == "python_change":
            change = self.python_change
            if not self.provider or change is None or not change.path.startswith(tuple(self.allowed_paths)):
                raise ValueError("Python changes require a provider and one approved source path")
        elif self.python_change is not None:
            raise ValueError("Unexpected Python change")
        return self

    @field_validator("allowed_paths")
    @classmethod
    def validate_paths(cls, paths):
        for path in paths:
            if len(path) > 120 or not re.fullmatch(r"(?:[a-zA-Z0-9][a-zA-Z0-9_.-]*/)+", path):
                raise ValueError("Expected a relative directory with a trailing slash")
        if len(paths) != len(set(paths)):
            raise ValueError("Paths must be unique")
        return sorted(paths)


class ApprovedJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: UUID
    proposal_id: UUID
    spec: WorkSpec
    subject_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    expires_at: AwareDatetime


def canonical(value: BaseModel) -> bytes:
    return json.dumps(value.model_dump(mode="json", exclude_none=True), separators=(",", ":"), sort_keys=True).encode()


def subject_hash(spec: WorkSpec) -> str:
    return hashlib.sha256(canonical(spec)).hexdigest()


def sign(job: ApprovedJob, key: str) -> str:
    return hmac.new(key.encode(), canonical(job), hashlib.sha256).hexdigest()


def verify(job: ApprovedJob, signature: str, key: str, now: datetime) -> bool:
    return (
        job.subject_hash == subject_hash(job.spec) and now < job.expires_at
        and hmac.compare_digest(signature.encode(), sign(job, key).encode())
    )
