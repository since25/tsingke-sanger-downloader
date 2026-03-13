from __future__ import annotations

from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class FlexibleModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="allow")


class TaskSummary(FlexibleModel):
    task_id: str = Field(validation_alias=AliasChoices("task_id", "taskId", "id", "orderId"))
    name: str = Field(default="", validation_alias=AliasChoices("name", "taskName", "projectName", "sampleName"))
    status: str = Field(default="", validation_alias=AliasChoices("status", "taskStatus", "orderStatus"))
    created_at: str | None = Field(default=None, validation_alias=AliasChoices("createdAt", "createTime", "created_at"))


class TaskDetail(TaskSummary):
    samples: list[dict[str, Any]] = Field(default_factory=list, validation_alias=AliasChoices("samples", "sampleList", "items"))
    attachments: list[dict[str, Any]] = Field(default_factory=list, validation_alias=AliasChoices("attachments", "files", "resultFiles"))
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    page: int | None = None
    size: int | None = None

    @classmethod
    def model_validate(cls, obj: Any, *args: Any, **kwargs: Any) -> "TaskDetail":
        model = super().model_validate(obj, *args, **kwargs)
        if isinstance(obj, dict):
            model.raw_payload = obj
        return model


class DownloadPayload(FlexibleModel):
    task_id: str
    reaction_ids: list[str] = Field(default_factory=list)
    primer_names: list[str] = Field(default_factory=list)
    reaction_primers: list[dict[str, str]] = Field(default_factory=list)
    ab1_mappings: list[dict[str, str]] = Field(default_factory=list)
    archive_path: str
    extracted_path: str
    report_path: str | None = None
    ab1_files: list[str] = Field(default_factory=list)


class EditrJob(FlexibleModel):
    sample_name: str
    sample_file: str
    guide_sequence: str
    target_base: str
    edited_base: str
    p_value: float = 0.01
    primer_name: str
    reaction_id: str
    reaction_no: str
    ab1_path: str
    qc_status: str = "PENDING"
    qc_message: str = ""


class EditrPreparationResult(FlexibleModel):
    task_id: str
    bundle_dir: str
    params_csv: str
    runner_script: str
    jobs: list[EditrJob] = Field(default_factory=list)


class EditrRunSummary(FlexibleModel):
    task_id: str
    output_dir: str
    qc_path: str
    summary_path: str
    raw_path: str
    total_samples: int = 0
    pass_count: int = 0
    warn_count: int = 0
    fail_count: int = 0
    qc_rows: list[dict[str, str]] = Field(default_factory=list)


class MonthTaskReport(FlexibleModel):
    task_id: str
    name: str = ""
    status: str = ""
    created_at: str | None = None
    download_report_path: str = ""
    analysis_output_dir: str = ""
    qc_path: str = ""
    summary_path: str = ""
    total_samples: int = 0
    pass_count: int = 0
    warn_count: int = 0
    fail_count: int = 0


class MonthReport(FlexibleModel):
    month: str
    report_dir: str
    json_path: str
    csv_path: str
    manifest_path: str = ""
    task_count: int = 0
    total_samples: int = 0
    pass_count: int = 0
    warn_count: int = 0
    fail_count: int = 0
    tasks: list[MonthTaskReport] = Field(default_factory=list)
